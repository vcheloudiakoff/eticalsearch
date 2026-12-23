"""File de nuit du registre (23/12/2026) : quelles sociétés consulter quand
personne ne demande rien, et à quelle heure.

Une société n'a de détenteurs prouvés que si quelqu'un l'a demandée. La nuit,
le reste du plafond du jour sert à consulter les sociétés les plus utiles de la
base, dans cet ordre (règles lisibles, aucune IA) :

1. **têtes de réseau d'enseignes** : pour chaque élément Wikidata rattaché à
   une enseigne (`attributs.wikidata.enseigne_de`, imports/wikidata.py), dans
   l'ordre alphabétique de son nom, les sociétés de la base (avec SIREN) de sa
   chaîne de détenteurs selon Wikidata, de la plus haute à la plus basse
   (comme eticalsearch/reseau.py), puis l'élément lui-même s'il a un SIREN ;
2. **sociétés de marques** : sociétés reliées à des marques par Open Food
   Facts (liens de nature « marque »), celles qui ont le plus de marques
   d'abord ;
3. **grandes entreprises**, puis **entreprises de taille intermédiaire**
   (`attributs.sirene.categorie_entreprise`), par tranche d'effectif de la
   société elle-même, la plus grande d'abord ; à tranche égale, par SIREN.

Le service (eticalsearch/inpi/service.py) écarte celles qui sont déjà en
liste, ou consultées il y a moins de `redemander_apres_jours`.
"""

from __future__ import annotations

from datetime import datetime, time, timedelta, timezone, tzinfo
from typing import Iterator

ENSEIGNE = "tête de réseau d'enseigne (Wikidata)"
MARQUE = "société de marques (Open Food Facts)"
GRANDE = "grande entreprise (Sirene)"
ETI = "entreprise de taille intermédiaire (Sirene)"

CATEGORIES = [("grande entreprise", GRANDE), ("ETI", ETI)]
# libellés de imports/sirene.py (TRANCHES_EFFECTIFS), du plus grand au plus petit
TRANCHES = [
    "10 000 salariés et plus", "5 000 à 9 999 salariés", "2 000 à 4 999 salariés",
    "1 000 à 1 999 salariés", "500 à 999 salariés", "250 à 499 salariés", "200 à 249 salariés",
    "100 à 199 salariés", "50 à 99 salariés", "20 à 49 salariés", "10 à 19 salariés",
    "6 à 9 salariés", "3 à 5 salariés", "1 ou 2 salariés", "0 salarié",
    "non employeuse ou effectif inconnu",
]
PROFONDEUR = 6
PREFIXE_SIREN = "organisation:siren-"


def _siren(eid: str) -> str | None:
    return eid.removeprefix(PREFIXE_SIREN) if eid.startswith(PREFIXE_SIREN) else None


def _noms(es, index: str, ids: list[str]) -> dict[str, str]:
    if not ids:
        return {}
    r = es.mget(index=index, ids=ids, source_includes=["nom"])
    return {d["_id"]: d["_source"].get("nom") for d in r["docs"] if d.get("found")}


def _enseignes(es, prefixe: str) -> Iterator[dict]:
    r = es.search(index=f"{prefixe}entites", size=500, sort=[{"nom.exact": "asc"}],
                  query={"exists": {"field": "attributs.wikidata.enseigne_de"}}, _source=["id", "nom"])
    for h in r["hits"]["hits"]:
        depart = h["_source"]["id"]
        chaine, courant, vus = [], depart, {depart}
        for _ in range(PROFONDEUR):  # détenteurs selon Wikidata, niveau par niveau
            d = es.search(index=f"{prefixe}liens", size=20, _source=["de"], query={"bool": {"filter": [
                {"term": {"vers": courant}}, {"term": {"source": "wikidata"}}]}})
            dets = sorted({x["_source"]["de"] for x in d["hits"]["hits"]} - vus)
            if not dets:
                break
            chaine.append(dets)
            vus |= set(dets)
            if len(dets) > 1:
                break
            courant = dets[0]
        ids = [e for niveau in reversed(chaine) for e in niveau if _siren(e)]
        ids += [depart] if _siren(depart) else []
        noms = _noms(es, f"{prefixe}entites", ids)
        for eid in ids:
            yield {"siren": _siren(eid), "nom": noms.get(eid), "motif": ENSEIGNE}


