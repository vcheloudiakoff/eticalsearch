"""Fusion des sources d'après config/rapprochements.yaml.

Règle : aucun rapprochement n'est deviné. Chaque libellé de la carte 2025
(média ou propriétaire) doit figurer dans le fichier, relu à la main :
  - média       → identifiant d'une entité existante, ou « nouveau » ;
  - propriétaire → liste des entités désignées (liste vide : non rapproché).
Un libellé absent arrête la fusion ; `proposer` aide à compléter le fichier.

Aucune source n'en écrase une autre : la carte 2025 n'ajoute que des faits
« propriétaire final » datés, à côté des liens mdiplo.

mdiplo_sirene : une organisation de mdiplo rapprochée d'un SIREN (liste
« surs », relue à la main) prend l'identifiant `organisation:siren-…` du
registre et de Sirene ; elle garde son nom, ses liens et ses faits, et
reçoit les données Sirene de la société. La liste « a_confirmer » n'est
pas appliquée. L'identifiant ne dépend pas de la présence de Sirene.
"""

from __future__ import annotations

import re
from collections import Counter

from ..modele import Entite, Fait
from ..normalisation import identifiant, normaliser
from . import carte2025, sirene as _sirene

NOUVEAU = "nouveau"


class RapprochementManquant(Exception):
    pass


def fusionner(mdiplo: dict, carte: dict | None, rapprochements: dict,
              sirene: dict | None = None, bodacc: dict | None = None,
              wikidata: dict | None = None, openfoodfacts: dict | list[dict] | None = None,
              par_siren: list[dict] | None = None, engagements: list[dict] | None = None) -> dict:
    """`openfoodfacts` : résultat de openfoodfacts.relier, ou liste de ces
    résultats (Open Food Facts et ses bases sœurs). `par_siren` : lots de faits
    désignant des sociétés par leur SIREN (Egapro, HATVP…), chacun
    {"sources": [...], "faits": [...]} ; voir `ajouter_faits_par_siren`.
    `engagements` : listes de labels (Agence Bio, EPV, Écolabel)."""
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

    regles_siren = dict((rapprochements or {}).get("mdiplo_sirene") or {})
    a_confirmer = dict(regles_siren.get("a_confirmer") or {})
    if wikidata is not None:
        confirmes = confirmer_par_wikidata(entites, a_confirmer, wikidata.get("sirens") or {})
        for org, (siren, preuve) in confirmes.items():
            journal.append(f"SIREN confirmé par Wikidata : {org} → {siren} ({preuve})")
            a_confirmer.pop(org)
        regles_siren["surs"] = {**(regles_siren.get("surs") or {}),
                                **{o: s for o, (s, _) in confirmes.items()}}
    renommees = renommer_par_siren(entites, liens, faits, regles_siren)
    journal += [f"rapprochée de son SIREN : {a} → {b}" for a, b in renommees.items()]
    journal += [f"SIREN à confirmer, non appliqué : {a} → {b}" for a, b in a_confirmer.items()]

    if sirene is not None:
        sources.append(sirene["source"])
        cibles = set(renommees.values())
        for e in sirene["entites"]:
            if e.id in cibles:  # même société : données Sirene ajoutées à la fiche mdiplo
                completer(entites[e.id], e)
            elif e.id in entites:
                raise RapprochementManquant(f"Sirene : identifiant en double {e.id}")
            else:
                entites[e.id] = e

    if wikidata is not None:
        sources.append(wikidata["source"])
        journal += ajouter_wikidata(entites, liens, faits, wikidata,
                                    (rapprochements or {}).get("wikidata") or {})

    if isinstance(openfoodfacts, dict):
        openfoodfacts = [openfoodfacts]
    for base in openfoodfacts or []:
        sources.append(base["source"])
        journal += ajouter_openfoodfacts(entites, liens, faits, base)

    if bodacc is not None:
        sources.append(bodacc["source"])
        for x in bodacc["faits"]:
            if x.entite not in entites:
                raise RapprochementManquant(f"BODACC : fait {x.id} pour une entité inconnue")
            faits.append(x)

    for lot in par_siren or []:
        sources += lot["sources"]
        journal += ajouter_faits_par_siren(entites, faits, lot)
    if sirene is not None:
        # société à mission, ESS : pour toute entité qui a des données Sirene
        faits += _sirene.faits_engagements(entites.values(), sirene["source"])

    for eng in engagements or []:
        sources.append(eng["source"])
        journal.append(ajouter_engagements(entites, faits, eng))

    return {
        "sources": sources,
        "entites": list(entites.values()),
        "liens": liens,
        "faits": faits,
        "journal": journal,
    }


