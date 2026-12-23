"""Import des bilans d'émissions de gaz à effet de serre (BEGES) publiés sur
la plateforme de l'ADEME (jeu « Bilan GES », data.ademe.fr, Licence Ouverte
2.0). Mesure préalable : docs/mesure-environnement.md.

Un bilan publié est un fait neutre (thème « environnement », sans rubrique) :
l'obligation de publier existe (article L229-25 du code de l'environnement)
mais aucune liste officielle des sociétés soumises qui n'ont pas publié n'est
en données ouvertes ; on ne déduit jamais un manquement de l'absence d'un
bilan.

Règles :
- seuls les bilans de type « Entreprise » ou « Association » sont lus ; la
  société est désignée par le SIREN principal du bilan ;
- un fait par société : son bilan le plus récent (année de reporting, puis
  date de publication), avec les années et totaux des bilans précédents ;
- une société citée parmi les « entités consolidées » d'un bilan dont elle
  n'est pas le SIREN principal reçoit un fait court qui renvoie au bilan ;
- les colonnes nominatives du jeu (responsable du suivi, fonction,
  téléphone, courriel) ne sont jamais téléchargées.

Les émissions sont en tonnes équivalent CO2 (tCO2e), telles que publiées,
par catégorie de la méthode réglementaire : catégorie 1 (émissions directes,
« scope 1 »), 2 (indirectes liées à l'énergie, « scope 2 »), 3 à 6 (autres
émissions indirectes, « scope 3 »). Les totaux de deux bilans ne sont pas
toujours comparables (périmètre, méthode v4 ou v5, postes renseignés).
"""

from __future__ import annotations

import csv
import gzip
import io
import re
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

from ..modele import Fait, Source
from .telechargement import sha256

SOURCE_ID = "bilans_ges"
AGENT = "Eticalsearch/0.1 (logiciel libre, AGPL-3.0)"
FICHE = "https://bilans-ges.ademe.fr/bilans/consultation/{id}/fiche-identite"
TYPES = ("Entreprise", "Association")

# postes de la méthode réglementaire (colonnes « Emissions publication Pc.p »)
POSTES = {1: ("1.1", "1.2", "1.3", "1.4", "1.5"), 2: ("2.1", "2.2"),
          3: ("3.1", "3.2", "3.3", "3.4", "3.5", "4.1", "4.2", "4.3", "4.4", "4.5",
              "5.1", "5.2", "5.3", "5.4", "6.1")}
COLONNES = ["id", "methode_beges_v4v5", "date_de_publication", "type_de_structure",
            "raison_sociale", "siren_principal", "siren_des_entites_consolidees",
            "mode_de_consolidation", "annee_de_reporting"] + [
    f"emissions_publication_p{p.replace('.', '')}" for ps in POSTES.values() for p in ps]


# --- téléchargement -----------------------------------------------------------

def telecharger_source(config: dict, dossier_raw: Path) -> Path:
    """Toutes les lignes, colonnes `COLONNES` seulement, en CSV gzippé ;
    gardé dans data/raw/bilans_ges/<date d'extraction>/ (rejouable)."""
    chemin = dossier_raw / SOURCE_ID / config["date_extraction"] / "bilans.csv.gz"
    if chemin.exists():
        return chemin
    chemin.parent.mkdir(parents=True, exist_ok=True)
    url = config["api"] + "?" + urllib.parse.urlencode(
        {"select": ",".join(COLONNES), "size": 10000, "format": "csv"})
    morceaux, entete = [], None
    while url:
        requete = urllib.request.Request(url, headers={"User-Agent": AGENT})
        with urllib.request.urlopen(requete, timeout=300) as r:
            texte = r.read().decode("utf-8-sig")
            lien = r.headers.get("Link") or ""
        lignes = texte.splitlines(keepends=True)
        if lignes:
            entete = entete or lignes[0]
            morceaux += lignes[1:]
        m = re.search(r"<([^>]+)>;\s*rel=\"?next", lien)
        url = m.group(1) if m else None
    temporaire = chemin.with_suffix(".part")
    temporaire.write_bytes(gzip.compress(((entete or "") + "".join(morceaux)).encode("utf-8")))
    temporaire.rename(chemin)
    return chemin


