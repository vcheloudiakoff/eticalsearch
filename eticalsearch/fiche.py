"""Construction de la fiche d'une entité, sans accès à Elasticsearch.

Entrées : l'entité, le graphe des liens, les noms des entités, les faits
utiles, les sources, la date du jour, les réglages d'ancienneté. Sortie : un
dictionnaire prêt à servir en JSON. Aucune donnée n'est corrigée ni
tranchée : les désaccords entre sources sont décrits, pas résolus.
"""

from __future__ import annotations

from datetime import date

from .graphe import Chemin, Graphe, Part, part_du_lien
from .modele import Lien

MOIS = ["janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août",
        "septembre", "octobre", "novembre", "décembre"]

AUCUN_FAIT = ("Aucun fait recensé dans nos sources. Cela ne veut pas dire "
              "qu'il n'y a rien à signaler.")
AUCUN_DETENTEUR = ("Aucun détenteur recensé dans nos sources. Cela ne veut pas "
                   "dire que cette entité n'a pas de propriétaire.")

SIRENE_SANS_ACTIONNAIRES = ("Le répertoire Sirene identifie cette entreprise mais ne recense "
                            "pas ses actionnaires. La liste des actionnaires d'une société non "
                            "cotée n'est pas publique en France.")

PORTEFEUILLE_MAX = 40

STATUTS = {
    "concordant": "Les sources concordent : la carte 2025 nomme un ou des propriétaires "
                  "finaux qui figurent aussi en tête de la chaîne.",
    "partiel": "Concordance partielle : une partie seulement des propriétaires nommés par "
               "la carte 2025 figure en tête de la chaîne.",
    "desaccord": "Les sources ne concordent pas : aucun des propriétaires nommés par la "
                 "carte 2025 ne figure en tête de la chaîne.",
    "non_comparable": "Comparaison impossible : le propriétaire nommé par la carte 2025 "
                      "n'a pas été rapproché d'une entité connue.",
    "seule_source": "Aucune chaîne de détention recensée par ailleurs : la carte 2025 est "
                    "la seule source pour ce propriétaire.",
}


# --- ancienneté ---------------------------------------------------------------

def mois_ecoules(depuis: date, aujourdhui: date) -> int:
    n = (aujourdhui.year - depuis.year) * 12 + aujourdhui.month - depuis.month
    if aujourdhui.day < depuis.day:
        n -= 1
    return max(n, 0)


def anciennete(date_iso: str, source: str, aujourdhui: date, reglages: dict) -> dict:
    d = date.fromisoformat(date_iso[:10])
    n = mois_ecoules(d, aujourdhui)
    seuil = int(reglages.get("seuil_mois", 12))
    texte = f"Données de {MOIS[d.month - 1]} {d.year}"
    texte += " (ce mois-ci)." if n == 0 else f" (il y a {n} mois)."
    resultat = {"date": d.isoformat(), "mois": n, "texte": texte, "message": None}
    if n > seuil:
        message = (reglages.get("sources") or {}).get(source) \
            or reglages.get("message_defaut", "")
        resultat["message"] = " ".join(message.format(seuil=seuil).split())
    return resultat


# --- mise en forme ------------------------------------------------------------

def _part(p: Part) -> dict:
    return {"min": p.min, "max": p.max, "texte": str(p)}


class Contexte:
    def __init__(self, graphe: Graphe, entites: dict[str, dict], sources: dict[str, dict],
                 aujourdhui: date, reglages: dict):
        self.graphe = graphe
        self.entites = entites
        self.sources = sources
        self.aujourdhui = aujourdhui
        self.reglages = reglages

    def ref(self, eid: str) -> dict:
        e = self.entites.get(eid)
        return {"id": eid, "nom": e["nom"] if e else eid, "genre": e["genre"] if e else None}

    def anciennete(self, date_iso: str, source: str) -> dict:
        return anciennete(date_iso, source, self.aujourdhui, self.reglages)

    def maillon(self, l: Lien) -> dict:
        return {
            "id": l.id, "de": self.ref(l.de), "vers": self.ref(l.vers),
            "nature": l.nature, "part": _part(part_du_lien(l)),
            "qualificatif": l.qualificatif, "valeur_brute": l.valeur_brute,
            "source": l.source, "date": l.date,
            "anciennete": self.anciennete(l.date, l.source),
        }

    def chemin(self, c: Chemin) -> dict:
        return {
            "part": _part(c.part),
            "maillons": [self.maillon(l) for l in c.depuis_la_tete],
            "entites": [self.ref(e) for e in reversed(c.entites)],
        }

    def fait(self, f: dict, via: str | None = None) -> dict:
        sortie = {
            "id": f["id"], "theme": f["theme"], "nature": f["nature"], "texte": f["texte"],
            "date": f["date"], "source": f["source"],
            "references": [{"libelle": r["libelle"],
                            "entites": [self.ref(e) for e in r["entites"]]}
                           for r in f.get("references", [])],
            "anciennete": self.anciennete(f["date"], f["source"]),
            "url": f.get("url"),
        }
        if via:
            sortie["via"] = self.ref(via)
        return sortie


