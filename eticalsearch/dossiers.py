"""Dossiers : ce qui est reproché à une entreprise, par qui, avec quelle
preuve, et ce qu'elle répond.

Un dossier = un fichier config/dossiers/*.yaml, écrit et relu à la main
(règles : docs/dossiers.md). Aucune note, aucun verdict.

Un dossier mal formé arrête le chargement : mieux vaut une erreur visible
qu'une accusation publiée sans source.
"""

from __future__ import annotations

import re
from pathlib import Path
from urllib.parse import urlsplit

import yaml

from .modele import GENRES
from .normalisation import normaliser

# type de preuve → (libellé, type de source exigé)
PREUVES = {
    "reconnu": ("Reconnu par l'entreprise", "entreprise"),
    "officiel": ("Établi par une institution publique", "institution"),
    "presse": ("Rapporté par la presse", "presse"),
    "denonce": ("Dénoncé par des organisations", "association"),
}
VISES = {
    "groupe": "L'entreprise elle-même",
    "partenaire": "Un partenaire, pas l'entreprise elle-même",
    "actionnaire_partenaire": "L'actionnaire d'un partenaire, pas l'entreprise elle-même",
}
POSITIONS = {"conteste": "conteste", "reconnait": "reconnaît", "ignorait": "dit qu'elle l'ignorait"}
LECTURES = ("integrale", "partielle", "indirecte")
TYPES_SOURCE = tuple(t for _, t in PREUVES.values())

_DATE = re.compile(r"\d{4}(-(0[1-9]|1[0-2])(-(0[1-9]|[12]\d|3[01]))?)?")


class DossierInvalide(Exception):
    pass


def verifier(d: dict) -> list[str]:
    """Liste des erreurs d'un dossier (vide s'il est publiable)."""
    e: list[str] = []
    for cle in ("id", "titre", "relu_le", "sujet", "sources", "points"):
        if not d.get(cle):
            e.append(f"champ manquant : {cle}")
    if e:
        return e

    def date(valeur, ou):
        if not isinstance(valeur, str) or not _DATE.fullmatch(valeur):
            e.append(f"{ou} : date invalide {valeur!r} (AAAA, AAAA-MM ou AAAA-MM-JJ, entre guillemets)")

    sources = d["sources"]

    def citer(ids, ou):
        if not ids:
            e.append(f"{ou} : aucune source")
        for i in ids or []:
            if i not in sources:
                e.append(f"{ou} : source inconnue {i!r}")

    date(d["relu_le"], "relu_le")
    s = d["sujet"]
    if not s.get("id") or not s.get("nom") or s.get("genre") not in GENRES:
        e.append("sujet : id, nom et genre valides exigés")
    for i, x in sources.items():
        if not x.get("nom") or not x.get("auteur"):
            e.append(f"source {i} : nom et auteur exigés")
        if x.get("type") not in TYPES_SOURCE:
            e.append(f"source {i} : type inconnu {x.get('type')!r}")
        if x.get("lecture") not in LECTURES:
            e.append(f"source {i} : lecture inconnue {x.get('lecture')!r}")
        u = urlsplit(x.get("url") or "")
        if u.scheme != "https" or not u.netloc:
            e.append(f"source {i} : adresse https exigée")
        date(x.get("date"), f"source {i}")
    for m in d.get("chaine") or []:
        if not all(m.get(k) for k in ("de", "relation", "vers")):
            e.append("chaine : de, relation et vers exigés")
        citer([m["source"]] if m.get("source") else [], "chaine")
    for a in d.get("appels") or []:
        if not a.get("par") or not a.get("demande"):
            e.append("appel : par et demande exigés")
        date(a.get("date"), "appel")
        citer(a.get("sources"), "appel")
    vus = set()
    for p in d["points"]:
        ou = f"point {p.get('id')}"
        if not p.get("id") or p["id"] in vus:
            e.append(f"{ou} : identifiant absent ou en double")
        vus.add(p.get("id"))
        if not p.get("texte") or not p.get("acteur"):
            e.append(f"{ou} : texte et acteur exigés")
        if p.get("vise") not in VISES:
            e.append(f"{ou} : vise inconnu {p.get('vise')!r}")
        date(p.get("date"), ou)
        citer(p.get("sources"), ou)
        if p.get("preuve") not in PREUVES:
            e.append(f"{ou} : preuve inconnue {p.get('preuve')!r}")
        else:  # la force de la preuve se vérifie : elle dépend du type de source
            exige = PREUVES[p["preuve"]][1]
            if exige not in {sources[i].get("type") for i in p.get("sources") or [] if i in sources}:
                e.append(f"{ou} : preuve « {p['preuve']} » sans source de type « {exige} »")
        for r in p.get("reponses") or []:
            if not r.get("par") or not r.get("texte") or r.get("position") not in POSITIONS:
                e.append(f"{ou} : réponse sans auteur, texte ou position valide")
            date(r.get("date"), f"{ou}, réponse")
            citer([r["source"]] if r.get("source") else [], f"{ou}, réponse")
    return e


