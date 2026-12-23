"""Remontée de la chaîne : quelles sociétés consulter ensuite.

Après la consultation d'une société, on cherche qui pourrait la détenir :
- les sociétés qui la dirigent (hors commissaires aux comptes) ;
- les sociétés citées par une mention du greffe sur un apport, une fusion,
  une cession ;
- la société mère nommée dans ses derniers comptes (SIREN écrit à côté du
  nom, ou retrouvé par le nom exact dans la base, s'il n'y en a qu'une) ;
- les holdings de notre base dont le nom reprend un mot distinctif du sien
  (« Groupe Eyrolles » → « Famille Eyrolles Holding »).

Ce ne sont que des pistes : rien n'est affiché tant que le registre ou un
acte de la piste ne dit pas qu'elle détient la société.
"""

from __future__ import annotations

import re

from ..normalisation import normaliser

# mots trop courants pour rapprocher deux noms de société
MOTS_GENERIQUES = set("""
groupe groupement societe ste holding holdings famille familiale financiere finance
participations participation compagnie cie editions edition france francaise international
internationale europe european investissement investissements gestion conseil conseils
services service developpement capital patrimoine patrimoniale immobiliere industries
industrie entreprise entreprises nouvelle nouvelles general generale media medias presse
societe anonyme simplifiee actions responsabilite limitee civile sarl sas sasu sci sca snc
""".split())

SIREN_CITE = re.compile(r"(?<!\d)(\d{3}) ?(\d{3}) ?(\d{3})(?!\d)")
MENTION_DETENTION = re.compile(
    r"\b(apport|cession|fusion|scission|absorption|transmission universelle)")


def mots_distinctifs(nom: str) -> list[str]:
    mots = re.findall(r"[a-z0-9]+", normaliser(nom))
    return [m for m in mots if len(m) >= 4 and m not in MOTS_GENERIQUES and not m.isdigit()]


DIRIGEANTE = "société dirigeante"
CITEE = "citée dans une mention d'apport, de cession ou de fusion"
MEME_NOM = "holding de même nom"
MERE = "société mère nommée dans ses comptes"


def meres_lues(resume: dict) -> list[dict]:
    """Mères trouvées dans les derniers comptes lus (les plus récents d'abord),
    sans doublon : [{genre, nom, siren, siren_nom, part_min, ensemble, page,
    date_cloture}]."""
    vues, sortie = set(), []
    for c in sorted(resume.get("comptes_lus") or [], key=lambda c: c.get("date_cloture") or "", reverse=True):
        for m in c.get("meres") or []:
            cle = (m["genre"], m.get("siren") or m.get("siren_nom") or m["nom"])
            if cle not in vues:
                vues.add(cle)
                sortie.append({**m, "date_cloture": c.get("date_cloture")})
    return sortie


def siren_par_nom(es, index: str, nom: str, soi: str) -> str | None:
    """SIREN de la seule organisation de la base qui porte exactement ce nom
    (forme juridique ôtée) ; aucun si plusieurs la portent."""
    from .comptes import sans_forme
    cible = sans_forme(nom)
    if len(cible) < 3:
        return None
    r = es.search(index=index, size=2, source_includes=["identifiants.siren"], query={"bool": {
        "filter": [{"term": {"genre": "organisation"}}, {"exists": {"field": "identifiants.siren"}}],
        "should": [{"term": {"nom.exact": cible}}, {"term": {"nom.exact": nom}}], "minimum_should_match": 1}})
    sirens = {h["_source"]["identifiants"]["siren"] for h in r["hits"]["hits"]}
    return sirens.pop() if len(sirens) == 1 and soi not in sirens else None


def pistes_registre(resume: dict, reglages: dict) -> list[dict]:
    """Sociétés dirigeantes ou citées dans une mention de détention :
    [{siren, nom (ou None), motif}]."""
    soi = resume["siren"]
    roles = reglages.get("roles") or {}
    trouves: dict[str, dict] = {}
    for m in meres_lues(resume):
        if s := m.get("siren") or m.get("siren_nom"):
            trouves.setdefault(s, {"siren": s, "nom": None, "motif": MERE})
    for d in resume.get("dirigeants") or []:
        if d.get("type") == "societe" and d.get("siren") and not (roles.get(d.get("role")) or {}).get("controle"):
            trouves.setdefault(d["siren"], {"siren": d["siren"], "nom": d.get("nom"), "motif": DIRIGEANTE})
    for o in resume.get("observations") or []:
        if MENTION_DETENTION.search(normaliser(o["texte"])):
            for m in SIREN_CITE.findall(o["texte"]):
                s = "".join(m)
                trouves.setdefault(s, {"siren": s, "nom": None, "motif": CITEE})
    return [p for s, p in trouves.items() if s != soi]


def requete_homonymes(nom: str, codes: list[str]) -> dict | None:
    """Holdings dont le nom contient tous les mots distinctifs de `nom`."""
    mots = mots_distinctifs(nom)
    if not mots:
        return None
    return {"bool": {
        "must": [{"match": {"nom": {"query": " ".join(mots), "operator": "and"}}}],
        "filter": [{"term": {"genre": "organisation"}},
                   {"terms": {"attributs.sirene.activite": codes}}],
    }}


def homonymes(es, index: str, siren: str, nom: str, codes: list[str], maximum: int) -> list[dict]:
    """Au plus `maximum` pistes ; aucune si le nom est trop courant (trop de réponses)."""
    q = requete_homonymes(nom, codes)
    if q is None:
        return []
    r = es.search(index=index, query=q, size=maximum + 1, track_total_hits=maximum + 2,
                  source_includes=["identifiants.siren", "nom"])
    trouves = [{"siren": s, "nom": h["_source"].get("nom"), "motif": MEME_NOM} for h in r["hits"]["hits"]
               if (s := (h["_source"].get("identifiants") or {}).get("siren")) and s != siren]
    return [] if len(trouves) > maximum else trouves
