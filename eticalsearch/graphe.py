"""Chaînes de détention et parts indirectes.

Règles (docs/PLAN.md §1) :
- La part indirecte d'un chemin est le produit des parts de ses maillons,
  calculé sur les deux bornes de l'intervalle, chaque maillon étant plafonné
  à 100 %.
- Un maillon sans pourcentage (« contrôle », « participation ») rend la part
  du chemin « non chiffrable » : jamais 100 % par défaut.
- Plusieurs chemins vers la même tête de chaîne sont rendus séparément, sans
  addition (rien ne garantit qu'ils sont disjoints).
- Une boucle (A détient B qui détient A) arrête le chemin et est signalée.
- Quand les parts minimales des détenteurs directs d'une entité dépassent
  100 % au total, l'incohérence de la source est signalée, rien n'est corrigé.

Aucune donnée n'est modifiée ici : le module ne fait que parcourir les liens.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from typing import Iterable

from .modele import Lien

PROFONDEUR_MAX = 50
CHEMINS_MAX = 1000


@dataclass(frozen=True)
class Part:
    """Part en pourcentage : intervalle [min, max], ou non chiffrée (None)."""

    min: float | None
    max: float | None

    @property
    def chiffree(self) -> bool:
        return self.min is not None

    @property
    def exacte(self) -> bool:
        return self.chiffree and self.min == self.max

    def __str__(self) -> str:
        if not self.chiffree:
            return "part non chiffrée"
        f = lambda x: f"{x:.2f}".rstrip("0").rstrip(".").replace(".", ",") + " %"
        return f(self.min) if self.exacte else f"entre {f(self.min)} et {f(self.max)}"


NON_CHIFFREE = Part(None, None)


def part_du_lien(lien: Lien) -> Part:
    if lien.part_min is None:
        return NON_CHIFFREE
    return Part(min(lien.part_min, 100.0), min(lien.part_max, 100.0))


def produit(parts: Iterable[Part]) -> Part:
    """Produit des parts, borne par borne ; non chiffrée si un maillon l'est."""
    pmin = pmax = 1.0
    for p in parts:
        if not p.chiffree:
            return NON_CHIFFREE
        pmin *= min(p.min, 100.0) / 100
        pmax *= min(p.max, 100.0) / 100
    # arrondi pour éviter 20.000000000000004
    return Part(round(pmin * 100, 6), round(pmax * 100, 6))


@dataclass
class Chemin:
    """Suite de liens de l'entité vers une tête de chaîne.

    `maillons[0]` a pour cible l'entité de départ ; `maillons[-1]` part de la
    tête. `boucle` : le chemin s'arrête parce qu'il revient sur une entité
    déjà parcourue ; `tete` est alors None.
    """

    maillons: list[Lien]
    tete: str | None
    part: Part
    boucle: bool = False

    @property
    def depuis_la_tete(self) -> list[Lien]:
        """Maillons dans l'ordre d'affichage : de la tête vers l'entité."""
        return list(reversed(self.maillons))

    @property
    def entites(self) -> list[str]:
        """Entités traversées, de l'entité de départ vers la tête."""
        if not self.maillons:
            return []
        return [self.maillons[0].vers] + [l.de for l in self.maillons]


@dataclass
class TeteDeChaine:
    entite: str
    chemins: list[Chemin] = field(default_factory=list)


@dataclass
class Detention:
    """Résultat complet pour une entité."""

    entite: str
    tetes: list[TeteDeChaine]
    boucles: list[Chemin]
    tronque: bool                 # trop de chemins : liste incomplète
    incoherences: list[dict]      # [{"entite", "liens", "total_min"}]

    @property
    def detenue(self) -> bool:
        return bool(self.tetes or self.boucles)


