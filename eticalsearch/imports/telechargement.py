"""Téléchargement avec cache local (data/raw) et contrôle d'empreinte."""

from __future__ import annotations

import hashlib
import urllib.request
from pathlib import Path

AGENT = "Eticalsearch-import/0.1 (logiciel libre, AGPL-3.0)"


def sha256(chemin: Path) -> str:
    return hashlib.sha256(chemin.read_bytes()).hexdigest()


def telecharger(url: str, destination: Path, empreinte: str | None = None) -> Path:
    """Télécharge `url` vers `destination` sauf si le fichier est déjà là.

    Si `empreinte` est donnée, le fichier doit avoir ce SHA-256 : sinon la
    source a changé sans que config/sources.yaml ait été mis à jour, et
    l'import s'arrête plutôt que d'importer des données non relues.
    """
    if not destination.exists():
        destination.parent.mkdir(parents=True, exist_ok=True)
        requete = urllib.request.Request(url, headers={"User-Agent": AGENT})
        with urllib.request.urlopen(requete, timeout=60) as reponse:
            contenu = reponse.read()
        temporaire = destination.with_suffix(destination.suffix + ".part")
        temporaire.write_bytes(contenu)
        temporaire.rename(destination)
    if empreinte and sha256(destination) != empreinte:
        raise RuntimeError(
            f"{destination} : empreinte {sha256(destination)} différente de celle "
            f"attendue ({empreinte}). Le fichier source a changé : le relire, puis "
            "mettre à jour config/sources.yaml."
        )
    return destination