def _marques(es, prefixe: str, maximum: int = 5000) -> Iterator[dict]:
    r = es.search(index=f"{prefixe}liens", size=0, query={"bool": {"filter": [
        {"term": {"nature": "marque"}}, {"prefix": {"de": PREFIXE_SIREN}}]}},
        aggs={"societes": {"terms": {"field": "de", "size": maximum,
                                     "order": [{"_count": "desc"}, {"_key": "asc"}]}}})
    for b in r["aggregations"]["societes"]["buckets"]:
        yield {"siren": _siren(b["key"]), "nom": None, "motif": MARQUE}


def _categories(es, prefixe: str, lot: int = 500) -> Iterator[dict]:
    for categorie, motif in CATEGORIES:
        for tranche in TRANCHES:
            apres = None
            while True:
                r = es.search(index=f"{prefixe}entites", size=lot, sort=[{"identifiants.siren": "asc"}],
                              search_after=apres, _source=["identifiants.siren", "nom"],
                              query={"bool": {"filter": [
                                  {"term": {"attributs.sirene.categorie_entreprise": categorie}},
                                  {"term": {"attributs.sirene.effectif": tranche}},
                                  {"exists": {"field": "identifiants.siren"}}]}})
                hits = r["hits"]["hits"]
                for h in hits:
                    yield {"siren": h["_source"]["identifiants"]["siren"], "nom": h["_source"].get("nom"),
                           "motif": motif}
                if len(hits) < lot:
                    break
                apres = hits[-1]["sort"]


def candidats(es, prefixe: str) -> Iterator[dict]:
    """Sociétés de la base dans l'ordre de la file de nuit, sans doublon :
    {siren, nom (ou None), motif}. Paresseux : on s'arrête quand la file est pleine."""
    vus: set[str] = set()
    for source in (_enseignes, _marques, _categories):
        try:
            for c in source(es, prefixe):
                if c["siren"] and c["siren"] not in vus:
                    vus.add(c["siren"])
                    yield c
        except Exception:  # index absent (base sans Wikidata, sans Open Food Facts…) : on passe
            continue


# --- plage horaire ------------------------------------------------------------------

def fuseau(nom: str | None) -> tzinfo:
    """Fuseau de la plage horaire ; sans base des fuseaux (paquet tzdata), UTC."""
    if not nom:
        return timezone.utc
    try:
        from zoneinfo import ZoneInfo
        return ZoneInfo(nom)
    except Exception:
        return timezone.utc


def _heure(texte: str) -> time:
    h, _, m = str(texte).partition(":")
    return time(int(h), int(m or 0))


def plage(maintenant: datetime, debut: str, fin: str, tz: tzinfo) -> dict:
    """Plage en cours ou prochaine : {en_plage, debut, fin} (dates avec fuseau).
    `debut` et `fin` : « HH:MM », heure locale ; fin avant début : la plage
    passe minuit (« 23:00 »–« 05:00 »)."""
    local = maintenant.astimezone(tz)
    d, f = _heure(debut), _heure(fin)
    plages = []
    for decalage in (-1, 0, 1):
        jour = local.date() + timedelta(days=decalage)
        a = datetime.combine(jour, d, tzinfo=tz)
        b = datetime.combine(jour + timedelta(days=1 if f <= d else 0), f, tzinfo=tz)
        plages.append((a, b))
    for a, b in plages:
        if a <= local < b:
            return {"en_plage": True, "debut": a, "fin": b}
    a, b = min((p for p in plages if p[0] > local), key=lambda p: p[0])
    return {"en_plage": False, "debut": a, "fin": b}
