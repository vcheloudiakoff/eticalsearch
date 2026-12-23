"""Téléchargement avec cache local (data/raw) et contrôle d'empreinte."""

from __future__ import annotations

import hashlib
import shutil
import urllib.request
from pathlib import Path

AGENT = "Eticalsearch-import/0.1 (logiciel libre, AGPL-3.0)"


def empreinte_fichier(chemin: Path, algo: str = "sha256") -> str:
    """Empreinte calculée en flux : le stock des établissements Sirene pèse 3 Go."""
    h = hashlib.new(algo)
    with chemin.open("rb") as f:
        for bloc in iter(lambda: f.read(1 << 20), b""):
            h.update(bloc)
    return h.hexdigest()


def sha256(chemin: Path) -> str:
    return empreinte_fichier(chemin, "sha256")


def telecharger(url: str, destination: Path, empreinte: str | None = None, algo: str = "sha256") -> Path:
    """Télécharge `url` vers `destination` sauf si le fichier est déjà là.

    Si `empreinte` est donnée, le fichier doit avoir ce SHA-256 : sinon la
    source a changé sans que config/sources.yaml ait été mis à jour, et
    l'import s'arrête plutôt que d'importer des données non relues.
    """
    if not destination.exists():
        destination.parent.mkdir(parents=True, exist_ok=True)
        requete = urllib.request.Request(url, headers={"User-Agent": AGENT})
        temporaire = destination.with_suffix(destination.suffix + ".part")
        with urllib.request.urlopen(requete, timeout=60) as reponse, temporaire.open("wb") as f:
            shutil.copyfileobj(reponse, f, 1 << 20)  # en flux, jamais tout en mémoire
        temporaire.rename(destination)
    if empreinte and (calculee := empreinte_fichier(destination, algo)) != empreinte:
        raise RuntimeError(
            f"{destination} : empreinte {algo} {calculee} différente de celle "
            f"attendue ({empreinte}). Le fichier source a changé : le relire, puis "
            "mettre à jour config/sources.yaml."
        )
    return destination


def fichier_recent(url: str, dossier: Path, nom: str, reutiliser_jours: int = 7,
                   aujourd_hui=None) -> tuple[Path, str]:
    """Fichier publié à une adresse fixe et mis à jour en continu (Egapro,
    HATVP) : pas d'empreinte figée d'avance. Le dernier fichier téléchargé est
    repris s'il a moins de `reutiliser_jours` jours, sinon celui du jour est
    téléchargé dans `dossier/<date du jour>/nom`. Renvoie (chemin, date)."""
    from datetime import date
    aujourd_hui = aujourd_hui or date.today()
    deja = sorted((p.parent.name for p in dossier.glob(f"*/{nom}")), reverse=True)
    recents = [j for j in deja if (aujourd_hui - date.fromisoformat(j)).days < reutiliser_jours]
    jour = recents[0] if recents else aujourd_hui.isoformat()
    return telecharger(url, dossier / jour / nom), jour

def telecharger_recent(fichiers: dict[str, str], dossier: Path, reutiliser_jours: int = 7,
                       aujourd_hui=None) -> tuple[dict[str, Path], str]:
    """Petits fichiers publiés sans version figée (listes mises à jour par
    leur producteur) : `fichiers` = {nom local: url}. Les fichiers déjà
    téléchargés depuis moins de `reutiliser_jours` jours sont repris ; sinon
    ceux du jour. Renvoie les chemins et le jour du téléchargement (nom du
    dossier) ; l'empreinte est calculée à la lecture, pour le rapport."""
    from datetime import date
    aujourd_hui = aujourd_hui or date.today()
    deja = sorted((p.name for p in dossier.glob("*")
                   if p.is_dir() and all((p / n).exists() for n in fichiers)), reverse=True)
    recents = [j for j in deja if (aujourd_hui - date.fromisoformat(j)).days < reutiliser_jours]
    jour = recents[0] if recents else aujourd_hui.isoformat()
    return {n: telecharger(u, dossier / jour / n) for n, u in fichiers.items()}, jour


def lire_json(url: str):
    """Métadonnées d'un jeu de données (date de mise à jour), en JSON."""
    import json
    requete = urllib.request.Request(url, headers={"User-Agent": AGENT})
    with urllib.request.urlopen(requete, timeout=60) as reponse:
        return json.load(reponse)
