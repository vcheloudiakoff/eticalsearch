"""Recherche tolérante : accents, casse, élisions, fautes de frappe, alias.

Une seule requête Elasticsearch, faite de clauses nommées et pondérées. Le
classement suit des règles lisibles, de la plus sûre à la plus approximative :

  identifiant exact (QID, SIREN, LEI, code-barres)   poids 100
  nom exact (sans accents ni casse)                  poids 30
  alias exact                                        poids 20
  nom ou alias collé (« lemonde » → Le Monde)        poids 10
  nom ou alias : expression complète                 poids 8
  nom ou alias : tous les mots                       poids 4
  nom ou alias : tous les mots, racine française     poids 2
  nom ou alias : tous les mots, fautes tolérées      poids 1
  nom ou alias collé, fautes tolérées                poids 1
  nom : début de mot (saisie en cours)               poids 1

Chaque résultat indique par quelles règles il a été trouvé (`par`), pour que
l'interface puisse dire « trouvé par approximation ».
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from elasticsearch import Elasticsearch

from .modele import GENRES
from .normalisation import nettoyer, normaliser

_CHIFFRES = re.compile(r"^[\d\s.\-]+$")
_QID = re.compile(r"^[qQ]\d+$")

# nom de la clause → libellé lisible
REGLES = {
    "identifiant": "identifiant exact",
    "nom_exact": "nom exact",
    "alias_exact": "alias exact",
    "colle": "nom sans espaces",
    "expression": "expression complète",
    "mots": "tous les mots",
    "racine": "même racine",
    "approx": "approximation (fautes tolérées)",
    "colle_approx": "approximation sans espaces",
    "debut": "début de mot",
}


SURES = {"identifiant", "nom_exact", "alias_exact", "colle", "expression", "mots"}


@dataclass
class Resultat:
    id: str
    nom: str
    genre: str
    alias: list[str]
    sources: list[str]
    score: float
    par: list[str]          # clés de REGLES, de la plus sûre à la moins sûre

    @property
    def approximatif(self) -> bool:
        """Vrai si aucune règle sûre n'a trouvé le résultat."""
        return not set(self.par) & SURES


def _identifiant(q: str) -> str | None:
    """Forme canonique si la requête ressemble à un identifiant."""
    if _QID.match(q):
        return q.upper()
    if _CHIFFRES.match(q):
        chiffres = re.sub(r"\D", "", q)
        if len(chiffres) >= 8:           # SIREN (9), EAN-8/13, GTIN-14
            return chiffres
    if re.fullmatch(r"[0-9A-Za-z]{20}", q):  # LEI
        return q.upper()
    return None


def construire_requete(q: str, genres: list[str] | None = None) -> dict:
    q = nettoyer(q)
    should: list[dict] = [
        {"term": {"nom.exact": {"value": normaliser(q), "boost": 30, "_name": "nom_exact"}}},
        {"term": {"alias.exact": {"value": normaliser(q), "boost": 20, "_name": "alias_exact"}}},
        {"multi_match": {"query": q, "fields": ["nom.colle", "alias.colle"],
                         "boost": 10, "_name": "colle"}},
        {"multi_match": {"query": q, "type": "phrase", "fields": ["nom", "alias"],
                         "boost": 8, "_name": "expression"}},
        {"multi_match": {"query": q, "type": "best_fields", "operator": "and",
                         "fields": ["nom", "alias"], "boost": 4, "_name": "mots"}},
        {"multi_match": {"query": q, "type": "best_fields", "operator": "and",
                         "fields": ["nom.fr", "alias.fr"], "boost": 2, "_name": "racine"}},
        {"multi_match": {"query": q, "type": "best_fields", "operator": "and",
                         "fields": ["nom", "alias"], "fuzziness": "AUTO", "prefix_length": 1,
                         "boost": 1, "_name": "approx"}},
        {"multi_match": {"query": q, "fields": ["nom.colle", "alias.colle"],
                         "fuzziness": "AUTO", "prefix_length": 1,
                         "boost": 1, "_name": "colle_approx"}},
        {"match_bool_prefix": {"nom": {"query": q, "operator": "and", "boost": 1,
                                       "_name": "debut"}}},
    ]
    ident = _identifiant(q)
    if ident:
        should.insert(0, {"multi_match": {
            "query": ident, "fields": [f"identifiants.{k}" for k in ("qid", "siren", "lei", "ean")],
            "boost": 100, "_name": "identifiant"}})
    requete: dict = {"bool": {"should": should, "minimum_should_match": 1}}
    if genres:
        inconnus = set(genres) - set(GENRES)
        if inconnus:
            raise ValueError(f"genre inconnu : {', '.join(sorted(inconnus))}")
        requete["bool"]["filter"] = [{"terms": {"genre": genres}}]
    return requete


def chercher(es: Elasticsearch, q: str, genres: list[str] | None = None,
             taille: int = 10, prefixe: str = "") -> list[Resultat]:
    if not nettoyer(q):
        return []
    r = es.search(index=f"{prefixe}entites", query=construire_requete(q, genres),
                  size=taille, _source=["id", "nom", "genre", "alias", "sources"])
    ordre = list(REGLES)
    resultats = []
    for h in r["hits"]["hits"]:
        s = h["_source"]
        par = sorted(h.get("matched_queries", []), key=ordre.index)
        resultats.append(Resultat(s["id"], s["nom"], s["genre"], s.get("alias", []),
                                  s.get("sources", []), h["_score"], par))
    return resultats


def _main() -> int:
    """python -m eticalsearch.recherche "le figarro" [genre…]"""
    import sys

    from .index import client

    q, genres = sys.argv[1], sys.argv[2:] or None
    res = chercher(client(), q, genres)
    if not res:
        print("Aucune entité trouvée. Cela ne veut pas dire qu'elle n'a pas de propriétaire.")
    for r in res:
        print(f"{r.score:7.2f}  {r.genre:<12} {r.nom:<40} {', '.join(REGLES[p] for p in r.par)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(_main())