def par_siren(entites: list[Entite]) -> dict[str, str]:
    """SIREN → identifiant d'entité, pour rattacher les faits d'une source
    qui ne connaît que le SIREN (ou le SIRET) des sociétés."""
    return {e.identifiants["siren"]: e.id for e in entites if e.identifiants.get("siren")}


def ajouter_faits(f: dict, r: dict) -> None:
    """Ajoute au résultat de `fusionner` la source et les faits d'un import
    rattaché par SIREN (`r` : {"source", "faits"}) ; jamais d'entité créée."""
    connues = {e.id for e in f["entites"]}
    for x in r["faits"]:
        if x.entite not in connues:
            raise RapprochementManquant(f"{r['source'].id} : fait {x.id} pour une entité inconnue")
    f["sources"].append(r["source"])
    f["faits"].extend(r["faits"])


def renommer_par_siren(entites: dict, liens: list, faits: list, regles: dict | None) -> dict[str, str]:
    """Applique mdiplo_sirene.surs ; renvoie {ancien identifiant: nouveau}."""
    surs = (regles or {}).get("surs") or {}
    erreurs, vus, renommees = [], {}, {}
    for ancien, siren in surs.items():
        siren = str(siren)
        if not re.fullmatch(r"\d{9}", siren):
            erreurs.append(f"{ancien} : SIREN invalide {siren!r}")
        elif ancien not in entites:
            erreurs.append(f"{ancien} : entité inconnue")
        elif siren in vus:
            erreurs.append(f"{ancien} et {vus[siren]} : même SIREN {siren}")
        else:
            vus[siren] = ancien
            renommees[ancien] = f"organisation:siren-{siren}"
    if erreurs:
        raise RapprochementManquant("mdiplo_sirene incohérent :\n  " + "\n  ".join(erreurs))
    for ancien, nouveau in renommees.items():
        e = entites.pop(ancien)
        e.id = nouveau
        e.identifiants = {**e.identifiants, "siren": nouveau.rsplit("-", 1)[1]}
        entites[nouveau] = e
    r = lambda x: renommees.get(x, x)
    for l in liens:
        l.de, l.vers = r(l.de), r(l.vers)
    for f in faits:
        f.entite = r(f.entite)
        for ref in f.references:
            ref["entites"] = [r(x) for x in ref.get("entites") or []]
    return renommees


def confirmer_par_wikidata(entites: dict, a_confirmer: dict, sirens: dict) -> dict:
    """Rapprochements douteux confirmés quand Wikidata donne le même SIREN à
    un élément dont le nom partage un mot distinctif avec celui de mdiplo."""
    from ..inpi.pistes import mots_distinctifs
    confirmes = {}
    for org, siren in a_confirmer.items():
        e = entites.get(org)
        if e is None:
            continue
        mots = {m for n in [e.nom, *e.alias] for m in mots_distinctifs(n)}
        for el in sirens.get(str(siren)) or []:
            if mots & set(mots_distinctifs(el.get("nom") or "")):
                confirmes[org] = (str(siren), f"{el['qid']} « {el['nom']} »")
                break
    return confirmes


