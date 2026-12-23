"""Reconnaissance de texte des PDF scannés (eticalsearch/inpi/ocr.py)."""

import shutil
import subprocess
import tempfile
import time
import zlib
from pathlib import Path

import pytest

from eticalsearch.inpi import actes, comptes, ocr
from test_inpi import pdf_minimal

SANS_OUTILS = not ocr.disponible()


def test_reglages_depuis_config():
    r = ocr.Reglages.depuis({"ocr_pages_max": 3, "ocr_delai_page": 5})
    assert (r.pages_max, r.delai_page, r.duree_max) == (3, 5.0, 600.0)
    assert ocr.Reglages.depuis({}) == ocr.Reglages()


def test_corriger_siren_seulement_si_cle_valide():
    # « O » pour « 0 », « l » pour « 1 » : corrigés, la clé de Luhn passe
    assert ocr.corriger_siren("Cible SA (775 662 6O4 RCS Paris)") == "Cible SA (775 662 604 RCS Paris)"
    assert ocr.corriger_siren("sous le numéro 652 O14 05l") == "sous le numéro 652 014 051"
    # trois caractères douteux sur neuf : trop incertain, laissé tel quel
    assert ocr.corriger_siren("652 O14 O5l") == "652 O14 O5l"
    # corrigé, la clé ne passerait pas : laissé tel quel
    assert ocr.corriger_siren("775 662 6O5 RCS") == "775 662 6O5 RCS"
    # trop peu de vrais chiffres, ou des mots : intouchés
    assert ocr.corriger_siren("OOl IlO lOO") == "OOl IlO lOO"
    assert ocr.corriger_siren("Société Lille 1234") == "Société Lille 1234"


def test_sans_outils_rien_ne_change(monkeypatch):
    monkeypatch.setattr(shutil, "which", lambda _: None)
    assert not ocr.disponible() and ocr.version() is None
    r = actes.lire(pdf_minimal([]), "985385574", ocr=ocr.Reglages())
    assert r == {"pages": 1, "scanne": True, "constats": []}
    assert comptes.lire(pdf_minimal([]), "672050085", ocr=ocr.Reglages()) == {"pages": 1, "scanne": True}


APPORT = ("Apport par la societe Holding de cent (100) actions de la societe Cible SA (775 662 604 RCS Paris) "
          "evaluees a cent euros. ") * 3


def test_pages_scannees_seules_reconnues(monkeypatch):
    demandees = []

    def lire_pages(pdf, numeros, reglages):
        demandees.extend(numeros)
        return {n: APPORT for n in numeros}

    monkeypatch.setattr(ocr, "lire_pages", lire_pages)
    pages, lues, non_lues = ocr.lire_document(b"", ["texte " * 10, "", "  "], ocr.Reglages())
    assert demandees == [2, 3] and lues == 2 and non_lues == 0
    assert pages[0] == "texte " * 10 and pages[1] == APPORT
    # réglage à 0 ou absent : pas de reconnaissance
    assert ocr.lire_document(b"", ["", ""], None)[1:] == (0, 2)
    assert ocr.lire_document(b"", ["", ""], ocr.Reglages(pages_max=0))[1:] == (0, 2)


def test_acte_scanne_lu_par_ocr_simule(monkeypatch):
    monkeypatch.setattr(ocr, "lire_pages", lambda pdf, numeros, reglages: {n: APPORT for n in numeros})
    r = actes.lire(pdf_minimal([]), "985385574", ocr=ocr.Reglages())
    assert r["scanne"] and r["ocr"] == 1
    (c,) = r["constats"]
    assert (c["siren"], c["nombre"], c["nombre_lettres"]) == ("775662604", 100, 100)


def test_acte_siren_faux_ecarte(monkeypatch):
    """Un chiffre mal lu donne un SIREN dont la clé ne passe pas : aucun constat."""
    faux = APPORT.replace("775 662 604", "775 662 694")
    monkeypatch.setattr(ocr, "lire_pages", lambda pdf, numeros, reglages: {n: faux for n in numeros})
    assert actes.lire(pdf_minimal([]), "985385574", ocr=ocr.Reglages())["constats"] == []


