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

Enseignes (23/12/2026) : un magasin franchisé porte l'enseigne comme nom
d'usage (alias) et un tout autre nom légal. Quand au moins `SEUIL_ENSEIGNE`
sociétés ne correspondent à la recherche que par leur alias (« intermarche » :
913 magasins indépendants), elles sont regroupées en un seul résultat au lieu
de cacher les autres (`enseigne`, puis `chercher(..., exclure=…)`).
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
    # ce qui distingue des homonymes : activité, effectif, création, SIREN
    detail: str | None = None
    # holding ou société patrimoniale sans activité visible : rangée à part
    secondaire: bool = False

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


SEUIL_ENSEIGNE = 5


def _par_alias_seulement(q: str) -> dict:
    """Sociétés dont un alias contient l'expression cherchée, mais pas le nom."""
    q = nettoyer(q)
    return {"bool": {"must": [{"bool": {"should": [{"match_phrase": {"alias": q}},
                                                   {"match": {"alias.colle": q}}]}}],
                     # pas de filtre sur la catégorie d'entreprise : Sirene la calcule au
                     # niveau du groupe, un magasin franchisé peut être « grande entreprise »
                     # (32 magasins Intermarché le 23/12/2026) ; la tête du réseau est donnée
                     # par Wikidata (reseau.py)
                     "must_not": [{"match_phrase": {"nom": q}}, {"match": {"nom.colle": q}}]}}


def enseigne(es: Elasticsearch, q: str, prefixe: str = "") -> dict | None:
    """Si une même enseigne (alias identique, contenant l'expression cherchée)
    est portée par au moins SEUIL_ENSEIGNE sociétés que leur nom ne désigne
    pas : leur nombre total (variantes comprises, « intermarche super »…),
    l'enseigne la plus portée, et le filtre qui les désigne ; sinon None.
    Des noms d'usage seulement voisins (« le monde sauvage », « le monde des
    enfants ») ne font pas une enseigne."""
    if not nettoyer(q) or _identifiant(nettoyer(q)):
        return None
    filtre = _par_alias_seulement(q)
    r = es.search(index=f"{prefixe}entites", query=filtre, size=0, track_total_hits=True,
                  aggs={"formes": {"terms": {"field": "alias.exact", "size": 50}}})
    n = r["hits"]["total"]["value"]
    if n < SEUIL_ENSEIGNE:
        return None
    qn = re.compile(rf"(?<!\w){re.escape(normaliser(nettoyer(q)))}(?!\w)")
    qc = re.sub(r"\W", "", normaliser(nettoyer(q)))
    formes = [(b["key"], b["doc_count"]) for b in r["aggregations"]["formes"]["buckets"]
              if (qn.search(b["key"]) or qc in re.sub(r"\W", "", b["key"])) and b["doc_count"] >= SEUIL_ENSEIGNE]
    if not formes:
        return None
    ecrites = []
    for cle, _ in sorted(formes, key=lambda f: (-f[1], len(f[0])))[:3]:
        # l'enseigne telle qu'écrite (l'agrégation la donne sans accents ni capitales)
        un = es.search(index=f"{prefixe}entites", query={"term": {"alias.exact": cle}}, size=1, _source=["alias"])
        ecrites.append(next((a for h in un["hits"]["hits"] for a in h["_source"].get("alias") or []
                             if normaliser(a) == cle), cle))
    return {"nom": ecrites[0], "formes": ecrites, "societes": n, "filtre": filtre}


