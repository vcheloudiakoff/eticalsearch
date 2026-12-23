"""Répertoire des représentants d'intérêts (HATVP, Licence Ouverte), par SIREN.

Fichiers « vues séparées » au format CSV (une archive ZIP de 14 Mo, mise à
jour chaque nuit). Mesure préalable : docs/mesure-social.md.

Faits créés, pour les sociétés identifiées par un SIREN :
  - hatvp_representant : la société est inscrite au répertoire ; dernier
    exercice déclaré (nombre d'activités, tranche de dépenses, personnes
    employées à ces activités), exercices précédents, domaines d'intervention
    les plus déclarés, organisations d'appartenance ;
  - hatvp_client : la société est déclarée cliente par des représentants
    d'intérêts inscrits (cabinets de conseil, d'avocats…) ;
  - hatvp_declaration_incomplete : la HATVP fait figurer la société dans la
    liste des représentants d'intérêts n'ayant pas communiqué tout ou partie
    des informations exigibles par la loi (champ « declaration_incomplete »
    de la source, défini ainsi par sa documentation).

Personnes physiques : les tables des dirigeants, des collaborateurs, des
bénéficiaires, des observations et des responsables publics ne sont jamais
lues, ni les objets d'activité (texte libre). Les représentants inscrits
comme travailleur, consultant ou avocat indépendant sont écartés, comme
représentants et comme cabinets cités chez un client : leur dénomination
est souvent un nom de personne.
"""

from __future__ import annotations

import csv
import io
import zipfile
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

from ..modele import Fait, Source
from .telechargement import fichier_recent, sha256

SOURCE_ID = "hatvp"
URL_FICHE = "https://www.hatvp.fr/fiche-organisation/?organisation={siren}"
INDIVIDUELS = {"Travailleur indépendant", "Consultant indépendant", "Avocat indépendant"}
DOMAINES_MAX = 8
NOMS_MAX = 12  # organisations d'appartenance, cabinets cités


# --- téléchargement et lecture ------------------------------------------------------

def telecharger_source(config: dict, dossier_raw: Path) -> tuple[Path, str]:
    return fichier_recent(config["url_telechargement"], dossier_raw / SOURCE_ID,
                          Path(config["url_telechargement"]).name,
                          int(config.get("reutiliser_jours", 7)))


def construire_source(config: dict, date_donnees: str, version: str,
                      date_consultation: str | None = None) -> Source:
    return Source(
        id=SOURCE_ID, nom=config["nom"], producteur=config["producteur"], url=config["url"],
        licence=config["licence"], licence_url=config["licence_url"],
        attribution=config["attribution"], date_donnees=date_donnees,
        date_consultation=date_consultation or datetime.now(timezone.utc).isoformat(timespec="seconds"),
        version=version, url_telechargement=config["url_telechargement"], note=config.get("note"),
    )


# seules tables lues (jamais 2_dirigeants, 3_collaborateurs, 11, 13, 14)
TABLES = ("1_informations_generales", "4_clients", "5_affiliations",
          "7_domaines_intervention", "8_objets_activites", "15_exercices")


def lire_archive(chemin: Path) -> dict[str, list[dict]]:
    tables = {}
    with zipfile.ZipFile(chemin) as z:
        for nom in z.namelist():
            base = Path(nom).stem
            if base in TABLES and nom.endswith(".csv"):
                with z.open(nom) as f:
                    texte = io.TextIOWrapper(f, encoding="utf-8", newline="")
                    tables[base] = list(csv.DictReader(texte, delimiter=";"))
    manquantes = set(TABLES) - tables.keys()
    if manquantes:
        raise RuntimeError(f"HATVP : tables absentes de l'archive : {', '.join(sorted(manquantes))}")
    return tables


# --- mise en forme -------------------------------------------------------------------

def _date(v: str) -> str:
    """« 2025-01-01 », « 13/02/2025 09:39:12 », « 03-10-2019 19:29 » → « 13/02/2025 »."""
    v = (v or "").strip().split(" ")[0]
    if len(v) == 10 and v[4] == "-":
        return f"{v[8:10]}/{v[5:7]}/{v[:4]}"
    return v.replace("-", "/")


def _nombre(v: str) -> str:
    v = (v or "").strip()
    if v.endswith(".0"):
        v = v[:-2]
    return v.replace(".", ",")


def declare(ex: dict) -> bool:
    """Exercice dont la déclaration est publiée (les exercices en cours ou non
    encore déclarés n'ont ni date de publication ni montant)."""
    return bool(ex.get("date_publication") or ex.get("montant_depense")
                or ex.get("exercice_sans_activite") == "True")


