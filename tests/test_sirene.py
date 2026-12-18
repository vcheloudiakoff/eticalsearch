"""Import Sirene par secteurs."""

from datetime import date
from pathlib import Path

from eticalsearch import fiche
from eticalsearch.graphe import Graphe
from eticalsearch.imports import sirene

CONFIG = {
    "nom": "Sirene test", "producteur": "Insee", "url": "u", "licence": "Licence-Ouverte-2.0",
    "licence_url": "l", "attribution": "a", "url_telechargement": "u", "sha256": "abc",
    "date_donnees": "2026-12-01",
    "secteurs": {"58.11Z": "Édition de livres", "60.10Z": "Édition et diffusion de programmes radio"},
    "etat": "A", "exclure_categories_juridiques": ["1000"],
}


def importer():
    return sirene.normaliser_source(Path(__file__).parent / "fixtures" / "sirene.csv", CONFIG,
                                    "2026-12-18T00:00:00+00:00")


def test_filtres():
    r = importer()
    # retenues : Eyrolles (58.11Z) et l'association de radio (60.10Z)
    # écartées : SCI (hors secteur), entrepreneur individuel, cessée, non diffusible, sans nom
    assert [e.identifiants["siren"] for e in r["entites"]] == ["775662604", "555555555"]
    assert r["lues"] == 7
    assert any("666666666" in a for a in r["avertissements"])


def test_entite_eyrolles():
    e = importer()["entites"][0]
    assert e.id == "organisation:siren-775662604"
    assert e.nom == "GROUPE EYROLLES SA" and e.genre == "organisation"
    assert e.alias == ["EDITIONS EYROLLES"]
    a = e.attributs["sirene"]
    assert a["activite_libelle"] == "Édition de livres"
    assert a["categorie_juridique_libelle"] == "SA à conseil d'administration"
    assert a["effectif"] == "50 à 99 salariés"       # code 21, pas « 21 salariés »
    assert a["categorie_entreprise"] == "ETI"
    assert a["ess"] is False


def test_sigle_et_ess():
    e = importer()["entites"][1]
    assert e.alias == ["RA"] and e.attributs["sirene"]["ess"] is True


def test_aucune_personne_physique():
    r = importer()
    assert all(e.genre == "organisation" for e in r["entites"])
    assert not any("DUPONT" in e.nom for e in r["entites"])


def test_fiche_dit_que_sirene_ne_connait_pas_les_actionnaires():
    e = importer()["entites"][0].vers_dict()
    ctx = fiche.Contexte(Graphe([]), {e["id"]: e}, {}, date(2026, 12, 18), {})
    f = fiche.construire(e["id"], ctx, {})
    assert f["detention"]["message"] == fiche.AUCUN_DETENTEUR
    assert "actionnaires" in f["detention"]["precision"]