# --- comparaison des sources -------------------------------------------------

def comparer(fait: dict, tetes: set[str], ctx: Contexte) -> dict:
    """Compare un fait « propriétaire final » aux têtes de chaîne des liens."""
    nommes = [e for r in fait.get("references", []) for e in r["entites"]]
    nommes = list(dict.fromkeys(nommes))
    non_rapproches = [r["libelle"] for r in fait.get("references", []) if not r["entites"]]
    communs = set(nommes) & tetes
    if not tetes:
        statut = "seule_source"
    elif not nommes:
        statut = "non_comparable"
    elif not communs:
        statut = "desaccord"
    elif set(nommes) <= tetes and not non_rapproches:
        statut = "concordant"
    else:
        statut = "partiel"
    return {
        "source": fait["source"], "date": fait["date"], "texte": fait["texte"],
        "anciennete": ctx.anciennete(fait["date"], fait["source"]),
        "nommes": [ctx.ref(e) for e in nommes],
        "non_rapproches": non_rapproches,
        "tetes": [ctx.ref(e) for e in sorted(tetes)],
        "communs": [ctx.ref(e) for e in sorted(communs)],
        "statut": statut, "explication": STATUTS[statut],
    }


# --- fiche ----------------------------------------------------------------------

def construire(eid: str, ctx: Contexte, faits_par_entite: dict[str, list[dict]]) -> dict:
    """`faits_par_entite` doit contenir les faits de l'entité et de ses détenteurs."""
    g = ctx.graphe
    d = g.detention(eid)
    tetes = {t.entite for t in d.tetes}

    # au-dessus : toutes les entités traversées par les chemins, sauf l'entité
    au_dessus: list[str] = []
    for c in [c for t in d.tetes for c in t.chemins] + d.boucles:
        for e in c.entites[1:]:
            if e != eid and e not in au_dessus:
                au_dessus.append(e)

    propres = [ctx.fait(f) for f in faits_par_entite.get(eid, [])]
    herites = [ctx.fait(f, via=e) for e in au_dessus for f in faits_par_entite.get(e, [])]

    comparaisons = [comparer(f, tetes, ctx) for f in faits_par_entite.get(eid, [])
                    if f["nature"] == "proprietaire_final"]

    portefeuille = []
    for t in sorted(tetes):
        autres = sorted(g.portefeuille(t) - {eid}, key=lambda e: ctx.ref(e)["nom"].casefold())
        portefeuille.append({
            "tete": ctx.ref(t), "total": len(autres),
            "entites": [ctx.ref(e) for e in autres[:PORTEFEUILLE_MAX]],
        })

    sources_citees = set(ctx.entites.get(eid, {}).get("sources", []))
    sources_citees |= {l.source for c in [c for t in d.tetes for c in t.chemins] for l in c.maillons}
    sources_citees |= {f["source"] for f in propres + herites}
    sources_citees |= {l.source for l in g.detenus(eid)}

    return {
        "entite": ctx.entites[eid],
        "detention": {
            "detenue": d.detenue,
            "message": None if d.detenue else AUCUN_DETENTEUR,
            "precision": SIRENE_SANS_ACTIONNAIRES
            if not d.detenue and "sirene" in ctx.entites[eid].get("sources", []) else None,
            "tetes": [{"entite": ctx.ref(t.entite),
                       "chemins": [ctx.chemin(c) for c in t.chemins]} for t in d.tetes],
            "boucles": [ctx.chemin(c) for c in d.boucles],
            "incoherences": [{"entite": ctx.ref(i["entite"]), "total_min": i["total_min"],
                              "liens": i["liens"]} for i in d.incoherences],
            "tronque": d.tronque,
        },
        "detient": [ctx.maillon(l) for l in g.detenus(eid)],
        "comparaisons": comparaisons,
        "portefeuille": portefeuille,
        "faits": {"propres": propres, "herites": herites,
                  "message": None if propres or herites else AUCUN_FAIT},
        "sources": [ctx.sources[s] for s in sorted(sources_citees) if s in ctx.sources],
    }
