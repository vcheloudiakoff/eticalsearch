"""Import du répertoire Sirene (Insee, Licence Ouverte 2.0), par secteurs.

Lit le stock des unités légales (CSV dans une archive zip, ~30 millions de
lignes) en flux, sans tout charger en mémoire, et ne garde que :
- les activités listées dans config/sources.yaml (`secteurs`, `holdings`,
  et `consommation`, par groupes de la NAF) ;
- les unités actives (`etat`) et diffusibles (statut de diffusion « O ») ;
- les personnes morales (les entrepreneurs individuels sont exclus).

Puis, si `etablissements` est configuré, le stock des établissements (~40
millions de lignes, lu en flux avant les unités légales) : enseignes des
établissements actifs en noms d'usage, et sociétés qui ont un établissement
actif dans un secteur retenu (cas d'Aroma-Zone, enseigne de HYTECK SA).

Sirene identifie l'entreprise ; il ne dit rien de ses propriétaires. Les
entités créées ici n'ont donc ni lien ni fait de détention.

Identifiant : `organisation:siren-<SIREN>` (deux sociétés peuvent porter le
même nom). Le rapprochement avec les entités des autres sources se fera par
config/rapprochements.yaml, jamais par le nom seul.
"""

from __future__ import annotations

import csv
import io
import re
import zipfile
from datetime import datetime, timezone
from pathlib import Path

from ..modele import Entite, Fait, Source
from ..normalisation import cle_societe, nettoyer, normaliser
from .telechargement import sha256, telecharger

SOURCE_ID = "sirene"

TRANCHES_EFFECTIFS = {
    "NN": "non employeuse ou effectif inconnu", "00": "0 salarié",
    "01": "1 ou 2 salariés", "02": "3 à 5 salariés", "03": "6 à 9 salariés",
    "11": "10 à 19 salariés", "12": "20 à 49 salariés", "21": "50 à 99 salariés",
    "22": "100 à 199 salariés", "31": "200 à 249 salariés", "32": "250 à 499 salariés",
    "41": "500 à 999 salariés", "42": "1 000 à 1 999 salariés", "51": "2 000 à 4 999 salariés",
    "52": "5 000 à 9 999 salariés", "53": "10 000 salariés et plus",
}

# Libellés des catégories juridiques les plus courantes ; les autres codes
# sont affichés tels quels.
CATEGORIES_JURIDIQUES = {
    "5202": "Société en nom collectif",
    "5498": "SARL unipersonnelle",
    "5499": "Société à responsabilité limitée (SARL)",
    "5599": "SA à conseil d'administration",
    "5560": "SA coopérative de commerçants détaillants à conseil d'administration",
    "5660": "SA coopérative de commerçants détaillants à directoire",
    "5699": "SA à directoire",
    "5710": "Société par actions simplifiée (SAS)",
    "5720": "SAS à associé unique",
    "6540": "Société civile immobilière",
    "9220": "Association déclarée",
}

CATEGORIES_ENTREPRISE = {"PME": "PME", "ETI": "ETI", "GE": "grande entreprise"}


def telecharger_source(config: dict, dossier_raw: Path) -> Path:
    destination = dossier_raw / SOURCE_ID / config["date_donnees"] / "StockUniteLegale_utf8.zip"
    return telecharger(config["url_telechargement"], destination, config.get("sha256"))


def telecharger_etablissements(config: dict, dossier_raw: Path) -> Path | None:
    e = config.get("etablissements")
    if not e:
        return None
    destination = dossier_raw / SOURCE_ID / config["date_donnees"] / "StockEtablissement_utf8.zip"
    return telecharger(e["url_telechargement"], destination, e.get("sha1"), "sha1")


# valeur masquée d'une information non diffusible (vue le 23/12/2026 : « [ND] »)
NON_DIFFUSIBLE = re.compile(r"\[\s*ND\s*\]", re.I)

ENSEIGNES = ("enseigne1Etablissement", "enseigne2Etablissement", "enseigne3Etablissement",
             "denominationUsuelleEtablissement")