def resume_exercice(ex: dict, detail: bool) -> str:
    """Dernier exercice en détail (période exacte), les précédents en bref
    (année, ou « 2024-2025 » pour un exercice à cheval)."""
    if detail:
        periode = f"exercice du {_date(ex['date_debut'])} au {_date(ex['date_fin'])}"
    else:
        a, b = ex["date_debut"][:4], ex["date_fin"][:4]
        periode = a if a == b else f"{a}-{b}"
    if ex.get("exercice_sans_activite") == "True" and not ex.get("montant_depense"):
        return f"{periode} : aucune activité déclarée"
    n = _nombre(ex.get("nombre_activites") or "0")
    morceaux = [f"{n} activité{'s' if n not in ('0', '1') else ''}"
                + (" de représentation d'intérêts" if detail else "")]
    if ex.get("montant_depense"):
        morceaux.append(f"dépenses déclarées {ex['montant_depense']}" if detail else ex["montant_depense"])
    if detail and ex.get("nombre_salaries"):
        morceaux.append(f"personnes employées à ces activités : {_nombre(ex['nombre_salaries'])} au plus")
    return f"{periode} : " + ", ".join(morceaux)


def texte_representant(r: dict, exercices: list[dict], domaines: Counter, affiliations: list[str]) -> str:
    lignes = [f"Inscrite au répertoire des représentants d'intérêts de la HATVP"
              + (f" depuis le {_date(r['date_premiere_publication'])}" if r.get("date_premiere_publication") else "")
              + (f" (catégorie : {r['label_categorie_organisation']})" if r.get("label_categorie_organisation") else "")
              + "."]
    if r.get("dateCessation"):
        lignes.append(f"Inscription close le {_date(r['dateCessation'])}.")
    decl = sorted((e for e in exercices if declare(e)), key=lambda e: e["date_fin"], reverse=True)
    if decl:
        lignes.append("Dernier " + resume_exercice(decl[0], True) + ".")
    else:
        lignes.append("Aucun exercice déclaré dans les données publiées.")
    if decl[1:]:
        lignes.append("Exercices précédents : " + " ; ".join(resume_exercice(e, False) for e in decl[1:]) + ".")
    if domaines:
        lignes.append("Domaines d'intervention les plus déclarés (nombre d'activités) : " + ", ".join(
            f"{d} ({n})" for d, n in domaines.most_common(DOMAINES_MAX)) + ".")
    if affiliations:
        noms = affiliations[:NOMS_MAX]
        reste = len(affiliations) - len(noms)
        lignes.append("Organisations d'appartenance déclarées : " + ", ".join(noms)
                      + (f" et {reste} autres" if reste > 0 else "") + ".")
    return " ".join(lignes)


def texte_client(actuels: list[tuple[str, str]], anciens: list[tuple[str, str]]) -> str:
    def liste(xs, mot):
        noms = [f"{n} ({mot} {d})" if d else n for n, d in xs[:NOMS_MAX]]
        reste = len(xs) - len(noms)
        return ", ".join(noms) + (f" et {reste} autres" if reste > 0 else "")
    lignes = []
    if actuels:
        lignes.append(f"Déclarée cliente par {len(actuels)} représentant{'s' if len(actuels) > 1 else ''} "
                      f"d'intérêts inscrit{'s' if len(actuels) > 1 else ''} au répertoire de la HATVP : "
                      + liste(actuels, "depuis le") + ".")
    if anciens:
        pl = "s" if len(anciens) > 1 else ""
        lignes.append(("Anciennement cliente de : " if actuels else
                       f"Déclarée ancienne cliente par {len(anciens)} représentant{pl} d'intérêts "
                       f"inscrit{pl} au répertoire de la HATVP : ") + liste(anciens, "jusqu'au") + ".")
    return " ".join(lignes)


# --- normalisation -------------------------------------------------------------------

def _entite(siren: str) -> str:
    return f"organisation:siren-{siren}"


def _siren(r: dict, cle: str = "identifiant_national", type_cle: str = "type_identifiant_national") -> str | None:
    s = (r.get(cle) or "").replace(" ", "")
    return s if r.get(type_cle) == "SIREN" and len(s) == 9 and s.isdigit() else None


