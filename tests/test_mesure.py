"""Lecture des comptes (règles fixes) et rapport de la mesure."""

from pathlib import Path

from eticalsearch.inpi import comptes, mesure
from test_inpi import pdf_minimal

RACINE = Path(__file__).resolve().parents[1]


def test_cle_du_siren():
    assert comptes.siren_valide("775662604") and comptes.siren_valide("652014051")
    assert not comptes.siren_valide("123456789") and not comptes.siren_valide("000000000")


def test_comptes_a_lire():
    bilans = [{"id": "k", "type": "K", "date_cloture": "2024-12-31"},
              {"id": "c", "type": "C", "date_cloture": "2024-12-31"},
              {"id": "c0", "type": "C", "date_cloture": "2023-12-31"}]
    assert [b["id"] for b in comptes.a_lire(bilans, 2)] == ["c", "k"]
    assert [b["id"] for b in comptes.a_lire(bilans, 1)] == ["c"]
    assert [b["id"] for b in comptes.a_lire(bilans[:1], 2)] == ["k"]


def test_lecture_consolidante_et_filiales():
    pdf = pdf_minimal([
        "ANNEXE AUX COMPTES ANNUELS. Regles et methodes comptables. Exercice de douze mois.",
        "La societe est incluse dans le perimetre de consolidation de la societe CARREFOUR,",
        "societe consolidante, 652 014 051 RCS Evry. Les comptes consolides sont disponibles au siege.",
        "Tableau des filiales et participations : FILIALE TEST 775 662 604, capital 1 000 euros.",
        "Numero sans cle valide : 123 456 789. Notre propre numero : 672 050 085.",
    ] * 2)
    r = comptes.lire(pdf, "672050085")
    assert not r["scanne"] and r["trouve"]["consolidante"] >= 2 and r["trouve"]["filiales"] >= 1
    assert "652014051" in r["siren_consolidante"]
    assert "775662604" in r["siren_filiales"]
    assert "672050085" not in r["siren_consolidante"] + r["siren_filiales"]  # pas soi-même
    assert r["trouve"]["dispense"] == 0


def test_comptes_scannes():
    assert comptes.lire(pdf_minimal(["page"]), "672050085") == {"pages": 1, "scanne": True}


def test_echantillon_valide():
    c = mesure.charger(RACINE / "config")
    assert len(c["echantillon"]) == 30
    assert all(comptes.siren_valide(e["siren"]) for e in c["echantillon"])


def test_construire_synthese_rapport():
    resume = {"denomination": "TEST SA", "forme_juridique": "5599", "associe_unique": False,
              "dirigeants": [{"type": "personne"}, {"type": "societe"}],
              "actes": [{}, {}], "confidentiels": {"actes": 1, "bilans": 2},
              "lectures": [{"scanne": True}, {"scanne": False, "constats": [{"x": 1}]}],
              "bilans": [{"type": "C", "date_depot": "2025-07-01"}],
              "comptes_lus": [{"type": "C", "date_cloture": "2024-12-31", "pages": 12, "scanne": False,
                               "trouve": {"consolidante": 2, "filiales": 0, "dispense": 0, "confidentialite": 0},
                               "siren_consolidante": ["652014051"], "siren_filiales": [], "siren_ailleurs": 0}]}
    m = mesure.construire("111111111", resume, "fait", 9, "2026-12-22T12:00:00+00:00")
    assert m["actes"] == {"publics": 2, "confidentiels": 1, "lus": 2, "scannes": 1, "erreurs": 0, "avec_apport": 1}
    assert m["comptes"]["confidentiels"] == 2 and m["dirigeants"] == {"personnes": 1, "societes": 1}
    ech = [{"siren": "111111111", "nom": "Test", "groupe": "essai"},
           {"siren": "222222222", "nom": "Absente", "groupe": "essai"}]
    s = mesure.synthese(ech, {"111111111": m})
    assert s["mesurees"] == 1 and s["requetes"] == 9
    assert s["documents"]["actes lus scannés"] == "1/2 (50 %)"
    assert s["societes"]["société consolidante nommée avec un SIREN"] == "1/1 (100 %)"
    texte = mesure.rapport(ech, {"111111111": m}, "2026-12-22")
    assert "652014051" in texte and "pas encore mesurée" in texte
    assert "| essai | Test | 111111111 | mesurée |" in texte