class Graphe:
    def __init__(self, liens: Iterable[Lien]):
        self.liens = list(liens)
        self._detenteurs: dict[str, list[Lien]] = defaultdict(list)
        self._detenus: dict[str, list[Lien]] = defaultdict(list)
        for l in self.liens:
            self._detenteurs[l.vers].append(l)
            self._detenus[l.de].append(l)
        for v in self._detenteurs.values():
            v.sort(key=lambda l: (l.de, l.id))
        for v in self._detenus.values():
            v.sort(key=lambda l: (l.vers, l.id))

    @classmethod
    def depuis_dicts(cls, liens: Iterable[dict]) -> "Graphe":
        return cls(Lien(**d) for d in liens)

    def detenteurs(self, eid: str) -> list[Lien]:
        return self._detenteurs.get(eid, [])

    def detenus(self, eid: str) -> list[Lien]:
        return self._detenus.get(eid, [])

    def incoherence(self, eid: str) -> dict | None:
        """Détenteurs directs dont les parts minimales dépassent 100 % au total."""
        liens = [l for l in self.detenteurs(eid) if l.nature == "capital" and l.part_min is not None]
        total = sum(l.part_min for l in liens)
        if total > 100.0 + 1e-6:
            return {"entite": eid, "liens": [l.id for l in liens], "total_min": round(total, 6)}
        return None

    def detention(self, eid: str) -> Detention:
        tetes: dict[str, TeteDeChaine] = {}
        boucles: list[Chemin] = []
        tronque = False
        nb = 0

        # parcours en profondeur, itératif : (entité courante, liens du chemin)
        pile: list[tuple[str, list[Lien]]] = [(eid, [])]
        while pile:
            courante, chemin = pile.pop()
            if nb >= CHEMINS_MAX:
                tronque = True
                break
            detenteurs = self.detenteurs(courante)
            if not detenteurs:
                if chemin:  # courante est une tête de chaîne
                    nb += 1
                    c = Chemin(chemin, courante, produit(map(part_du_lien, chemin)))
                    tetes.setdefault(courante, TeteDeChaine(courante)).chemins.append(c)
                continue
            if len(chemin) >= PROFONDEUR_MAX:
                tronque = True
                continue
            deja = {eid} | {l.de for l in chemin}
            for lien in reversed(detenteurs):  # reversed : ordre alphabétique en sortie
                suite = chemin + [lien]
                if lien.de in deja:
                    nb += 1
                    boucles.append(Chemin(suite, None, produit(map(part_du_lien, suite)), boucle=True))
                else:
                    pile.append((lien.de, suite))

        # entités traversées dont les détenteurs directs dépassent 100 %
        vues = {eid} | {e for t in tetes.values() for c in t.chemins for e in c.entites} \
            | {e for c in boucles for e in c.entites}
        incoherences = [i for e in sorted(vues) if (i := self.incoherence(e))]
        return Detention(
            entite=eid,
            tetes=sorted(tetes.values(), key=lambda t: t.entite),
            boucles=boucles,
            tronque=tronque,
            incoherences=incoherences,
        )

    def portefeuille(self, eid: str) -> set[str]:
        """Toutes les entités détenues, directement ou non, par `eid`."""
        vues: set[str] = set()
        pile = [eid]
        while pile:
            for l in self.detenus(pile.pop()):
                if l.vers not in vues and l.vers != eid:
                    vues.add(l.vers)
                    pile.append(l.vers)
        return vues


def _main() -> int:
    """Affiche les têtes de chaîne d'une entité d'après data/normalise/fusion.json.

        python -m eticalsearch.graphe media:le-monde
    """
    import json
    import sys
    from pathlib import Path

    racine = Path(__file__).resolve().parents[1]
    donnees = json.loads((racine / "data/normalise/fusion.json").read_text("utf-8"))
    noms = {e["id"]: e["nom"] for e in donnees["entites"]}
    g = Graphe.depuis_dicts(donnees["liens"])
    for eid in sys.argv[1:]:
        d = g.detention(eid)
        print(f"\n# {noms.get(eid, eid)} ({eid})")
        if not d.detenue:
            print("  aucun détenteur recensé dans les liens (ce qui ne veut pas dire aucun détenteur)")
        for t in d.tetes:
            print(f"  tête de chaîne : {noms[t.entite]}")
            for c in t.chemins:
                print(f"    part indirecte : {c.part}")
                for l in c.depuis_la_tete:
                    print(f"      {noms[l.de]} → {noms[l.vers]} : {part_du_lien(l)}"
                          f" ({l.nature}, {l.source}, {l.date})")
        for c in d.boucles:
            print("  boucle : " + " ← ".join(noms[e] for e in c.entites))
        for i in d.incoherences:
            print(f"  incohérence de la source : détenteurs directs de {noms[i['entite']]}"
                  f" totalisant au moins {i['total_min']:g} %")
        if d.tronque:
            print("  liste tronquée (trop de chemins)")
    return 0


if __name__ == "__main__":
    raise SystemExit(_main())
