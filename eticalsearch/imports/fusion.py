"""Fusion des sources d'après config/rapprochements.yaml.

Règle : aucun rapprochement n'est deviné. Chaque libellé de la carte 2025
(média ou propriétaire) doit figurer dans le fichier, relu à la main :
  - média       → identifiant d'une entité existante, ou « nouveau » ;
  - propriétaire → liste des entités désignées (liste vide : non rapproché).
Un libellé absent arrête la fusion ; `proposer` aide à compléter le fichier.

Aucune source n'en écrase une autre : la carte 2025 n'ajoute que des faits
« propriétaire final » datés, à côté des liens mdiplo.
"""

from __future__ import annotations

from ..modele import Entite, Fait
from ..normalisation import identifiant, normaliser
from . import carte2025

NOUVEAU = "nouveau"


class RapprochementManquant(Exception):
    pass


def fusionner(mdiplo: dict, carte: dict | None, rapprochements: dict,
              sirene: dict | None = None, bodacc: dict | None = None) -> dict:
    entites = {e.id: e for e in mdiplo["entites"]}
    liens = list(mdiplo["liens"])
    faits: list[Fait] = list(mdiplo["faits"])
    sources = [mdiplo["source"]]
    journal: list[str] = []

    if carte is not None:
        regles = (rapprochements or {}).get(carte2025.SOURCE_ID) or {}
        r_medias = regles.get("medias") or {}
        r_proprios = regles.get("proprietaires") or {}
        manquants, erreurs = [], []
        for ligne in carte["lignes"]:
            if ligne["media"] not in r_medias:
                manquants.append(f"medias : {ligne['media']!r}")
            for seg in ligne["segments"]:
                if seg not in r_proprios:
                    manquants.append(f"proprietaires : {seg!r}")
        if manquants:
            raise RapprochementManquant(
                "Libellés de la carte 2025 absents de config/rapprochements.yaml :\n  "
                + "\n  ".join(sorted(set(manquants)))
                + "\nLancer « imports proposer » puis relire."
            )

        sources.append(carte["source"])
        date = carte["source"].date_donnees
        for ligne in carte["lignes"]:
            cible = r_medias[ligne["media"]]
            if cible == NOUVEAU:
                eid = identifiant("media", ligne["media"])
                if eid in entites:
                    erreurs.append(
                        f"« {ligne['media']} » déclaré nouveau mais {eid} existe déjà : "
                        "le rapprocher ou le distinguer explicitement"
                    )
                    continue
                entites[eid] = Entite(id=eid, nom=ligne["media"], genre="media",
                                      sources=[carte2025.SOURCE_ID])
                journal.append(f"média créé d'après la carte 2025 : {ligne['media']}")
            else:
                eid = cible
                if eid not in entites:
                    erreurs.append(f"« {ligne['media']} » → {eid} : entité inconnue")
                    continue
                entite = entites[eid]
                if carte2025.SOURCE_ID not in entite.sources:
                    entite.sources.append(carte2025.SOURCE_ID)
                if ligne["media"] != entite.nom and ligne["media"] not in entite.alias:
                    entite.alias.append(ligne["media"])

            references = []
            for seg in ligne["segments"]:
                ids = r_proprios[seg] or []
                for rid in ids:
                    if rid not in entites:
                        erreurs.append(f"propriétaire « {seg} » → {rid} : entité inconnue")
                references.append({"libelle": seg, "entites": list(ids)})
            faits.append(Fait(
                id=f"{carte2025.SOURCE_ID}:{ligne['ligne']}",
                entite=eid, theme="capital", nature="proprietaire_final",
                date=date, texte=ligne["proprietaire"],
                source=carte2025.SOURCE_ID, references=references,
            ))
        if erreurs:
            raise RapprochementManquant("Rapprochements incohérents :\n  " + "\n  ".join(erreurs))

    if sirene is not None:
        sources.append(sirene["source"])
        for e in sirene["entites"]:
            if e.id in entites:
                raise RapprochementManquant(f"Sirene : identifiant en double {e.id}")
            entites[e.id] = e

    if bodacc is not None:
        sources.append(bodacc["source"])
        for x in bodacc["faits"]:
            if x.entite not in entites:
                raise RapprochementManquant(f"BODACC : fait {x.id} pour une entité inconnue")
            faits.append(x)

    return {
        "sources": sources,
        "entites": list(entites.values()),
        "liens": liens,
        "faits": faits,
        "journal": journal,
    }


def proposer(mdiplo: dict, carte: dict, rapprochements: dict) -> str:
    """Texte YAML des libellés manquants, avec une proposition à relire.

    Proposition = nom identique après normalisation (casse, accents,
    apostrophes, espaces). Rien n'est écrit dans config/ : à recopier
    après relecture.
    """
    regles = (rapprochements or {}).get(carte2025.SOURCE_ID) or {}
    r_medias = regles.get("medias") or {}
    r_proprios = regles.get("proprietaires") or {}
    par_nom: dict[str, list[str]] = {}
    for e in mdiplo["entites"]:
        for nom in [e.nom, *e.alias]:
            par_nom.setdefault(normaliser(nom), []).append(e.id)

    sortie = ["carte2025:", "  medias:"]
    for ligne in carte["lignes"]:
        m = ligne["media"]
        if m in r_medias:
            continue
        trouves = [i for i in par_nom.get(normaliser(m), []) if i.startswith("media:")]
        if len(trouves) == 1:
            sortie.append(f"    {m!r}: {trouves[0]}  # nom identique")
        else:
            sortie.append(f"    {m!r}: {NOUVEAU}  # À RELIRE : aucun nom identique")
    sortie.append("  proprietaires:")
    segments = sorted({s for l in carte["lignes"] for s in l["segments"]} - set(r_proprios))
    for s in segments:
        trouves = par_nom.get(normaliser(s), [])
        if trouves:
            sortie.append(f"    {s!r}: [{', '.join(trouves)}]  # nom identique")
        else:
            sortie.append(f"    {s!r}: []  # À RELIRE : aucun nom identique")
    return "\n".join(sortie) + "\n"