def lire_etablissements(chemin: Path, secteurs: dict[str, str],
                        groupes: dict[str, str]) -> tuple[set[str], dict[str, dict[str, int]]]:
    """Établissements actifs et diffusibles : SIREN qui ont un établissement
    dans un secteur retenu, et enseignes par SIREN (nombre d'établissements)."""
    dans_secteur: set[str] = set()
    enseignes: dict[str, dict[str, int]] = {}
    for l in lignes_csv(chemin):
        if l.get("etatAdministratifEtablissement") != "A" or l.get("statutDiffusionEtablissement") != "O":
            continue
        siren = l["siren"]
        code = l.get("activitePrincipaleEtablissement") or ""
        if code in secteurs or _groupe(code, groupes):
            dans_secteur.add(siren)
        for cle in ENSEIGNES:
            e = nettoyer(l.get(cle) or "")
            if e and not NON_DIFFUSIBLE.fullmatch(e):
                par = enseignes.setdefault(siren, {})
                par[e] = par.get(e, 0) + 1
    return dans_secteur, enseignes


def _alias_etablissements(nom: str, alias: list[str], vues: dict[str, int], maximum: int) -> list[str]:
    """Les enseignes les plus portées, sans doublon du nom ni des alias
    (comparés sans accents, casse ni ponctuation)."""
    def cle(x: str) -> str:
        return re.sub(r"\W", "", normaliser(x))
    deja = {cle(nom), *(cle(a) for a in alias)}
    sortie = []
    for e, _ in sorted(vues.items(), key=lambda x: (-x[1], x[0])):
        if cle(e) and cle(e) not in deja:
            deja.add(cle(e))
            sortie.append(e)
        if len(sortie) >= maximum:
            break
    return sortie


def construire_source(config: dict, date_consultation: str, version: str) -> Source:
    return Source(
        id=SOURCE_ID, nom=config["nom"], producteur=config["producteur"], url=config["url"],
        licence=config["licence"], licence_url=config["licence_url"],
        attribution=config["attribution"], date_donnees=config["date_donnees"],
        date_consultation=date_consultation, version=version,
        url_telechargement=config["url_telechargement"], note=config.get("note"),
    )


def lignes_csv(chemin: Path):
    """Lignes du CSV, que `chemin` soit l'archive zip ou un CSV (tests)."""
    if chemin.suffix == ".zip":
        with zipfile.ZipFile(chemin) as z:
            (nom,) = [n for n in z.namelist() if n.lower().endswith(".csv")]
            with z.open(nom) as brut:
                yield from csv.DictReader(io.TextIOWrapper(brut, encoding="utf-8", newline=""))
    else:
        with chemin.open(encoding="utf-8", newline="") as f:
            yield from csv.DictReader(f)


def _groupe(code: str, groupes: dict[str, str]) -> str | None:
    """Clé de `groupes` qui couvre le code NAF : « 47.7 » couvre « 47.71Z »,
    « 14 » couvre « 14.13Z ». La plus précise l'emporte."""
    for cle in sorted(groupes, key=len, reverse=True):
        if code.startswith(cle if "." in cle else cle + "."):
            return cle
    return None


SANS_SALARIE = {"", "NN", "00"}


def libelle_activite(code: str, secteurs: dict[str, str], groupes: dict[str, str]) -> str | None:
    if code in secteurs:
        return secteurs[code]
    g = _groupe(code, groupes)
    return groupes[g] if g else None