class Dossiers:
    def __init__(self, dossiers: list[dict]):
        self.par_sujet: dict[str, list[dict]] = {}
        self.sujets: dict[str, dict] = {}  # entités, pour celles absentes de l'index
        erreurs, ids = [], set()
        for d in dossiers:
            erreurs += [f"{d.get('id')} : {x}" for x in verifier(d)]
            if d.get("id") in ids:
                erreurs.append(f"{d.get('id')} : identifiant de dossier en double")
            ids.add(d.get("id"))
        if erreurs:
            raise DossierInvalide("Dossiers invalides :\n  " + "\n  ".join(erreurs))
        for d in dossiers:
            s = d["sujet"]
            self.par_sujet.setdefault(s["id"], []).append(d)
            e = self.sujets.setdefault(s["id"], {
                "id": s["id"], "nom": s["nom"], "genre": s["genre"], "alias": [],
                "identifiants": dict(s.get("identifiants") or {}), "attributs": {}, "sources": []})
            e["alias"] += [a for a in s.get("alias") or [] if a not in e["alias"]]

    @classmethod
    def charger(cls, config: Path) -> "Dossiers":
        return cls([yaml.safe_load(p.read_text("utf-8")) or {}
                    for p in sorted((config / "dossiers").glob("*.yaml"))])

    def trouver(self, q: str) -> list[dict]:
        """Sujets dont le nom ou un alias est exactement la recherche, ou
        commence par elle (4 lettres au moins, saisie en cours)."""
        n = normaliser(q)
        if not n:
            return []
        return [e for e in self.sujets.values() if any(
            m == n or (len(n) >= 4 and m.startswith(n))
            for m in map(normaliser, [e["nom"], *e["alias"]]))]

    def pour(self, eid: str, au_dessus: list[str] = ()) -> list[dict]:
        """Dossiers de l'entité, puis ceux de ses détenteurs (`via`)."""
        return [self._sortie(d, None if x == eid else self.sujets[x])
                for x in [eid, *(a for a in au_dessus if a != eid)]
                for d in self.par_sujet.get(x, [])]

    def resumes(self) -> list[dict]:
        """Tous les dossiers, en bref (page d'accueil) : sujet, nombre de
        points par type de preuve, points contestés. Les plus récents d'abord."""
        sortie = []
        for liste in self.par_sujet.values():
            for d in liste:
                points = self._sortie(d, None)["points"]
                preuves = {k: sum(p["preuve"] == k for p in points) for k in PREUVES}
                sortie.append({
                    "id": d["id"], "titre": d["titre"], "relu_le": d["relu_le"],
                    "sujet": {k: d["sujet"][k] for k in ("id", "nom", "genre")},
                    "points": len(points), "preuves": {k: n for k, n in preuves.items() if n},
                    "contestes": sum(p["conteste"] for p in points),
                    "vises": sorted({p["vise"] for p in points}),
                })
        return sorted(sortie, key=lambda x: x["relu_le"], reverse=True)

    def _sortie(self, d: dict, via: dict | None) -> dict:
        def src(ids):
            return [{"id": i, **d["sources"][i]} for i in ids]
        points = [{
            "id": p["id"], "texte": p["texte"], "date": p["date"], "acteur": p["acteur"],
            "vise": p["vise"], "vise_libelle": VISES[p["vise"]],
            "preuve": p["preuve"], "preuve_libelle": PREUVES[p["preuve"]][0],
            "conteste": any(r["position"] == "conteste" for r in p.get("reponses") or []),
            "reserve": p.get("reserve"), "sources": src(p["sources"]),
            "reponses": [{**r, "position_libelle": POSITIONS[r["position"]],
                          "source": src([r["source"]])[0]} for r in p.get("reponses") or []],
        } for p in d["points"]]
        return {
            "id": d["id"], "titre": d["titre"], "relu_le": d["relu_le"],
            "via": {k: via[k] for k in ("id", "nom", "genre")} if via else None,
            "chaine": [{**m, "source": src([m["source"]])[0]} for m in d.get("chaine") or []],
            "appels": [{**a, "sources": src(a["sources"])} for a in d.get("appels") or []],
            "points": points,
            "non_etabli": d.get("non_etabli") or [],
        }