def faits(tables: dict[str, list[dict]], date_donnees: str) -> tuple[list[Fait], dict]:
    reps = {r["representants_id"]: r for r in tables["1_informations_generales"]}
    exercices: dict[str, list[dict]] = {}
    for e in tables["15_exercices"]:
        exercices.setdefault(e["representants_id"], []).append(e)
    rep_exercice = {e["exercices_id"]: e["representants_id"] for e in tables["15_exercices"]}
    rep_activite = {a["activite_id"]: rep_exercice.get(a["exercices_id"]) for a in tables["8_objets_activites"]}
    domaines: dict[str, Counter] = {}
    for d in tables["7_domaines_intervention"]:
        rid = rep_activite.get(d["activite_id"])
        if rid is not None and d.get("domaines_intervention_actions_menees"):
            domaines.setdefault(rid, Counter())[d["domaines_intervention_actions_menees"]] += 1
    affiliations: dict[str, list[str]] = {}
    for a in tables["5_affiliations"]:
        if not a.get("dateCessation") and a.get("denomination_affiliation"):
            noms = affiliations.setdefault(a["representants_id"], [])
            if a["denomination_affiliation"] not in noms:
                noms.append(a["denomination_affiliation"].strip())

    sortie: list[Fait] = []
    k = Counter(representants=len(reps))
    for rid, r in reps.items():
        siren = _siren(r)
        if siren is None:
            k["sans_siren"] += 1
            continue
        if r.get("label_categorie_organisation") in INDIVIDUELS:
            k["individuels_ecartes"] += 1
            continue
        exs = exercices.get(rid, [])
        sortie.append(Fait(
            id=f"{SOURCE_ID}:representant:{siren}", entite=_entite(siren), theme="juridique",
            nature="hatvp_representant",
            date=max((e["date_fin"] for e in exs if declare(e)), default=date_donnees)[:10],
            texte=texte_representant(r, exs, domaines.get(rid, Counter()), affiliations.get(rid, [])),
            source=SOURCE_ID, url=URL_FICHE.format(siren=siren)))
        k["representants_siren"] += 1
        for e in exs:
            if e.get("declaration_incomplete") == "True":
                sortie.append(Fait(
                    id=f"{SOURCE_ID}:incomplete:{siren}:{e['exercices_id']}", entite=_entite(siren),
                    theme="juridique", nature="hatvp_declaration_incomplete", date=date_donnees,
                    texte=(f"Pour l'exercice du {_date(e['date_debut'])} au {_date(e['date_fin'])}, la HATVP "
                           "fait figurer la société dans la liste des représentants d'intérêts n'ayant pas "
                           "communiqué tout ou partie des informations exigibles par la loi "
                           f"(situation au {_date(date_donnees)})."),
                    source=SOURCE_ID, url=URL_FICHE.format(siren=siren)))
                k["declarations_incompletes"] += 1

    # clients : un fait par société cliente, cabinets actuels puis anciens
    par_client: dict[str, dict[str, list]] = {}
    for c in tables["4_clients"]:
        siren = _siren(c, "identifiant_national_client", "type_identifiant_national_client")
        r = reps.get(c["representants_id"])
        if siren is None or r is None:
            k["clients_sans_siren"] += 1
            continue
        if r.get("label_categorie_organisation") in INDIVIDUELS:
            k["clients_de_individuels_ecartes"] += 1
            continue
        cab = (r.get("denomination") or "").strip()
        if not cab:
            continue
        g = par_client.setdefault(siren, {"actuels": [], "anciens": [], "refs": []})
        if c.get("ancienClient") == "True":
            g["anciens"].append((cab, _date(c.get("dateCessation") or c.get("dateDesactivation") or "")))
        else:
            g["actuels"].append((cab, _date(c.get("dateAjout") or "")))
        cs = _siren(r)
        if cab not in [x["libelle"] for x in g["refs"]]:
            g["refs"].append({"libelle": cab, "entites": [_entite(cs)] if cs else [],
                              "_fiche": URL_FICHE.format(siren=cs) if cs else None})
    for siren, g in par_client.items():
        fiche = next((x["_fiche"] for x in g["refs"] if x["_fiche"]), None)
        sortie.append(Fait(
            id=f"{SOURCE_ID}:client:{siren}", entite=_entite(siren), theme="juridique", nature="hatvp_client",
            date=date_donnees, texte=texte_client(g["actuels"], g["anciens"]), source=SOURCE_ID,
            references=[{"libelle": x["libelle"], "entites": x["entites"]} for x in g["refs"]],
            url=fiche))
    k["clients"] = len(par_client)
    return sortie, dict(k)


def normaliser_source(chemin: Path, date_donnees: str, config: dict) -> dict:
    """Les faits désignent des entités `organisation:siren-…` ; la fusion ne
    garde que celles que la base connaît."""
    f, comptes = faits(lire_archive(chemin), date_donnees)
    return {"sources": [construire_source(config, date_donnees, sha256(chemin))], "faits": f,
            "comptes": {SOURCE_ID: comptes}, "avertissements": []}