def ajouter_wikidata(entites: dict, liens: list, faits: list, wd: dict, rapprochements: dict) -> list[str]:
    """Entités et liens de Wikidata. Un élément sans SIREN rejoint une entité
    existante seulement si config/rapprochements.yaml (wikidata) le dit.
    Les détenteurs d'une société déjà décrite par une autre source ne
    s'ajoutent pas à sa chaîne : ils sont donnés à côté, en fait daté."""
    journal = []
    for q, cible in rapprochements.items():
        if cible not in entites:
            raise RapprochementManquant(f"wikidata : {q} → {cible} : entité inconnue")
    ids = {}
    for q, eid in wd["qid_vers_id"].items():
        ids[eid] = rapprochements.get(q, eid)
    for e in wd["entites"]:
        cible = ids.get(e.id, e.id)
        if cible in entites:
            completer(entites[cible], e)
        else:
            e.id = cible
            entites[cible] = e
    deja = {(l.de, l.vers) for l in liens}
    decrites = {l.vers for l in liens}  # détenteurs déjà donnés par une autre source
    a_cote: dict[str, list] = {}
    ajoutes = 0
    for l in wd["liens"]:
        l.de, l.vers = ids.get(l.de, l.de), ids.get(l.vers, l.vers)
        if (l.de, l.vers) in deja or l.de == l.vers:
            continue
        if l.vers in decrites:
            a_cote.setdefault(l.vers, []).append(l)
            continue
        liens.append(l)
        ajoutes += 1
    for eid, ls in a_cote.items():
        morceaux = [f"{entites[l.de].nom} ({l.valeur_brute.removesuffix(' (Wikidata)')})" for l in ls]
        faits.append(Fait(
            id=f"wikidata:detenteurs:{eid}", entite=eid, theme="capital", nature="detenteurs_wikidata",
            date=max(l.date for l in ls),
            texte="Détenteurs selon Wikidata : " + " ; ".join(morceaux) + ".",
            source="wikidata",
            references=[{"libelle": entites[l.de].nom, "entites": [l.de]} for l in ls],
            url=f"https://www.wikidata.org/wiki/{entites[eid].identifiants.get('qid')}"
                if entites[eid].identifiants.get("qid") else None))
    journal.append(f"Wikidata : {ajoutes} liens ajoutés, {sum(len(v) for v in a_cote.values())} "
                   f"donnés à côté (sociétés déjà décrites par une autre source : {len(a_cote)})")
    doutes = [a for a in wd.get("avertissements") or [] if a.startswith("enseigne ")]
    if wd.get("enseignes") or doutes:
        journal.append(f"Wikidata : {len(wd.get('enseignes') or {})} enseignes rattachées à un élément de même nom, "
                       f"{len(doutes)} laissées sans rattachement (plusieurs éléments possibles)")
    if wd.get("meres_cherchees"):
        etr = [a for a in wd.get("avertissements") or [] if a.startswith("société étrangère ")]
        journal.append(f"Wikidata : {len(wd.get('meres_etrangeres') or {})} sociétés sans SIREN nommées au registre "
                       f"rattachées à un élément de même nom, sur {wd['meres_cherchees']} cherchées "
                       f"({len(etr)} laissées de côté : plusieurs éléments possibles)")
    return journal


def ajouter_openfoodfacts(entites: dict, liens: list, faits: list, off: dict) -> list[str]:
    """Marques, produits, liens et faits d'Open Food Facts ou d'une base sœur
    (voir imports/openfoodfacts.py). Les sociétés désignées viennent de
    Sirene : ajoutées si la base ne les a pas déjà (même identifiant SIREN).

    Une marque ou un produit déjà apporté par une autre base de la famille
    (même identifiant : même nom de marque, même code-barres) est complété,
    pas remplacé : chaque base garde ses attributs, ses liens et ses faits,
    une société citée par l'une n'efface pas celle citée par l'autre."""
    nom = off.get("nom") or "Open Food Facts"
    ajoutees = completees = 0
    for soc in off["societes"]:
        if soc.id not in entites:
            entites[soc.id] = soc
            ajoutees += 1
    for e in off["entites"]:
        deja = entites.get(e.id)
        if deja is None:
            entites[e.id] = e
        elif (deja.genre == e.genre and e.genre in ("marque", "produit")
              and not set(deja.sources) & set(e.sources)):
            completer(deja, e)
            completees += 1
        else:
            raise RapprochementManquant(f"{nom} : identifiant en double {e.id}")
    for l in off["liens"]:
        if l.de not in entites or l.vers not in entites:
            raise RapprochementManquant(f"{nom} : lien {l.id} vers une entité inconnue")
        liens.append(l)
    faits += off["faits"]
    return [f"{nom} : {ajoutees} sociétés Sirene ajoutées (citées pour une marque, "
            f"hors secteurs importés)"
            + (f", {completees} marques ou produits déjà apportés par une autre base complétés"
               if completees else "")]


