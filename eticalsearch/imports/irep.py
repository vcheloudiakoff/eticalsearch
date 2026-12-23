"""Import du registre français des émissions polluantes (IREP, Géorisques,
Licence Ouverte 2.0) : rejets et déchets déclarés chaque année par les
établissements industriels. Mesure préalable : docs/mesure-environnement.md.

Fait neutre (thème « environnement », sans rubrique) : une déclaration au
registre est une obligation, pas un manquement ; une quantité au-dessus du
seuil de déclaration n'est pas un dépassement de valeur limite.

Règles :
- l'archive d'une année (`files.georisques.fr/irep/<année>.zip`) donne les
  établissements avec leur SIRET : la société est le SIREN (9 premiers
  chiffres) ;
- un fait par société et par année, qui additionne ses établissements :
  polluants déclarés au-dessus du seuil (les « < seuil » sont comptés à part,
  sans quantité), par milieu, les plus grandes quantités d'abord (au plus
  `POLLUANTS_MAX`), puis les déchets produits (dangereux, non dangereux) ;
- lien vers la fiche Géorisques de l'établissement aux plus fortes émissions
  (l'identifiant IREP est le code de l'installation classée).
"""

from __future__ import annotations

import csv
import io
import zipfile
from datetime import datetime, timezone
from pathlib import Path

from ..modele import Fait, Source
from .bilans_ges import tonnes
from .telechargement import telecharger

SOURCE_ID = "irep"
FICHE = "https://www.georisques.gouv.fr/risques/installations/donnees/details/{id}"
POLLUANTS_MAX = 8
CO2_TOTAL = "Dioxyde de carbone (CO2) total"
CO2_PARTS = ("Dioxyde de carbone (CO2) d'origine biomasse", "Dioxyde de carbone (CO2) d'origine non biomasse")
MILIEUX = {"Air": "dans l'air", "Eau (direct)": "dans l'eau (rejet direct)",
           "Eau (indirect)": "dans l'eau (rejet raccordé à une station d'épuration)", "Sol": "dans le sol"}
COMMUNES_MAX = 5


def telecharger_source(config: dict, dossier_raw: Path) -> Path:
    url = config["url_telechargement"]
    return telecharger(url, dossier_raw / SOURCE_ID / str(config["annee"]) / url.rsplit("/", 1)[1],
                       config.get("sha256"))


def _csv(archive: zipfile.ZipFile, nom: str) -> list[dict]:
    """Fichier `nom` de l'archive, où qu'il soit rangé (« 2025/emissions.csv »)."""
    chemin = next((n for n in archive.namelist() if n.rsplit("/", 1)[-1].lower() == nom.lower()), None)
    if chemin is None:
        return []
    texte = archive.read(chemin).decode("utf-8-sig")
    return list(csv.DictReader(io.StringIO(texte), delimiter=";"))


def _nombre(valeur: str) -> float | None:
    try:
        return float((valeur or "").replace(",", ".").replace(" ", ""))
    except ValueError:
        return None


def lire(chemin: Path) -> dict:
    with zipfile.ZipFile(chemin) as a:
        return {
            "etablissements": _csv(a, "etablissements.csv"),
            "emissions": _csv(a, "emissions.csv"),
            "dechets_dangereux": _csv(a, "Prod_dechets_dangereux.csv"),
            "dechets_non_dangereux": _csv(a, "Prod_dechets_non_dangereux.csv"),
        }


def _siren(siret: str) -> str | None:
    s = (siret or "").strip().replace(" ", "")
    return s[:9] if len(s) == 14 and s.isdigit() else None


def sirens_cites(donnees: dict) -> set[str]:
    return {s for e in donnees["etablissements"] if (s := _siren(e.get("numero_siret")))}


def quantite(kg: float) -> str:
    return f"{tonnes(kg / 1000)} t" if kg >= 1000 else f"{tonnes(kg)} kg"