def entite_depuis_ligne(l: dict, secteurs: dict[str, str], groupes: dict[str, str] | None = None) -> Entite:
    siren = l["siren"]
    nom = nettoyer(l["denominationUniteLegale"])
    alias = []
    for cle in ("denominationUsuelle1UniteLegale", "denominationUsuelle2UniteLegale",
                "denominationUsuelle3UniteLegale", "sigleUniteLegale"):
        a = nettoyer(l.get(cle) or "")
        if a and a != nom and a not in alias:
            alias.append(a)
    activite = l["activitePrincipaleUniteLegale"]
    cj = l["categorieJuridiqueUniteLegale"]
    tranche = l.get("trancheEffectifsUniteLegale") or "NN"
    attributs = {
        "siren": siren,
        "activite": activite,
        "activite_libelle": libelle_activite(activite, secteurs, groupes or {}) or activite,
        "activite_naf25": l.get("activitePrincipaleNAF25UniteLegale") or None,
        "categorie_juridique": cj,
        "categorie_juridique_libelle": CATEGORIES_JURIDIQUES.get(cj, f"catégorie juridique {cj}"),
        "date_creation": l.get("dateCreationUniteLegale") or None,
        "effectif": TRANCHES_EFFECTIFS.get(tranche, tranche),
        "annee_effectif": l.get("anneeEffectifsUniteLegale") or None,
        "categorie_entreprise": CATEGORIES_ENTREPRISE.get(l.get("categorieEntreprise") or "") or None,
        "ess": l.get("economieSocialeSolidaireUniteLegale") == "O",
        "societe_mission": l.get("societeMissionUniteLegale") == "O",
    }
    return Entite(
        id=f"organisation:siren-{siren}", nom=nom, genre="organisation", alias=alias,
        identifiants={"siren": siren},
        attributs={SOURCE_ID: {k: v for k, v in attributs.items() if v not in (None, "")}},
        sources=[SOURCE_ID],
    )


def normaliser_source(chemin: Path, config: dict, date_consultation: str | None = None,
                      etablissements: Path | None = None,
                      noms: set[str] | None = None, activites_noms: tuple[str, ...] = (),
                      sirens_en_plus: set[str] | None = None) -> dict:
    """Unités retenues par secteur ; et, si `noms` est donné, dans `par_nom`,
    les unités de toute activité commençant par un préfixe de `activites_noms`
    (mêmes filtres : actives, diffusibles, personnes morales) dont le nom
    (`cle_societe`) est dans `noms`. Sert à Open Food Facts : rattacher une
    société citée par son nom, seulement si ce nom est porté par une seule
    unité.

    Hors secteurs, sont aussi retenues (mêmes filtres) les sociétés à mission
    si `toutes_activites_societes_a_mission` est vrai, et les SIREN de
    `sirens_en_plus` (sociétés citées par leur SIREN : titulaires d'un label
    importé avec `importer_titulaires`, sources environnementales)."""
    date_consultation = date_consultation or datetime.now(timezone.utc).isoformat(timespec="seconds")
    secteurs = {str(k): v for k, v in config["secteurs"].items()}
    secteurs |= {str(k): v for k, v in (config.get("holdings") or {}).items()}
    groupes = {str(k): v for k, v in (config.get("consommation") or {}).items()}
    avec_salaries = {str(k) for k in config.get("consommation_avec_salaries") or []}
    categories = {str(k) for k in config.get("toutes_activites_categories") or []}
    exclues = {str(c) for c in config.get("exclure_categories_juridiques", [])}
    etat = config.get("etat", "A")
    dans_secteur: set[str] = set()
    enseignes: dict[str, dict[str, int]] = {}
    if etablissements:
        # holdings exclues : une holding qui a un siège social ne vend rien
        dans_secteur, enseignes = lire_etablissements(
            etablissements, {str(k): v for k, v in config["secteurs"].items()}, groupes)
    alias_max = int((config.get("etablissements") or {}).get("alias_max", 8))
    missions = bool(config.get("toutes_activites_societes_a_mission"))
    sirens_en_plus = sirens_en_plus or set()
    par_etablissement = par_engagement = 0
    entites, avertissements = [], []
    par_nom: dict[str, list[Entite]] = {}
    activites_noms = tuple(str(a) for a in activites_noms)
    lues = 0
    for l in lignes_csv(chemin):
        lues += 1
        code = l["activitePrincipaleUniteLegale"]
        par_label = False
        if noms and code.startswith(activites_noms):
            cle = cle_societe(l.get("denominationUniteLegale") or "")
            if (cle in noms and l["etatAdministratifUniteLegale"] == etat
                    and l["statutDiffusionUniteLegale"] == "O"
                    and l["categorieJuridiqueUniteLegale"] not in exclues):
                par_nom.setdefault(cle, []).append(entite_depuis_ligne(l, secteurs, groupes))
        if code not in secteurs:
            g = _groupe(code, groupes)
            if g is None:
                if (l.get("categorieEntreprise") or "") in categories:
                    pass
                elif l["siren"] in sirens_en_plus or (
                        missions and l.get("societeMissionUniteLegale") == "O"):
                    par_label = True  # compté une fois tous les filtres passés
                elif (l["siren"] in dans_secteur
                      and (l.get("trancheEffectifsUniteLegale") or "") not in SANS_SALARIE):
                    par_etablissement += 1
                else:
                    continue
            elif g in avec_salaries and (l.get("trancheEffectifsUniteLegale") or "") in SANS_SALARIE:
                continue
        if l.get("nomenclatureActivitePrincipaleUniteLegale") not in ("NAFRev2", "", None):
            continue
        if l["etatAdministratifUniteLegale"] != etat or l["statutDiffusionUniteLegale"] != "O":
            continue
        if l["categorieJuridiqueUniteLegale"] in exclues:
            continue
        if not nettoyer(l.get("denominationUniteLegale") or ""):
            avertissements.append(f"SIREN {l['siren']} : sans dénomination, ignoré")
            continue
        e = entite_depuis_ligne(l, secteurs, groupes)
        if l["siren"] in enseignes:
            e.alias += _alias_etablissements(e.nom, e.alias, enseignes[l["siren"]], alias_max)
        entites.append(e)
        par_engagement += par_label
    return {
        "source": construire_source(config, date_consultation, config.get("sha256") or sha256(chemin)),
        "entites": entites,
        "lues": lues,
        "par_etablissement": par_etablissement,
        "par_engagement": par_engagement,
        "par_nom": par_nom,
        "avertissements": avertissements,
    }


