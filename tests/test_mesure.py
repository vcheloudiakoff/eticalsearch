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
    r = comptes.lire(pdf, "672050085", "Carrefour France")
    assert [(x["nom"], x["siren"]) for x in r["meres"]] == [("carrefour", "652014051")]
    assert r["tronque"] is False
    assert not r["scanne"] and r["trouve"]["consolidante"] >= 2 and r["trouve"]["filiales"] >= 1
    assert "652014051" in r["siren_consolidante"]
    assert "775662604" in r["siren_filiales"]
    assert "672050085" not in r["siren_consolidante"] + r["siren_filiales"]  # pas soi-même
    assert r["trouve"]["dispense"] == 0


def pages(*phrases):
    """Phrases d'essai inventées (sociétés fictives), sur le modèle des
    formulations rencontrées dans les annexes des comptes."""
    return [p.upper() if i % 2 else p for i, p in enumerate(phrases)]


def test_mere_bloc_normalise_avec_siren():
    p = pages("5.4 Comptes consolides. Informations sur l'entité qui établit les états financiers consolidés : "
              "Entité établissant les états financiers consolidés de l'ensemble le plus grand d'entités dont "
              "l'entité fait partie en tant que filiale Nom : Groupe Alpha Siège : 4 quai de la Gare 13002 "
              "Marseille N° d'identification : SIREN 652 014 051")
    (r,) = comptes.meres(p, "775662604", "Beta Télé")
    assert r == {"genre": "consolidante", "nom": "alpha", "siren": "652014051", "part_min": None,
                 "ensemble": "grand", "page": 1}  # « groupe » retiré du nom


def test_mere_nom_avant_le_siege():
    p = pages("2.2 Informations sur l'entité qui établit les états financiers consolidés "
              "Gamma Holding BV Siège 15 Kerkstraat Pays-Bas")
    (r,) = comptes.meres(p, "775662604", "Gamma France")
    assert r["nom"] == "gamma holding bv" and r["siren"] is None


def test_mere_inclus_dans_les_comptes_consolides():
    p = pages("Identité de la société consolidante. Les comptes de la société sont inclus, suivant la méthode "
              "de l'intégration globale, dans les comptes consolidés de : Nom de la société : Delta SA "
              "Capital social : 100 euros RCS Evry 652 014 051")
    (r,) = comptes.meres(p, "775662604", "Delta France")
    assert (r["genre"], r["nom"], r["siren"]) == ("consolidante", "delta sa", "652014051")


def test_mere_integration_fiscale_et_capital():
    p = pages("Elle fait partie d'un groupe d'intégration fiscale dont la société mère est Epsilon SA "
              "(convention du 15/09/2023).",
              "Le capital social est détenu à 100 % par Zeta International SLU. Fin.")
    r = {x["genre"]: x for x in comptes.meres(p, "775662604", "Eta")}
    assert r["integration_fiscale"]["nom"] == "epsilon sa" and r["integration_fiscale"]["part_min"] == 95
    assert r["capital"]["nom"] == "zeta international slu" and r["capital"]["part_min"] == 100


def test_mere_perimetre_et_consolidee_par():
    p = pages("La société fait partie du périmètre de consolidation du groupe Theta, société mère.",
              "La société fait l'objet d'une consolidation selon la méthode de l'intégration globale "
              "par la société Iota – 42 avenue X, immatriculée sous le n° 343 134 763.")
    noms = {(x["nom"], x["siren"]) for x in comptes.meres(p, "775662604", "Theta Produits Frais")}
    assert noms == {("theta", None), ("iota", "343134763")}


def test_mere_pas_soi_meme_ni_formulaire_vide():
    p = pages("Le principe de l'intégration fiscale consiste à faire reprendre par la société tête de groupe "
              "fiscal, à savoir Kappa Télévisions SA, les produits et les charges d'impôt.",
              "Désignation de la société tête de groupe : date de clôture : réduction d'impôt",
              "Les comptes de la société sont intégrés dans les comptes consolidés du groupe ci-dessous : 9.2",
              "Accord de crédit entre Lambda BV en qualité de société mère (parent) et les banques.")
    assert comptes.meres(p, "775662604", "Kappa Télévisions") == []