def ajouter_faits_par_siren(entites: dict, faits: list, lot: dict) -> list[str]:
    """Faits d'une source publiée par SIREN (identifiant d'entité
    `organisation:siren-…`) : seuls ceux d'une société déjà dans la base sont
    gardés, aucune société n'est créée. Une référence vers une société
    absente garde son libellé, sans lien. Les comptes vont dans `lot["rattaches"]`."""
    gardes = Counter()
    ecartes = Counter()
    for x in lot["faits"]:
        if x.entite not in entites:
            ecartes[x.source] += 1
            continue
        for r in x.references:
            r["entites"] = [e for e in r.get("entites") or [] if e in entites]
        faits.append(x)
        gardes[x.nature] += 1
    lot["rattaches"] = dict(gardes)
    return [f"{s} : {n} faits sur des sociétés absentes de la base, non repris"
            for s, n in sorted(ecartes.items())]


def ajouter_engagements(entites: dict, faits: list, eng: dict) -> str:
    """Faits rangés par SIREN (imports/engagements.py) : gardés pour les
    sociétés déjà dans la base, les autres comptés et laissés de côté."""
    gardes = [x for x in eng["faits"] if x.entite in entites]
    faits += gardes
    eng["rattaches"] = len(gardes)
    return (f"{eng['source'].id} : {len(gardes)} faits rattachés à une société de la base, "
            f"{len(eng['faits']) - len(gardes)} laissés de côté (SIREN absent de la base)")


def completer(e: Entite, sir: Entite) -> None:
    """Ajoute à une fiche mdiplo ce que Sirene sait de la même société."""
    for cle, val in sir.identifiants.items():
        e.identifiants.setdefault(cle, val)
    e.attributs = {**e.attributs, **sir.attributs}
    for nom in [sir.nom, *sir.alias]:
        if normaliser(nom) != normaliser(e.nom) and nom not in e.alias:
            e.alias.append(nom)
    e.sources += [s for s in sir.sources if s not in e.sources]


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


def proposer_wikidata(mdiplo: dict, wd: dict, rapprochements: dict) -> str:
    """Éléments Wikidata sans SIREN dont le nom est identique (après
    normalisation) à celui d'une entité de mdiplo du même genre : à relire
    avant de recopier dans config/rapprochements.yaml (section wikidata)."""
    deja = (rapprochements or {}).get("wikidata") or {}
    regles = (rapprochements or {}).get("mdiplo_sirene") or {}
    renomme = {k: f"organisation:siren-{v}" for k, v in (regles.get("surs") or {}).items()}
    par_nom: dict[tuple, list[str]] = {}
    for e in mdiplo["entites"]:
        for n in [e.nom, *e.alias]:
            par_nom.setdefault((e.genre, normaliser(n)), []).append(renomme.get(e.id, e.id))
    sortie = ["wikidata:"]
    for e in sorted(wd["entites"], key=lambda e: e.nom):
        q = e.identifiants.get("qid")
        if q in deja or e.id.startswith("organisation:siren-"):
            continue
        trouves = sorted(set(par_nom.get((e.genre, normaliser(e.nom)), [])))
        if len(trouves) == 1:
            sortie.append(f"  {q}: {trouves[0]}  # nom identique : {e.nom}")
    return "\n".join(sortie) + "\n"


def ajouter_reproches(f: dict, lus: dict, rapprochements: dict, config: dict,
                      aujourd_hui=None) -> dict:
    """Faits établis par des institutions publiques (RappelConso, CNIL,
    Autorité de la concurrence), rattachés aux entités de la base fusionnée
    `f` (modifiée sur place : sources et faits ajoutés). `lus` : source →
    résultat de son `normaliser_source` (une source absente n'est pas lue).
    Renvoie, par source, le résultat de son `relier` (comptes pour le rapport)."""
    from . import cnil, concurrence, rappelconso
    from .rattachement import Societes
    if not lus:
        return {}
    entites = {e.id: e for e in f["entites"]}
    societes = Societes(f["entites"]) if {"cnil", "concurrence"} & lus.keys() else None
    relies = {}
    if "rappelconso" in lus:
        relies["rappelconso"] = rappelconso.relier(
            lus["rappelconso"], entites, config.get("rappelconso") or {},
            (rapprochements or {}).get("rappelconso_marques") or {})
    if "cnil" in lus:
        relies["cnil"] = cnil.relier(lus["cnil"], societes, aujourd_hui)
    if "concurrence" in lus:
        relies["concurrence"] = concurrence.relier(lus["concurrence"], societes)
    for r in relies.values():
        f["sources"].append(r["source"])
        f["faits"] += r["faits"]
    return relies
