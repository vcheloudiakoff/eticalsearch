"""Reconnaissance de texte (Tesseract) des pages scannées de l'INPI.

Permise pour la collecte en amont, jamais dans la recherche (décidé par
Vincent le 22/12/2026, docs/PLAN.md) : le texte reconnu passe ensuite par les
mêmes règles fixes que le texte des PDF (actes.py, comptes.py).

Outils appelés en sous-processus, installés par le Dockerfile :
`pdftoppm` (poppler-utils) rend une page en image, `tesseract -l fra` la
lit. Sans eux, rien n'est lu : le document reste « scanné, non lu ».

Ni le PDF ni les images ne sont conservés (règle : ne jamais republier les
PDF de l'INPI ni en recopier des extraits) : ils passent par un dossier
temporaire, en mémoire vive (/dev/shm) quand il existe, effacé aussitôt la
page lue ; le texte reconnu ne sort du module que vers les règles.
"""

from __future__ import annotations

import logging
import os
import re
import shutil
import subprocess
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path

from .nombres import siren_valide

journal = logging.getLogger("eticalsearch.inpi")

RESOLUTION = 300   # points par pouce : le réglage conseillé pour Tesseract
SEUIL_PAGE = 20    # caractères : en dessous, la page est tenue pour scannée


@dataclass(frozen=True)
class Reglages:
    """Bornes de la reconnaissance (config/inpi.yaml)."""
    pages_max: int = 40          # pages reconnues au plus par document
    delai_page: float = 60.0     # secondes au plus par page (rendu + lecture)
    duree_max: float = 600.0     # secondes au plus par document

    @classmethod
    def depuis(cls, reglages: dict) -> "Reglages":
        defaut = cls()
        return cls(pages_max=int(reglages.get("ocr_pages_max", defaut.pages_max)),
                   delai_page=float(reglages.get("ocr_delai_page", defaut.delai_page)),
                   duree_max=float(reglages.get("ocr_duree_max", defaut.duree_max)))


def disponible() -> bool:
    """Vrai si pdftoppm et tesseract sont installés."""
    return bool(shutil.which("pdftoppm") and shutil.which("tesseract"))


def version() -> str | None:
    """« tesseract 5.5.0 », ou None si absent."""
    if not shutil.which("tesseract"):
        return None
    try:
        sortie = subprocess.run(["tesseract", "--version"], capture_output=True, text=True, timeout=10)
    except (OSError, subprocess.SubprocessError):
        return None
    lignes = (sortie.stdout or sortie.stderr).splitlines()
    return lignes[0].strip() if lignes else None


def _dossier_temporaire() -> str | None:
    """/dev/shm (mémoire vive) si on peut y écrire, sinon le dossier par défaut."""
    shm = Path("/dev/shm")
    return str(shm) if shm.is_dir() and os.access(shm, os.W_OK) else None


def _lire_page(pdf: Path, numero: int, dossier: Path, delai: float) -> str:
    """Rend la page `numero` (à partir de 1) puis la lit ; l'image est effacée."""
    racine = dossier / f"page{numero}"
    image = racine.with_suffix(".pgm")
    debut = time.monotonic()
    try:
        subprocess.run(["pdftoppm", "-f", str(numero), "-l", str(numero), "-r", str(RESOLUTION),
                        "-gray", "-singlefile", str(pdf), str(racine)],
                       check=True, capture_output=True, timeout=delai)
        reste = max(1.0, delai - (time.monotonic() - debut))
        # un seul fil d'exécution : plus rapide sur un petit serveur partagé
        env = {**os.environ, "OMP_THREAD_LIMIT": "1"}
        sortie = subprocess.run(["tesseract", str(image), "stdout", "-l", "fra"],
                                check=True, capture_output=True, timeout=reste, env=env)
        return sortie.stdout.decode("utf-8", errors="replace")
    finally:
        image.unlink(missing_ok=True)


def lire_pages(pdf: bytes, numeros: list[int], reglages: Reglages = Reglages(),
               horloge=time.monotonic) -> dict[int, str]:
    """Texte reconnu des pages demandées (numérotées à partir de 1).

    Au plus `reglages.pages_max` pages ; arrêt quand `reglages.duree_max` est
    dépassée. Une page en erreur ou trop longue est sautée. Sans outils :
    rien."""
    numeros = numeros[:max(0, reglages.pages_max)]
    if not numeros or not disponible():
        return {}
    lus: dict[int, str] = {}
    debut = horloge()
    with tempfile.TemporaryDirectory(prefix="eticalsearch-ocr-", dir=_dossier_temporaire()) as d:
        dossier = Path(d)
        fichier = dossier / "document.pdf"
        fichier.write_bytes(pdf)
        try:
            for numero in numeros:
                if horloge() - debut > reglages.duree_max:
                    journal.warning("OCR arrêté après %d pages (durée maximale)", len(lus))
                    break
                try:
                    lus[numero] = corriger_siren(_lire_page(fichier, numero, dossier, reglages.delai_page))
                except subprocess.TimeoutExpired:
                    journal.warning("OCR : page %d trop longue, sautée", numero)
                except (OSError, subprocess.CalledProcessError) as e:
                    journal.warning("OCR : page %d illisible (%s)", numero, type(e).__name__)
        finally:
            fichier.unlink(missing_ok=True)
    return lus


# Erreurs typiques de lecture dans un nombre : « O » pour « 0 », « l » ou
# « I » pour « 1 ». Corrigées seulement dans un groupe qui a la forme d'un
# SIREN (3 × 3 caractères), contient au moins 7 vrais chiffres, et dont la
# version corrigée passe la clé de Luhn ; sinon le texte reste tel quel.
_CHIFFRES_DOUTEUX = str.maketrans({"O": "0", "o": "0", "l": "1", "I": "1"})
_C = r"[0-9OolI]"
_GROUPE_SIREN = re.compile(rf"(?<![\w]){_C}{{3}}[ .\u00a0]?{_C}{{3}}[ .\u00a0]?{_C}{{3}}(?![\w])")


def corriger_siren(texte: str) -> str:
    def corrige(m: re.Match) -> str:
        brut = m.group(0)
        if sum(c.isdigit() for c in brut) < 7 or brut.translate(_CHIFFRES_DOUTEUX) == brut:
            return brut
        nouveau = brut.translate(_CHIFFRES_DOUTEUX)
        return nouveau if siren_valide(re.sub(r"\D", "", nouveau)) else brut
    return _GROUPE_SIREN.sub(corrige, texte)


def lire_document(pdf: bytes, pages: list[str], reglages: Reglages | None) -> tuple[list[str], int, int]:
    """Pages scannées (moins de SEUIL_PAGE caractères) remplacées par leur
    texte reconnu. Rend (pages, pages lues par OCR, pages scannées non lues).
    Sans réglages (None) ou sans outils : pages inchangées."""
    vides = [i + 1 for i, p in enumerate(pages) if len(p.strip()) < SEUIL_PAGE]
    if not vides or reglages is None or reglages.pages_max <= 0:
        return pages, 0, len(vides)
    lus = lire_pages(pdf, vides, reglages)
    pages = [lus.get(i + 1, p) for i, p in enumerate(pages)]
    return pages, len(lus), len(vides) - len(lus)
