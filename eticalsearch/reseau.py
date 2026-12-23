"""Tête de réseau d'une enseigne, d'après Wikidata (23/12/2026).

Une recherche « intermarche » regroupe des centaines de magasins
indépendants (`recherche.enseigne`) ; aucun ne dit qui est à la tête du
réseau. L'import Wikidata a marqué les éléments dont un libellé ou un alias
est exactement le nom d'une enseigne (`attributs.wikidata.enseigne_de`,
forme sans accents, casse, espaces ni ponctuation). Ici, rien que des règles
lisibles :

1. les formes de l'enseigne (« INTERMARCHE », « INTERMARCHE SUPER »…) sont
   ramenées à cette forme et cherchées telles quelles, jamais approchées ;
2. pour chaque élément trouvé, on remonte ses détenteurs selon Wikidata
   (liens de source wikidata) tant qu'il n'y en a qu'un ; à plusieurs
   détenteurs, on les donne tous et on s'arrête ;
3. au plus `MAX_ELEMENTS` éléments ; au-delà, rien (doute).

L'interface n'interroge jamais Wikidata : tout vient de l'index.

Sans élément Wikidata, les réseaux relus à la main (config/reseaux.yaml :
coopératives de commerçants, dont la forme est établie par Sirene).
"""

from __future__ import annotations

from pathlib import Path

import yaml
from elasticsearch import Elasticsearch

from .normalisation import cle_enseigne

MAX_ELEMENTS = 3
PROFONDEUR = 6


def _detenteurs(es: Elasticsearch, eid: str, prefixe: str) -> list[dict]:
    r = es.search(index=f"{prefixe}liens", size=20,
                  query={"bool": {"filter": [{"term": {"vers": eid}}, {"term": {"source": "wikidata"}}]}},
                  _source=["de", "qualificatif", "valeur_brute"])
    return [h["_source"] for h in r["hits"]["hits"]]


def _noms(es: Elasticsearch, ids: list[str], prefixe: str) -> dict[str, str]:
    if not ids:
        return {}
    r = es.mget(index=f"{prefixe}entites", ids=ids, _source=["nom"])
    return {d["_id"]: d["_source"]["nom"] for d in r["docs"] if d.get("found")}


def charger_reseaux(dossier_config: Path) -> list[dict]:
    chemin = dossier_config / "reseaux.yaml"
    if not chemin.exists():
        return []
    return (yaml.safe_load(chemin.read_text("utf-8")) or {}).get("reseaux") or []


def reseau_relu(es: Elasticsearch, formes: list[str], reseaux: list[dict], prefixe: str = "") -> list[dict]:
    """Réseau relu à la main dont une enseigne a exactement la forme cherchée :
    [{enseigne: {nom, forme}, structure, chaine: [[têtes]], source: "relu"}]."""
    cles = {cle_enseigne(f): f for f in formes}
    for r in reseaux:
        forme = next((cles[k] for e in r["enseignes"] if (k := cle_enseigne(e)) in cles), None)
        if forme is None:
            continue
        ids = [f"organisation:siren-{t['siren']}" for t in r["tetes"]]
        noms = _noms(es, ids, prefixe)
        tetes = [{"id": i, "nom": noms.get(i, f"SIREN {t['siren']}"), "qualificatif": t.get("role")}
                 for i, t in zip(ids, r["tetes"])]
        return [{"enseigne": {"id": None, "nom": r["nom"], "qid": None, "forme": forme},
                 "structure": r.get("structure"), "chaine": [tetes], "source": "relu"}]
    return []


def reseau(es: Elasticsearch, formes: list[str], prefixe: str = "",
           reseaux: list[dict] | None = None) -> list[dict]:
    """Pour les formes d'une enseigne, les éléments Wikidata de même nom et la
    chaîne de leurs détenteurs : [{enseigne: {id, nom, qid, forme}, chaine:
    [[{id, nom, qualificatif}…] par niveau], source: "wikidata"}]. Liste vide
    si rien de sûr."""
    cles = list(dict.fromkeys(k for f in formes if (k := cle_enseigne(f))))
    if not cles:
        return []
    r = es.search(index=f"{prefixe}entites", size=MAX_ELEMENTS + 1,
                  query={"terms": {"attributs.wikidata.enseigne_de": cles}},
                  _source=["id", "nom", "identifiants", "attributs.wikidata.enseigne_de"])
    hits = r["hits"]["hits"]
    if not hits or len(hits) > MAX_ELEMENTS:
        return reseau_relu(es, formes, reseaux or [], prefixe) if not hits else []
    sortie = []
    for h in hits:
        s = h["_source"]
        de = ((s.get("attributs") or {}).get("wikidata") or {}).get("enseigne_de") or []
        de = [de] if isinstance(de, str) else de
        forme = next((f for f in formes if cle_enseigne(f) in de), formes[0])
        chaine, courant, vus = [], s["id"], {s["id"]}
        for _ in range(PROFONDEUR):
            dets = [d for d in _detenteurs(es, courant, prefixe) if d["de"] not in vus]
            if not dets:
                break
            noms = _noms(es, [d["de"] for d in dets], prefixe)
            chaine.append([{"id": d["de"], "nom": noms.get(d["de"], d["de"]),
                            "qualificatif": d.get("qualificatif")} for d in dets])
            vus |= {d["de"] for d in dets}
            if len(dets) > 1:
                break
            courant = dets[0]["de"]
        sortie.append({"enseigne": {"id": s["id"], "nom": s["nom"],
                                    "qid": (s.get("identifiants") or {}).get("qid"), "forme": forme},
                       "chaine": chaine, "source": "wikidata"})
    return sortie