def texte_societe(annee: str, etabs: list[dict], emissions: dict, sous_seuil: int,
                  dechets: dict[str, float]) -> str:
    communes = sorted({(e.get("commune") or "").strip().title() for e in etabs} - {""})
    n = len(etabs)
    texte = (f"Registre des émissions polluantes, déclarations pour {annee} : "
             f"{n} établissement{'s' if n > 1 else ''}")
    if communes:
        texte += " (" + ", ".join(communes[:COMMUNES_MAX]) + (
            f" et {len(communes) - COMMUNES_MAX} autres communes" if len(communes) > COMMUNES_MAX else "") + ")"
    texte += "."
    if emissions:
        # le CO2 total suffit : ses deux parts (biomasse, non biomasse) ne sont pas répétées
        totaux_co2 = {m for (m, p) in emissions if p.startswith(CO2_TOTAL)}
        rangees = sorted(((k, q) for k, q in emissions.items()
                          if not (k[0] in totaux_co2 and k[1].startswith(CO2_PARTS))),
                         key=lambda x: -x[1])
        par_milieu: dict[str, list[str]] = {}
        for (milieu, polluant), q in rangees[:POLLUANTS_MAX]:
            par_milieu.setdefault(milieu, []).append(f"{polluant} {quantite(q)}")
        texte += " Rejets déclarés au-dessus du seuil de déclaration, " + " ; ".join(
            f"{MILIEUX.get(m, m.lower())} : " + ", ".join(ps) for m, ps in par_milieu.items())
        if len(rangees) > POLLUANTS_MAX:
            texte += f" ; et {len(rangees) - POLLUANTS_MAX} autres rejets au-dessus du seuil"
        texte += "."
    elif sous_seuil:
        texte += " Aucun rejet déclaré au-dessus du seuil de déclaration."
    if sous_seuil:
        texte += f" {sous_seuil} déclaration{'s' if sous_seuil > 1 else ''} « sous le seuil », sans quantité publiée."
    d = [f"{lib} {tonnes(t)} t" for lib, t in dechets.items() if t]
    if d:
        texte += " Déchets produits : " + ", ".join(d) + "."
    texte += (" Un rejet au-dessus du seuil de déclaration doit être déclaré ; "
              "ce n'est pas un dépassement de valeur limite.")
    return texte


def construire_source(config: dict, date_consultation: str, version: str) -> Source:
    return Source(
        id=SOURCE_ID, nom=config["nom"], producteur=config["producteur"], url=config["url"],
        licence=config["licence"], licence_url=config["licence_url"],
        attribution=config["attribution"], date_donnees=config["date_donnees"],
        date_consultation=date_consultation, version=version,
        url_telechargement=config["url_telechargement"], note=config.get("note"),
    )


def normaliser_source(chemin: Path, connus: dict[str, str], config: dict,
                      donnees: dict | None = None, date_consultation: str | None = None) -> dict:
    date_consultation = date_consultation or datetime.now(timezone.utc).isoformat(timespec="seconds")
    donnees = donnees or lire(chemin)
    annee = str(config["annee"])
    societe_de = {}  # identifiant IREP → SIREN
    etabs: dict[str, list[dict]] = {}
    for e in donnees["etablissements"]:
        s = _siren(e.get("numero_siret"))
        if s:
            societe_de[e["identifiant"]] = s
            etabs.setdefault(s, []).append(e)
    emissions: dict[str, dict] = {}
    par_etab: dict[str, float] = {}
    sous_seuil: dict[str, int] = {}
    for x in donnees["emissions"]:
        s = societe_de.get(x["identifiant"])
        if s is None:
            continue
        q = _nombre(x.get("quantite"))
        if q is None:
            sous_seuil[s] = sous_seuil.get(s, 0) + 1
            continue
        if (x.get("unite") or "kg/an") != "kg/an":
            continue  # unité inattendue : rien n'est converti à l'aveugle
        cle = (x["milieu"], x["polluant"])
        emissions.setdefault(s, {})[cle] = emissions.get(s, {}).get(cle, 0) + q
        par_etab[x["identifiant"]] = par_etab.get(x["identifiant"], 0) + q
    dechets: dict[str, dict[str, float]] = {}
    for cle, libelle in (("dechets_dangereux", "dangereux"), ("dechets_non_dangereux", "non dangereux")):
        for x in donnees[cle]:
            s = societe_de.get(x["identifiant"])
            q = _nombre(x.get("quantite"))
            if s is None or q is None or (x.get("unite") or "tonnes/an") != "tonnes/an":
                continue
            d = dechets.setdefault(s, {"dangereux": 0.0, "non dangereux": 0.0})
            d[libelle] += q
    faits = []
    for s, es in sorted(etabs.items()):
        if s not in connus:
            continue
        principal = max(es, key=lambda e: (par_etab.get(e["identifiant"], 0), e["identifiant"]))
        faits.append(Fait(
            id=f"{SOURCE_ID}:{annee}:{s}", entite=connus[s], theme="environnement",
            nature="irep_declaration", date=config["date_donnees"],
            texte=texte_societe(annee, es, emissions.get(s, {}), sous_seuil.get(s, 0), dechets.get(s, {})),
            source=SOURCE_ID, url=FICHE.format(id=principal["identifiant"])))
    return {
        "source": construire_source(config, date_consultation, config.get("sha256") or annee),
        "faits": faits,
        "compte": {"etablissements": len(donnees["etablissements"]), "societes": len(etabs),
                   "rattachees": sum(1 for s in etabs if s in connus)},
        "avertissements": [],
    }
