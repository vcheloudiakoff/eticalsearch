"""Banc d'essai du repli web : grille, notes, synthèse et recommandation."""

from pathlib import Path

import pytest

from eticalsearch import banc
from eticalsearch.repli import modeles as repli_modeles

CONFIG = Path(__file__).resolve().parents[1] / "config"


@pytest.fixture(scope="module")
def reglages():
    return repli_modeles.charger(CONFIG)


@pytest.fixture(scope="module")
def b():
    return banc.charger(CONFIG)


def test_vingt_entites_avec_attendu_et_reference(b):
    assert len(b["entites"]) == 20
    assert all(e["attendu"] and e["reference"].startswith("https://") for e in b["entites"])


def test_cellules_moteur_par_requete(reglages, b):
    e = next(x for x in b["entites"] if x["id"] == "nutella")
    ids = [c["id"] for c in banc.cellules(reglages, b, e)]
    assert "generale:brave" in ids and "simplifiee:duckduckgo" in ids
    assert len(ids) == len(set(ids))
    assert all("Nutella" in c["texte"] for c in banc.cellules(reglages, b, e))


def test_site_de():
    assert banc.site_de("https://www.lesechos.fr/industrie/x") == "lesechos.fr"
    assert banc.site_de("Les Échos (lesechos.fr)") == "lesechos.fr"
    assert banc.site_de("  Fr.Wikipedia.org ") == "fr.wikipedia.org"


def test_noter_et_effacer():
    doc = banc.noter({}, "nutella", "generale:brave", "oui", "https://www.ferrero.fr/a")
    assert doc["cellules"]["generale:brave"]["site"] == "ferrero.fr"
    doc = banc.noter({"nutella": doc}, "nutella", "generale:brave", None)
    assert doc["cellules"] == {}
    with pytest.raises(ValueError):
        banc.noter({}, "nutella", "generale:brave", "peut-être")


def test_synthese_et_recommandation(reglages, b):
    b = {**b, "releves": {}}
    reponses = {}
    for i, e in enumerate(b["entites"]):
        doc = banc.noter({}, e["id"], "generale:brave", "oui" if i % 2 else "non", "lesechos.fr")
        reponses[e["id"]] = banc.noter({e["id"]: doc}, e["id"], "generale:qwant", "oui", "wikipedia.org")
    s = banc.synthese(reglages, b, reponses)
    col = {k["id"]: k for k in s["colonnes"]}
    assert col["generale:brave"]["taux"] == 0.5 and col["generale:qwant"]["taux"] == 1.0
    assert s["recommande"]["id"] == "generale:qwant"
    assert s["sites"][0] == ("wikipedia.org", 20)
    texte = banc.rapport(s, b)
    assert "Qwant" in texte and "wikipedia.org : 20" in texte


def test_pas_de_recommandation_trop_tot(reglages, b):
    b = {**b, "releves": {}}
    e = b["entites"][0]
    s = banc.synthese(reglages, b, {e["id"]: banc.noter({}, e["id"], "generale:brave", "oui")})
    assert s["recommande"] is None and s["cases"] == 1


def test_releves_dictes_comptes_et_remplacables(reglages, b):
    s = banc.synthese(reglages, b, {})
    col = {k["id"]: k for k in s["colonnes"]}
    assert col["sources_choisies:brave"]["oui"] >= 2
    assert dict(s["sites"])["lemonde.fr"] >= 2
    # une note faite sur la page l'emporte sur le relevé
    page = {"bfm-tv": banc.noter({}, "bfm-tv", "generale:brave", "non")}
    g = banc.grille(reglages, b, page)
    bfm = next(e for e in g["entites"] if e["id"] == "bfm-tv")
    assert next(c for c in bfm["cellules"] if c["id"] == "generale:brave")["reponse"]["reponse"] == "non"
