"""Égalité professionnelle femmes-hommes (ministère du Travail, Egapro).

Deux jeux de données ouverts (Licence Ouverte 2.0), par SIREN :
  - l'index de l'égalité professionnelle des entreprises et UES de 50
    salariés ou plus : note sur 100 et notes de chaque indicateur, par année ;
  - la représentation des femmes et des hommes parmi les cadres dirigeants
    et les membres des instances dirigeantes (entreprises de 1 000 salariés
    ou plus, loi du 24 décembre 2021).
Mesure préalable : docs/mesure-social.md.

Chaque société reçoit au plus un fait par jeu : l'année la plus récente en
détail, les années précédentes en bref. Ce sont des faits chiffrés, rangés
en « autres faits » (thème social) : ni reproche ni engagement. Les données
ouvertes ne disent pas si une entreprise a pris les mesures de correction
exigées sous 75 points : aucun manquement n'en est tiré.

Aucun nom n'est repris du fichier (raison sociale, nom d'UES) : la fiche
porte le nom de l'entité de la base ; une société d'une UES est citée par
son SIREN, et reliée à son entité quand la base la connaît.
"""

from __future__ import annotations

import re
from datetime import datetime, timezone
from pathlib import Path

from ..modele import Fait, Source
from . import xlsx
from .telechargement import fichier_recent, sha256

SOURCE_INDEX = "egapro_index"
SOURCE_REPRESENTATION = "egapro_representation"
FICHIER_INDEX = "index-egalite-fh.xlsx"
FICHIER_REPRESENTATION = "dgt-export-representation.xlsx"
URL_RECHERCHE = "https://egapro.travail.gouv.fr/index-egapro/recherche?query={siren}"

# colonne → (libellé, note maximale fixée par le décret n° 2019-15)
INDICATEURS = (
    ("Note Ecart rémunération", "écart de rémunération", 40),
    ("Note Ecart taux d'augmentation (hors promotion)",
     "écart de taux d'augmentations individuelles hors promotions", 20),
    ("Note Ecart taux de promotion", "écart de taux de promotions", 15),
    ("Note Ecart taux d'augmentation", "écart de taux d'augmentations individuelles", 35),
    ("Note Retour congé maternité", "augmentations au retour de congé maternité", 15),
    ("Note Hautes rémunérations", "femmes et hommes parmi les dix plus hautes rémunérations", 10),
)
_SIREN = re.compile(r"\((\d{9})\)")


# --- téléchargement ---------------------------------------------------------------

def telecharger_source(config: dict, dossier_raw: Path) -> tuple[Path, str]:
    return fichier_recent(config["url_telechargement"], dossier_raw / config["id"],
                          Path(config["url_telechargement"]).name,
                          int(config.get("reutiliser_jours", 7)))


def construire_source(config: dict, date_donnees: str, version: str,
                      date_consultation: str | None = None) -> Source:
    return Source(
        id=config["id"], nom=config["nom"], producteur=config["producteur"], url=config["url"],
        licence=config["licence"], licence_url=config["licence_url"],
        attribution=config["attribution"], date_donnees=date_donnees,
        date_consultation=date_consultation or datetime.now(timezone.utc).isoformat(timespec="seconds"),
        version=version, url_telechargement=config["url_telechargement"], note=config.get("note"),
    )


# --- mise en forme -------------------------------------------------------------------

def _note(v: str, sur: int | None = None) -> str | None:
    """« 39 » → « 39/40 » ; « NC » → « non calculable » ; vide → None (indicateur
    sans objet pour la tranche d'effectifs)."""
    v = (v or "").strip()
    if not v:
        return None
    if v.upper() == "NC":
        return "non calculable"
    return f"{v}/{sur}" if sur else v


def _entite(siren: str) -> str:
    return f"organisation:siren-{siren}"


def texte_index(annee: str, ligne: dict, siren: str, precedentes: list[tuple[str, str]]) -> str:
    morceaux = [f"Index de l'égalité professionnelle femmes-hommes, indicateurs de l'année {annee} : "
                f"{_note(ligne['Note Index'], 100) or 'non renseigné'}."]
    details = [f"{lib} {n}" for col, lib, sur in INDICATEURS if (n := _note(ligne.get(col, ""), sur))]
    if details:
        morceaux.append("Notes par indicateur : " + " ; ".join(details) + ".")
    tranche = ligne.get("Tranche d'effectifs")
    if tranche:
        morceaux.append(f"Tranche d'effectifs : « {tranche} » salariés.")
    if ligne["Structure"].startswith("Unité"):
        membres = _SIREN.findall(ligne.get("Entreprises UES (SIREN)") or "")
        if ligne["SIREN"] == siren:
            morceaux.append(f"Déclaré pour une unité économique et sociale (UES) de "
                            f"{len(membres) + 1} sociétés.")
        else:
            morceaux.append(f"Déclaré pour l'unité économique et sociale (UES) dont la société fait "
                            f"partie, par la société de SIREN {ligne['SIREN']}.")
    if precedentes:
        morceaux.append("Années précédentes : " + " ; ".join(
            f"{a} : {_note(n, 100) or 'non renseigné'}" for a, n in precedentes) + ".")
    return " ".join(morceaux)


