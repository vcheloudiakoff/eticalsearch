"""Import du CSV data.gouv.fr recopiant la carte v21.1 (ODC-By 1.0).

Deux colonnes : `nom média`, `propriétaire final` (texte libre, plusieurs
propriétaires séparés par « / »). Pas de chaîne, pas de pourcentage.

Ce module ne rapproche rien : il garde les libellés tels quels. Le
rapprochement avec les entités mdiplo se fait à la fusion, uniquement d'après
config/rapprochements.yaml.
"""

from __future__ import annotations

import csv
from datetime import datetime, timezone
from pathlib import Path

from ..modele import Source
from ..normalisation import decouper_hors_parentheses, nettoyer
from .telechargement import sha256, telecharger

SOURCE_ID = "carte2025"


def telecharger_source(config: dict, dossier_raw: Path) -> Path:
    destination = dossier_raw / SOURCE_ID / (config["sha256"] or "sans-empreinte") / "media-fr.csv"
    return telecharger(config["url_telechargement"], destination, config["sha256"])


def construire_source(config: dict, date_consultation: str, version: str) -> Source:
    return Source(
        id=SOURCE_ID,
        nom=config["nom"],
        producteur=config["producteur"],
        url=config["url"],
        licence=config["licence"],
        licence_url=config["licence_url"],
        attribution=config["attribution"],
        date_donnees=config["date_donnees"],
        date_consultation=date_consultation,
        version=version,
        url_telechargement=config["url_telechargement"],
        note=config.get("note"),
    )


def normaliser_source(chemin: Path, config: dict, date_consultation: str | None = None) -> dict:
    """Renvoie {source, lignes, avertissements} ; lignes = libellés bruts."""
    date_consultation = date_consultation or datetime.now(timezone.utc).isoformat(timespec="seconds")
    avertissements: list[str] = []
    lignes: list[dict] = []
    vus: set[str] = set()
    with chemin.open(encoding="utf-8-sig", newline="") as f:
        for numero, ligne in enumerate(csv.DictReader(f), start=2):
            media = nettoyer(ligne.get("nom média") or "")
            proprietaire = nettoyer(ligne.get("propriétaire final") or "")
            if not media or not proprietaire:
                avertissements.append(f"ligne {numero} : média ou propriétaire vide, ignorée")
                continue
            if media in vus:
                avertissements.append(f"ligne {numero} : « {media} » en double, ignorée")
                continue
            vus.add(media)
            lignes.append({
                "ligne": numero,
                "media": media,
                "proprietaire": proprietaire,
                "segments": decouper_hors_parentheses(proprietaire),
            })
    return {
        "source": construire_source(config, date_consultation, sha256(chemin)),
        "lignes": lignes,
        "avertissements": avertissements,
    }