def lire(chemin: Path) -> list[dict]:
    """Lignes du CSV, clés = libellés des colonnes de data.ademe.fr."""
    with gzip.open(chemin, "rt", encoding="utf-8") as f:
        return list(csv.DictReader(io.StringIO(f.read().lstrip("\ufeff"))))


# --- lecture ------------------------------------------------------------------------

def _siren(valeur) -> str | None:
    v = re.sub(r"\D", "", str(valeur or ""))
    return v.zfill(9) if 1 <= len(v) <= 9 else None


def _consolides(valeur: str) -> list[str]:
    return [s for s in (_siren(x) for x in re.split(r"[,; ]+", valeur or "")) if s]


def _nombre(valeur) -> float | None:
    try:
        return float(str(valeur).replace(",", "."))
    except (TypeError, ValueError):
        return None


def _champ(ligne: dict, *noms: str) -> str:
    """Valeur d'une colonne, par sa clé d'API ou son libellé (export CSV)."""
    for n in noms:
        if n in ligne:
            return ligne[n] or ""
    return ""


def bilan(ligne: dict) -> dict:
    """Une ligne du jeu, mise à plat : SIREN, année, totaux par catégorie."""
    totaux = {}
    for cat, postes in POSTES.items():
        valeurs = [_nombre(_champ(ligne, f"emissions_publication_p{p.replace('.', '')}",
                                  f"Emissions publication P{p}")) for p in postes]
        valeurs = [v for v in valeurs if v is not None]
        totaux[cat] = sum(valeurs) if valeurs else None
    annee = _champ(ligne, "annee_de_reporting", "Année de reporting")
    return {
        "id": _champ(ligne, "id", "Id"),
        "type": _champ(ligne, "type_de_structure", "Type de structure"),
        "nom": _champ(ligne, "raison_sociale", "Raison sociale"),
        "siren": _siren(_champ(ligne, "siren_principal", "SIREN principal")),
        "consolides": _consolides(_champ(ligne, "siren_des_entites_consolidees",
                                         "SIREN des entités consolidées")),
        "annee": int(annee) if annee.isdigit() else None,
        "publication": _champ(ligne, "date_de_publication", "Date de publication")[:10] or None,
        "methode": _champ(ligne, "methode_beges_v4v5", "Méthode BEGES (V4,V5)"),
        "totaux": totaux,
    }


def sirens_cites(lignes: list[dict]) -> set[str]:
    """SIREN principaux des bilans lus (pour ajouter ces sociétés depuis Sirene)."""
    return {b["siren"] for b in map(bilan, lignes) if b["type"] in TYPES and b["siren"]}


# --- mise en forme ------------------------------------------------------------------

def tonnes(x: float) -> str:
    if x >= 100:
        t = f"{round(x):,}"
    elif x >= 1:
        t = f"{x:,.1f}".removesuffix(".0")
    else:
        t = f"{x:.2f}".rstrip("0").rstrip(".")
    return t.replace(",", "\u202f").replace(".", ",")


def date_fr(iso: str | None) -> str:
    if not iso:
        return "date inconnue"
    a, m, j = iso[:10].split("-")
    return f"{j}/{m}/{a}"


def total(b: dict) -> float | None:
    v = [x for x in b["totaux"].values() if x is not None]
    return sum(v) if v else None


def texte_bilan(b: dict, precedents: list[dict]) -> str:
    t = total(b)
    debut = (f"Bilan d'émissions de gaz à effet de serre de l'année {b['annee']} publié sur la "
             f"plateforme de l'ADEME le {date_fr(b['publication'])}"
             + (f" (méthode {b['methode']})" if b["methode"] else "") + " : ")
    if t is None:
        texte = debut + "aucune émission chiffrée dans les données ouvertes."
    else:
        libelles = {1: "catégorie 1 (émissions directes, scope 1)",
                    2: "catégorie 2 (énergie, scope 2)",
                    3: "catégories 3 à 6 (autres émissions indirectes, scope 3)"}
        parts = [f"{libelles[c]} {tonnes(v)} t" for c, v in b["totaux"].items() if v is not None]
        manque = [libelles[c].split(" (")[0] for c, v in b["totaux"].items() if v is None]
        texte = debut + f"{tonnes(t)} tCO2e déclarées, dont " + ", ".join(parts) + "."
        if manque:
            texte += " Non renseigné : " + ", ".join(manque) + "."
    if len(b["consolides"]) > 1:
        texte += f" Bilan consolidé de {len(b['consolides'])} sociétés (SIREN listés sur la fiche)."
    if precedents:
        morceaux = []
        for p in precedents[:4]:
            tp = total(p)
            morceaux.append(f"{p['annee']} ({tonnes(tp)} t)" if tp is not None else str(p["annee"]))
        texte += " Bilans précédents publiés : " + ", ".join(morceaux)
        if len(precedents) > 4:
            texte += f" et {len(precedents) - 4} autres"
        texte += ". Les totaux de deux bilans ne sont pas toujours comparables (périmètre, méthode)."
    return texte