def _pourcentages(ligne: dict, prefixe: str) -> str | None:
    f, h = ligne.get(f"{prefixe}_pourcentage_femmes", ""), ligne.get(f"{prefixe}_pourcentage_hommes", "")
    if not f and not h:
        return None
    if f.upper() == "NC" or h.upper() == "NC":
        return "non calculable"
    return f"{f.replace('.', ',')} % de femmes, {h.replace('.', ',')} % d'hommes"


def texte_representation(annee: str, ligne: dict, precedentes: list[tuple[str, dict]]) -> str:
    def un(l: dict) -> str:
        return (f"cadres dirigeants : {_pourcentages(l, 'Cadres') or 'non renseigné'} ; "
                f"membres des instances dirigeantes : {_pourcentages(l, 'Membres') or 'non renseigné'}")
    texte = (f"Répartition des femmes et des hommes aux postes de direction, déclaration de "
             f"l'année {annee} : {un(ligne)}.")
    if precedentes:
        texte += " Années précédentes : " + " ; ".join(f"{a} : {un(l)}" for a, l in precedentes) + "."
    return texte


# --- normalisation ----------------------------------------------------------------------

def faits_index(lignes, date_donnees: str) -> tuple[list[Fait], dict]:
    """Un fait par société : déclarante, ou membre d'une UES déclarante. Pour
    une même année, la déclaration propre de la société prime sur celle de
    son UES."""
    par_siren: dict[str, dict[str, tuple[int, dict]]] = {}
    lues = 0
    for l in lignes:
        lues += 1
        annee, declarant = l["Année"], l["SIREN"]
        if not re.fullmatch(r"\d{9}", declarant or "") or not re.fullmatch(r"\d{4}", annee or ""):
            continue
        cibles = [(declarant, 0)] + [(s, 1) for s in _SIREN.findall(l.get("Entreprises UES (SIREN)") or "")
                                     if s != declarant]
        for siren, rang in cibles:
            deja = par_siren.setdefault(siren, {}).get(annee)
            if deja is None or rang < deja[0]:
                par_siren[siren][annee] = (rang, l)
    faits = []
    for siren, annees in par_siren.items():
        ordre = sorted(annees, reverse=True)
        derniere = annees[ordre[0]][1]
        precedentes = [(a, annees[a][1]["Note Index"]) for a in ordre[1:]]
        refs = []
        if derniere["SIREN"] != siren:
            refs.append({"libelle": f"SIREN {derniere['SIREN']}", "entites": [_entite(derniere["SIREN"])]})
        faits.append(Fait(
            id=f"{SOURCE_INDEX}:{siren}", entite=_entite(siren), theme="social", nature="egapro_index",
            date=f"{ordre[0]}-12-31", texte=texte_index(ordre[0], derniere, siren, precedentes),
            source=SOURCE_INDEX, references=refs, url=URL_RECHERCHE.format(siren=derniere["SIREN"]),
        ))
    return faits, {"lignes": lues, "societes": len(par_siren)}


def faits_representation(lignes) -> tuple[list[Fait], dict]:
    par_siren: dict[str, dict[str, dict]] = {}
    lues = 0
    for l in lignes:
        lues += 1
        if re.fullmatch(r"\d{9}", l.get("SIREN") or "") and re.fullmatch(r"\d{4}", l.get("Annee_ecarts") or ""):
            par_siren.setdefault(l["SIREN"], {})[l["Annee_ecarts"]] = l
    faits = []
    for siren, annees in par_siren.items():
        ordre = sorted(annees, reverse=True)
        faits.append(Fait(
            id=f"{SOURCE_REPRESENTATION}:{siren}", entite=_entite(siren), theme="social",
            nature="egapro_representation", date=f"{ordre[0]}-12-31",
            texte=texte_representation(ordre[0], annees[ordre[0]], [(a, annees[a]) for a in ordre[1:]]),
            source=SOURCE_REPRESENTATION, url=URL_RECHERCHE.format(siren=siren),
        ))
    return faits, {"lignes": lues, "societes": len(par_siren)}


def normaliser_source(chemins: dict[str, tuple[Path, str]], configs: dict[str, dict]) -> dict:
    """`chemins` : {identifiant de source: (fichier, date des données)}.
    Les faits désignent des entités `organisation:siren-…` ; la fusion ne
    garde que celles que la base connaît."""
    sources, faits, comptes = [], [], {}
    lecteurs = {SOURCE_INDEX: lambda c, d: faits_index(xlsx.dictionnaires(c), d),
                SOURCE_REPRESENTATION: lambda c, d: faits_representation(xlsx.dictionnaires(c))}
    for sid, (chemin, jour) in chemins.items():
        f, k = lecteurs[sid](chemin, jour)
        faits += f
        comptes[sid] = k
        sources.append(construire_source({**configs[sid], "id": sid}, jour, sha256(chemin)))
    return {"sources": sources, "faits": faits, "comptes": comptes, "avertissements": []}
