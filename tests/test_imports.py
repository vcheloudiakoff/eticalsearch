"""Tests des imports mdiplo et carte 2025, et de la fusion (étape 1, point 1)."""

from pathlib import Path

import pytest

from eticalsearch.imports import carte2025, fusion, mdiplo
from eticalsearch.modele import Lien
from eticalsearch.normalisation import decouper_hors_parentheses, identifiant, normaliser

FIX = Path(__file__).parent / "fixtures"
CONFIG_M = {
    "nom": "mdiplo test", "producteur": "test", "url": "u", "licence": "ODC-By-1.0",
    "licence_url": "l", "attribution": "a", "date_donnees": "2024-12-17",
    "commit": "abc", "depot": "x/y",
}
CONFIG_C = {**CONFIG_M, "nom": "carte test", "date_donnees": "2026-02-24",
            "url_telechargement": "u", "sha256": None}


@pytest.fixture
def m():
    return mdiplo.normaliser_source(FIX / "mdiplo", CONFIG_M, "2026-12-18T00:00:00+00:00")


@pytest.fixture
def c():
    return carte2025.normaliser_source(FIX / "media-fr.csv", CONFIG_C, "2026-12-18T00:00:00+00:00")


# --- normalisation -----------------------------------------------------------

def test_normaliser_accents_apostrophes_espaces():
    assert normaliser("  L’Équipe   Magazine ") == "l'equipe magazine"
    assert normaliser("Daniel Křetínský") == normaliser("Daniel Kretinsky")


def test_identifiant_stable():
    assert identifiant("media", "L’Union - L’Ardennais") == "media:l-union-l-ardennais"


def test_decouper_respecte_les_parentheses():
    assert decouper_hors_parentheses("A / B (C / D) / E") == ["A", "B (C / D)", "E"]


# --- qualificatifs mdiplo ------------------------------------------------------

@pytest.mark.parametrize("qualif, valeur, attendu", [
    ("égal à", "40.00%", ("capital", 40.0, 40.0)),
    ("égal à", "100.00%", ("capital", 100.0, 100.0)),
    ("supérieur à", "50.00%", ("capital", 50.0, 100.0)),
    ("inférieur à", "10.00%", ("capital", 0.0, 10.0)),
    ("contrôle", "", ("controle", None, None)),
    ("participe", "", ("participation", None, None)),
])
def test_interpreter(qualif, valeur, attendu):
    assert mdiplo.interpreter(qualif, valeur) == attendu


@pytest.mark.parametrize("qualif, valeur", [
    ("environ", "40%"),          # qualificatif inconnu : on s'arrête
    ("égal à", ""),              # pourcentage manquant
    ("égal à", "140.00%"),       # hors bornes
    ("contrôle", "50.00%"),      # valeur inattendue
])
def test_interpreter_refuse(qualif, valeur):
    with pytest.raises(ValueError):
        mdiplo.interpreter(qualif, valeur)


def test_controle_jamais_100_par_defaut(m):
    controle = [l for l in m["liens"] if l.nature == "controle"]
    assert controle and all(l.part_min is None and l.part_max is None for l in controle)


def test_lien_refuse_part_incoherente():
    with pytest.raises(ValueError):
        Lien("x", "a", "b", "capital", 60, 40, "", "", "2024-12-17", "s")
    with pytest.raises(ValueError):
        Lien("x", "a", "b", "capital", 40, None, "", "", "2024-12-17", "s")


# --- import mdiplo -------------------------------------------------------------

def test_mdiplo_entites(m):
    ids = {e.id: e for e in m["entites"]}
    assert ids["media:m-le-magazine-du-monde"].nom == "M le magazine du Monde"
    assert "M  le magazine du Monde" in ids["media:m-le-magazine-du-monde"].alias
    assert ids["media:vieux-titre"].attributs["mdiplo"]["Disparu"] is True
    assert ids["personne:daniel-kretinsky"].nom == "Daniel Křetínský"


def test_mdiplo_cible_absente_creee_et_signalee(m):
    assert any(e.id == "media:titre-fantome" for e in m["entites"])
    assert any("Titre Fantôme" in a for a in m["avertissements"])


def test_mdiplo_doublon_exact_fusionne(m):
    niel = [l for l in m["liens"] if l.de == "personne:xavier-niel"]
    assert len(niel) == 1 and niel[0].ids_source == ["5", "6"]


def test_mdiplo_liens_dates_et_sources(m):
    assert len(m["liens"]) == 7
    assert all(l.date == "2024-12-17" and l.source == "mdiplo" for l in m["liens"])
    interv = {l.id: (l.part_min, l.part_max) for l in m["liens"]}
    assert interv["mdiplo:organisation-media:2"] == (50.0, 100.0)
    assert interv["mdiplo:personne-organisation:8"] == (0.0, 50.0)


# --- import carte 2025 et fusion ---------------------------------------------

def test_carte_lecture(c):
    assert [l["media"] for l in c["lignes"]] == ["Le Monde", "LE MONDE", "Nouveau Titre"]
    assert c["lignes"][2]["segments"] == ["Groupe Centre (A / B)"]


REGLES = {"carte2025": {
    "medias": {"Le Monde": "media:le-monde", "LE MONDE": "media:le-monde",
               "Nouveau Titre": "nouveau"},
    "proprietaires": {
        "Xavier Niel": ["personne:xavier-niel"],
        "Daniel Kretinsky (via Le Monde SA)": ["personne:daniel-kretinsky"],
        "Doublon": [],
        "Groupe Centre (A / B)": [],
    },
}}


def test_fusion_ne_devine_rien(m, c):
    regles = {"carte2025": {"medias": {}, "proprietaires": {}}}
    with pytest.raises(fusion.RapprochementManquant) as e:
        fusion.fusionner(m, c, regles)
    assert "'Le Monde'" in str(e.value) and "'Xavier Niel'" in str(e.value)


def test_fusion_n_ecrase_rien(m, c):
    f = fusion.fusionner(m, c, REGLES)
    assert len(f["liens"]) == len(m["liens"])          # liens mdiplo intacts
    le_monde = next(e for e in f["entites"] if e.id == "media:le-monde")
    assert le_monde.sources == ["mdiplo", "carte2025"]
    assert "LE MONDE" in le_monde.alias
    faits = [x for x in f["faits"] if x.entite == "media:le-monde"]
    assert faits[0].texte == "Xavier Niel / Daniel Kretinsky (via Le Monde SA)"
    assert faits[0].date == "2026-02-24" and faits[0].source == "carte2025"
    assert faits[0].references[1] == {"libelle": "Daniel Kretinsky (via Le Monde SA)",
                                      "entites": ["personne:daniel-kretinsky"]}
    nouveau = next(e for e in f["entites"] if e.id == "media:nouveau-titre")
    assert nouveau.sources == ["carte2025"]


def test_fusion_refuse_nouveau_en_collision(m, c):
    regles = {"carte2025": {**REGLES["carte2025"],
                            "medias": {**REGLES["carte2025"]["medias"], "Le Monde": "nouveau"}}}
    with pytest.raises(fusion.RapprochementManquant, match="existe déjà"):
        fusion.fusionner(m, c, regles)


def test_fusion_refuse_entite_inconnue(m, c):
    regles = {"carte2025": {**REGLES["carte2025"],
                            "proprietaires": {**REGLES["carte2025"]["proprietaires"],
                                              "Xavier Niel": ["personne:inconnu"]}}}
    with pytest.raises(fusion.RapprochementManquant, match="entité inconnue"):
        fusion.fusionner(m, c, regles)