# --- engagements inscrits au répertoire ------------------------------------------

URL_FICHE = "https://annuaire-entreprises.data.gouv.fr/entreprise/{siren}"


def faits_engagements(entites, source: Source) -> list[Fait]:
    """Société à mission et appartenance à l'ESS, telles qu'inscrites au
    répertoire (variables `societeMissionUniteLegale` et
    `economieSocialeSolidaireUniteLegale`, valeur « O »), pour toutes les
    entités de la base qui ont des données Sirene. Le répertoire ne donne pas
    la date de l'inscription : celle du fait est la date des données."""
    date_donnees = source.date_donnees
    jour = _date_fr(date_donnees)
    faits = []
    for e in entites:
        a = e.attributs.get(SOURCE_ID) or {}
        siren = a.get("siren")
        if not siren:
            continue
        if a.get("societe_mission"):
            faits.append(Fait(
                id=f"{SOURCE_ID}:mission:{siren}", entite=e.id, theme="juridique",
                nature="societe_a_mission", date=date_donnees, source=SOURCE_ID,
                texte=("Société à mission (loi Pacte de 2019) : qualité inscrite au répertoire "
                       f"Sirene de l'Insee, données du {jour}. La loi impose à une société à "
                       "mission d'inscrire dans ses statuts une raison d'être et des objectifs "
                       "sociaux et environnementaux, suivis par un comité de mission (ou un "
                       "référent) et vérifiés par un organisme tiers indépendant."),
                url=URL_FICHE.format(siren=siren)))
        if a.get("ess"):
            faits.append(Fait(
                id=f"{SOURCE_ID}:ess:{siren}", entite=e.id, theme="social",
                nature="economie_sociale_solidaire", date=date_donnees, source=SOURCE_ID,
                texte=("Appartient au champ de l'économie sociale et solidaire (loi du 31 juillet "
                       f"2014) selon le répertoire Sirene de l'Insee, données du {jour}."),
                url=URL_FICHE.format(siren=siren)))
    return faits


def _date_fr(iso: str) -> str:
    from .engagements import date_fr
    return date_fr(iso)