def chercher(es: Elasticsearch, q: str, genres: list[str] | None = None,
             taille: int = 10, prefixe: str = "", secondaires: int = 0,
             exclure: dict | None = None, seulement: dict | None = None) -> list[Resultat]:
    """Les `taille` meilleurs résultats ; puis, si `secondaires`, jusqu'à ce
    nombre de holdings et sociétés patrimoniales au nom proche. `exclure` /
    `seulement` : filtre Elasticsearch à écarter / à imposer (enseigne)."""
    if not nettoyer(q):
        return []
    requete = construire_requete(q, genres)
    if exclure:
        requete["bool"]["must_not"] = [exclure]
    if seulement:
        requete["bool"].setdefault("filter", []).append(seulement)
    r = es.search(index=f"{prefixe}entites", query=requete,
                  size=taille + secondaires + MARGE_HOMONYMES,
                  _source=["id", "nom", "genre", "alias", "sources", "identifiants",
                           "attributs.sirene", "attributs.wikidata"])
    ordre = list(REGLES)
    resultats = []
    for h in r["hits"]["hits"]:
        s = h["_source"]
        par = sorted(h.get("matched_queries", []), key=ordre.index)
        resultats.append(Resultat(s["id"], s["nom"], s["genre"], s.get("alias", []),
                                  s.get("sources", []), h["_score"], par, detail(s),
                                  est_secondaire(s)))
        resultats[-1]._taille = taille_connue(s)
    # à score égal (homonymes), d'abord ce dont on connaît la détention, puis
    # les plus grandes sociétés : un ordre de lecture, pas un jugement
    resultats.sort(key=lambda x: (-round(x.score, 3), -x._taille))
    if not secondaires:
        return resultats[:taille]
    # ce qu'on achète ou lit d'abord ; les holdings au nom proche ensuite
    principaux = [x for x in resultats if not x.secondaire]
    autres = [x for x in resultats if x.secondaire]
    return principaux[:taille] + autres[:secondaires]


MARGE_HOMONYMES = 40
# holdings, sièges sociaux, gestion de fonds, SCI de détention
ACTIVITES_PATRIMONIALES = {"64.20Z", "66.30Z", "70.10Z", "68.20B", "68.32A", "64.30Z"}
EFFECTIF_ACTIVITE = 50  # au-delà, une holding est un vrai groupe : rangée avec les autres


def est_secondaire(s: dict) -> bool:
    """Holding ou société patrimoniale sans activité visible, inconnue des
    sources de détention : utile pour remonter une chaîne, rarement ce qu'on
    cherche en premier."""
    sir = (s.get("attributs") or {}).get("sirene") or {}
    return (sir.get("activite") in ACTIVITES_PATRIMONIALES
            and not SOURCES_DETENTION & set(s.get("sources") or [])
            and taille_connue(s) < EFFECTIF_ACTIVITE)
SOURCES_DETENTION = {"mdiplo", "carte2025"}


def taille_connue(s: dict) -> int:
    if SOURCES_DETENTION & set(s.get("sources") or []):
        return 10**7
    eff = (((s.get("attributs") or {}).get("sirene") or {}).get("effectif") or "")
    m = re.match(r"(\d[\d\s\u202f\u00a0]*)", eff)
    return int(re.sub(r"\D", "", m.group(1))) if m else -1


def detail(s: dict) -> str | None:
    sir = (s.get("attributs") or {}).get("sirene") or {}
    siren = (s.get("identifiants") or {}).get("siren") or sir.get("siren")
    morceaux = [sir.get("activite_libelle"),
                sir.get("effectif") if sir.get("effectif") and "inconnu" not in sir["effectif"] else None,
                f"créée en {sir['date_creation'][:4]}" if sir.get("date_creation") else None,
                f"SIREN {siren[:3]} {siren[3:6]} {siren[6:]}" if siren else None]
    wd = (s.get("attributs") or {}).get("wikidata") or {}
    if not any(morceaux) and wd.get("description"):
        return f"{wd['description']} (d'après Wikidata)"
    if not any(morceaux) and "mdiplo" in (s.get("sources") or []):
        return "d'après la base du Monde diplomatique et d'Acrimed (propriétaires de médias)"
    return " · ".join(m for m in morceaux if m) or None


def _main() -> int:
    """python -m eticalsearch.recherche "le figarro" [genre…]"""
    import sys

    from .index import client

    q, genres = sys.argv[1], sys.argv[2:] or None
    es = client()
    e = enseigne(es, q)
    if e:
        print(f"[{e['societes']} sociétés sous l'enseigne « {e['nom']} », regroupées]")
    res = chercher(es, q, genres, exclure=e["filtre"] if e else None)
    if not res and not e:
        print("Aucune entité trouvée. Cela ne veut pas dire qu'elle n'a pas de propriétaire.")
    for r in res:
        print(f"{r.score:7.2f}  {r.genre:<12} {r.nom:<40} {', '.join(REGLES[p] for p in r.par)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(_main())