# --- normalisation ------------------------------------------------------------------

def construire_source(config: dict, date_consultation: str, version: str) -> Source:
    return Source(
        id=SOURCE_ID, nom=config["nom"], producteur=config["producteur"], url=config["url"],
        licence=config["licence"], licence_url=config["licence_url"],
        attribution=config["attribution"], date_donnees=config["date_extraction"],
        date_consultation=date_consultation, version=version,
        url_telechargement=config["api"], note=config.get("note"),
    )


def _cle(b: dict) -> tuple:
    return (b["annee"] or 0, b["publication"] or "")


def normaliser_source(chemin: Path, connus: dict[str, str], config: dict,
                      donnees: list[dict] | None = None, date_consultation: str | None = None) -> dict:
    """`connus` : SIREN → identifiant d'entité ; seules ces sociétés reçoivent un fait.
    `donnees` : lignes déjà lues (`lire`)."""
    date_consultation = date_consultation or datetime.now(timezone.utc).isoformat(timespec="seconds")
    lignes = donnees if donnees is not None else lire(chemin)
    bilans = [b for b in map(bilan, lignes) if b["type"] in TYPES and b["siren"] and b["annee"]]
    par_siren: dict[str, list[dict]] = {}
    for b in bilans:
        par_siren.setdefault(b["siren"], []).append(b)
    faits: list[Fait] = []
    for siren, bs in sorted(par_siren.items()):
        if siren not in connus:
            continue
        bs.sort(key=_cle, reverse=True)
        dernier = bs[0]
        faits.append(Fait(
            id=f"{SOURCE_ID}:{siren}", entite=connus[siren], theme="environnement",
            nature="bilan_ges", date=dernier["publication"] or f"{dernier['annee']}-12-31",
            texte=texte_bilan(dernier, [p for p in bs[1:] if p["annee"] != dernier["annee"]]),
            source=SOURCE_ID, url=FICHE.format(id=dernier["id"])))
    # sociétés comprises dans le bilan consolidé d'une autre : dernier bilan qui les cite
    avec_fait = {f.entite for f in faits}
    consolidees: dict[str, dict] = {}
    for b in bilans:
        for s in b["consolides"]:
            if s != b["siren"] and s in connus and (s not in consolidees or _cle(b) > _cle(consolidees[s])):
                consolidees[s] = b
    n_consolidees = 0
    for s, b in sorted(consolidees.items()):
        if connus[s] in avec_fait:
            continue
        n_consolidees += 1
        tete = connus.get(b["siren"])
        faits.append(Fait(
            id=f"{SOURCE_ID}:consolide:{s}", entite=connus[s], theme="environnement",
            nature="bilan_ges_consolide", date=b["publication"] or f"{b['annee']}-12-31",
            texte=(f"Comprise dans le bilan d'émissions de gaz à effet de serre de l'année {b['annee']} "
                   f"publié par {b['nom']} (SIREN {b['siren']}) sur la plateforme de l'ADEME le "
                   f"{date_fr(b['publication'])}, consolidé pour {len(b['consolides'])} sociétés."),
            source=SOURCE_ID, url=FICHE.format(id=b["id"]),
            references=[{"libelle": b["nom"], "entites": [tete]}] if tete else []))
    return {
        "source": construire_source(config, date_consultation, config.get("sha256") or sha256(chemin)[:16]),
        "faits": faits,
        "compte": {"bilans": len(bilans), "societes": len(par_siren),
                   "rattachees": sum(1 for s in par_siren if s in connus),
                   "consolidees": n_consolidees},
        "avertissements": [],
    }
