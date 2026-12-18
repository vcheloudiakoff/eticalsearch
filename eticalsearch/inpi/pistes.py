"""Remontée de la chaîne : quelles sociétés consulter ensuite.

Après la consultation d'une société, on cherche qui pourrait la détenir :
- les sociétés qui la dirigent (hors commissaires aux comptes) ;
- les sociétés citées par une mention du greffe sur un apport, une fusion,
  une cession ;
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


def pistes_registre(resume: dict, reglages: dict) -> list[str]:
    """SIREN de sociétés dirigeantes ou citées dans une mention de détention."""
    soi = resume["siren"]
    roles = reglages.get("roles") or {}
    trouves: list[str] = []
    for d in resume.get("dirigeants") or []:
        if d.get("type") == "societe" and d.get("siren") and not (roles.get(d.get("role")) or {}).get("controle"):
            trouves.append(d["siren"])
    for o in resume.get("observations") or []:
        if MENTION_DETENTION.search(normaliser(o["texte"])):
            trouves += ["".join(m) for m in SIREN_CITE.findall(o["texte"])]
    return [s for s in dict.fromkeys(trouves) if s != soi]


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


def homonymes(es, index: str, siren: str, nom: str, codes: list[str], maximum: int) -> list[str]:
    """Au plus `maximum` pistes ; aucune si le nom est trop courant (trop de réponses)."""
    q = requete_homonymes(nom, codes)
    if q is None:
        return []
    r = es.search(index=index, query=q, size=maximum + 1, track_total_hits=maximum + 2,
                  source_includes=["identifiants.siren"])
    sirens = [s for h in r["hits"]["hits"]
              if (s := (h["_source"].get("identifiants") or {}).get("siren")) and s != siren]
    return [] if len(sirens) > maximum else sirens