def test_duree_max_arrete_la_lecture(monkeypatch):
    monkeypatch.setattr(ocr, "disponible", lambda: True)
    monkeypatch.setattr(ocr, "_lire_page", lambda pdf, n, dossier, delai: f"page {n}")
    temps = iter([0, 0, 5, 20, 30])
    lus = ocr.lire_pages(b"%PDF", [1, 2, 3, 4], ocr.Reglages(duree_max=10), horloge=lambda: next(temps))
    assert list(lus) == [1, 2]


def pdf_scanne(lignes: list[str], resolution: int = 150) -> bytes:
    """Un PDF d'une page faite d'une seule image (aucun texte) : le texte de
    `lignes` rendu en gris par pdftoppm, puis emballé comme une numérisation."""
    with tempfile.TemporaryDirectory() as d:
        subprocess.run(["pdftoppm", "-r", str(resolution), "-gray", "-singlefile", "-", f"{d}/page"],
                       input=pdf_minimal(lignes), capture_output=True, check=True)
        pgm = Path(d, "page.pgm").read_bytes()
    entete = pgm.split(maxsplit=4)
    largeur, hauteur, pixels = int(entete[1]), int(entete[2]), entete[4]
    image = zlib.compress(pixels[:largeur * hauteur])
    contenu = b"q 595 0 0 842 0 0 cm /Im0 Do Q"
    objets = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Resources << /XObject << /Im0 4 0 R >> >> /Contents 5 0 R >>",
        b"<< /Type /XObject /Subtype /Image /Width %d /Height %d /ColorSpace /DeviceGray /BitsPerComponent 8 "
        b"/Filter /FlateDecode /Length %d >>\nstream\n" % (largeur, hauteur, len(image)) + image + b"\nendstream",
        b"<< /Length %d >>\nstream\n" % len(contenu) + contenu + b"\nendstream",
    ]
    sortie, positions = b"%PDF-1.4\n", []
    for i, o in enumerate(objets, 1):
        positions.append(len(sortie))
        sortie += b"%d 0 obj\n" % i + o + b"\nendobj\n"
    xref = len(sortie)
    sortie += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objets) + 1) + b"".join(b"%010d 00000 n \n" % p for p in positions)
    sortie += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objets) + 1, xref)
    return sortie


@pytest.mark.skipif(SANS_OUTILS, reason="tesseract ou pdftoppm absent")
def test_acte_scanne_lu_par_tesseract():
    pdf = pdf_scanne([
        "Traite d'apport partiel d'actif en date du 12 mai 2026.",
        "La societe Holding fait apport a la societe beneficiaire de cent (100) actions",
        "de la societe Cible SA (775 662 604 RCS Paris), evaluees a cent euros.",
        "Le present traite est etabli en deux exemplaires originaux, conformement a la loi.",
    ])
    assert actes.lire(pdf, "985385574")["scanne"]  # sans réglage : non lu
    debut = time.monotonic()
    r = actes.lire(pdf, "985385574", ocr=ocr.Reglages())
    print(f"\nOCR : {time.monotonic() - debut:.1f} s pour 1 page ({ocr.version()})")
    assert r["scanne"] and r["ocr"] == 1
    (c,) = r["constats"]
    assert (c["siren"], c["nombre"], c["nombre_lettres"]) == ("775662604", 100, 100)
    assert c["date_operation"] == "12 mai 2026"


@pytest.mark.skipif(SANS_OUTILS, reason="tesseract ou pdftoppm absent")
def test_comptes_scannes_lus_par_tesseract():
    pdf = pdf_scanne([
        "Annexe aux comptes annuels de l'exercice clos le 31 decembre 2025.",
        "Les comptes de la societe sont inclus dans les comptes consolides de Carrefour SA,",
        "652 014 051 RCS Evry, societe consolidante du groupe.",
        "Les informations ci-dessus sont donnees a titre indicatif pour l'exercice concerne.",
    ])
    r = comptes.lire(pdf, "672050085", ocr=ocr.Reglages())
    assert r["scanne"] and r["ocr"] == 1 and r["trouve"]["consolidante"] >= 1
    assert "652014051" in r["siren_consolidante"]