def test_ligatures_mal_encodees():
    for p in (["Elle fait parɵe d'un groupe d'intégraɵon fiscale dont la société mère est Mu SA (convenɵon)."],
              ["Elle fait parƟe d'un groupe d'intégraƟon Υiscale dont la société mère est Mu SA (convenƟon)."]):
        (r,) = comptes.meres(p, "775662604", "Nu")
        assert r["nom"] == "mu sa"


def test_comptes_consolides_d_une_tete_de_groupe():
    """Les méthodes de consolidation ne sont pas des sociétés mères (fausses
    prises de la mesure du 22/12/2026, sur les comptes consolidés de têtes de groupe)."""
    p = pages("Les filiales sont consolidées par la méthode d'intégration globale, les entreprises associées "
              "sont consolidées par la méthode de mise en équivalence.",
              "Xi est incluse dans les comptes consolidés depuis le 1er janvier 2025.",
              "Sociétés incluses dans les comptes consolidés (filiales et entreprises associées) : voir note 3.",
              "Les sociétés sont intégrées dans le périmètre de consolidation de intégration proportionnelle.",
              "Omicron est consolidée par intégration globale suite à la détention par le groupe de 60 %.")
    assert comptes.meres(p, "775662604", "Pi") == []


def test_comptes_scannes():
    assert comptes.lire(pdf_minimal(["page"]), "672050085") == {"pages": 1, "scanne": True}


def test_echantillon_valide():
    c = mesure.charger(RACINE / "config")
    assert len(c["echantillon"]) == 30
    assert all(comptes.siren_valide(e["siren"]) for e in c["echantillon"])


def test_construire_synthese_rapport():
    resume = {"denomination": "TEST SA", "forme_juridique": "5599", "associe_unique": False,
              "dirigeants": [{"type": "personne", "role": "30"}, {"type": "societe", "role": "73"},
                             {"type": "societe", "role": "71"}],
              "actes": [{}, {}], "confidentiels": {"actes": 1, "bilans": 2},
              "lectures": [{"scanne": True}, {"scanne": False, "constats": [{"x": 1}]}],
              "bilans": [{"type": "C", "date_depot": "2025-07-01"}],
              "comptes_lus": [{"type": "C", "date_cloture": "2024-12-31", "pages": 12, "scanne": False,
                               "trouve": {"consolidante": 2, "filiales": 0, "dispense": 0, "confidentialite": 0},
                               "meres": [{"genre": "consolidante", "nom": "carrefour sa", "siren": "652014051",
                                          "part_min": None, "ensemble": None, "page": 3}],
                               "siren_consolidante": ["652014051"], "siren_filiales": [], "siren_ailleurs": 0}]}
    m = mesure.construire("111111111", resume, "fait", 9, "2026-12-22T12:00:00+00:00", controle={"71", "72"})
    assert m["actes"] == {"publics": 2, "confidentiels": 1, "lus": 2, "scannes": 1, "ocr": 0, "erreurs": 0,
                          "avec_apport": 1}
    assert m["comptes"]["confidentiels"] == 2
    assert m["dirigeants"] == {"personnes": 1, "societes": 1, "controle": 1}  # commissaire aux comptes à part
    ech = [{"siren": "111111111", "nom": "Test", "groupe": "essai"},
           {"siren": "222222222", "nom": "Absente", "groupe": "essai"}]
    s = mesure.synthese(ech, {"111111111": m})
    assert s["mesurees"] == 1 and s["requetes"] == 9
    assert s["documents"]["actes lus scannés"] == "1/2 (50 %)"
    assert s["societes"]["société mère nommée avec son SIREN"] == "1/1 (100 %)"
    texte = mesure.rapport(ech, {"111111111": m}, "2026-12-22")
    assert "mère : carrefour sa (652014051 ; consolide ses comptes)" in texte and "pas encore mesurée" in texte
    assert "| essai | Test | 111111111 | mesurée |" in texte

