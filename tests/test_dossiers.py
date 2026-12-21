"""Dossiers : règles de publication, recherche, héritage (sans Elasticsearch)."""

import copy
from pathlib import Path

import pytest
import yaml

from eticalsearch.dossiers import DossierInvalide, Dossiers, verifier

CONFIG = Path(__file__).resolve().parents[1] / "config"
CRITERES = yaml.safe_load((CONFIG / "criteres.yaml").read_text("utf-8"))
CARREFOUR = "organisation:siren-652014051"


@pytest.fixture
def brut():
    return copy.deepcopy(yaml.safe_load((CONFIG / "dossiers/carrefour-israel.yaml").read_text("utf-8")))


def test_dossiers_publies_valides():
    assert CARREFOUR in Dossiers.charger(CONFIG).par_sujet


def test_toutes_les_sources_sont_citees():
    for p in (CONFIG / "dossiers").glob("*.yaml"):
        d = yaml.safe_load(p.read_text("utf-8"))
        cites = {i for x in d["points"] + (d.get("appels") or []) for i in x["sources"]}
        cites |= {r["source"] for x in d["points"] for r in x.get("reponses") or []}
        cites |= {m["source"] for m in d.get("chaine") or []}
        assert cites == set(d["sources"]), p.name


@pytest.mark.parametrize("casser, message", [
    (lambda d: d["points"][1].update(preuve="officiel"), "sans source de type"),
    (lambda d: d["points"][0].update(sources=[]), "aucune source"),
    (lambda d: d["points"][0].update(sources=["rien"]), "source inconnue"),
    (lambda d: d["points"][0].update(vise="tous"), "vise inconnu"),
    (lambda d: d["points"][0].update(date="hier"), "date invalide"),
    (lambda d: d["points"][1]["reponses"][0].pop("source"), "aucune source"),
    (lambda d: d["sources"]["onu-2026"].update(url="javascript:alert(1)"), "https"),
    (lambda d: d.update(criteres=["autre"]), "critère inconnu"),
    (lambda d: d.pop("relu_le"), "champ manquant"),
])
def test_dossier_refuse(brut, casser, message):
    casser(brut)
    assert any(message in e for e in verifier(brut, CRITERES))
    with pytest.raises(DossierInvalide):
        Dossiers([brut], CRITERES)


def test_conteste_vient_des_reponses(brut):
    points = {p["id"]: p for p in Dossiers([brut], CRITERES).pour(CARREFOUR)[0]["points"]}
    assert points["magasins-enseigne"]["conteste"] is True
    assert points["marche-armee"]["conteste"] is False  # « ignorait » n'est pas contester


@pytest.mark.parametrize("q, trouve", [
    ("carrefour", True), ("CARREFOUR", True), ("Carrefour Market", True), ("carref", True),
    ("car", False), ("four", False), ("", False),
])
def test_trouver(brut, q, trouve):
    assert bool(Dossiers([brut], CRITERES).trouver(q)) is trouve


def test_dossier_herite_du_detenteur(brut):
    d = Dossiers([brut], CRITERES)
    (x,) = d.pour("marque:exemple", ["marque:exemple", CARREFOUR])
    assert x["via"]["nom"] == "Carrefour"
    assert d.pour(CARREFOUR, [CARREFOUR])[0]["via"] is None
    assert d.pour("marque:exemple") == []


def test_criteres(brut):
    c = {x["id"]: x["entites"] for x in Dossiers([brut], CRITERES).liste_criteres()}
    assert c["colonies"] == 1 and c["travail"] == 0
