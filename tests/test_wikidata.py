"""Import Wikidata : modèle et règles de fusion (données synthétiques, sans réseau)."""

import json

import pytest

from eticalsearch.imports import fusion, wikidata
from eticalsearch.modele import Entite, Lien, Source

CONFIG = {"nom": "Wikidata", "producteur": "p", "url": "u", "licence": "CC0-1.0",
          "licence_url": "l", "attribution": "a"}

EXTRACTION = {
    "extrait_le": "2026-12-18T10:00:00+00:00",
    "graines": ["Q1"],
    "declarations": [
        # Q1 (éditeur, sans SIREN) a pour mère Q2 (SIREN) depuis 1954
        {"e": "Q1", "prop": "P749", "cible": "Q2", "debut": "1954-01-01T00:00:00Z"},
        # Q2 détenue à 66,53 % par Q3
        {"e": "Q2", "prop": "P127", "cible": "Q3", "part": "0.6653", "date": "2024-12-18T00:00:00Z",
         "ref": "https://exemple.org/source"},
        # déclaration close : ignorée
        {"e": "Q2", "prop": "P127", "cible": "Q4", "part": "0.2", "fin": "2021-01-01T00:00:00Z"},
        # Q3 détenue par une personne, part non chiffrée
        {"e": "Q3", "prop": "P127", "cible": "Q5"},
    ],
    "infos": {
        "Q1": {"nomfr": "Éditions Exemple", "description": "maison d'édition française"},
        "Q2": {"nomfr": "Groupe Mère", "siren": "602060147", "pays": "France"},
        "Q3": {"nomfr": "Tête SA", "pays": "Luxembourg"},
        "Q4": {"nomfr": "Ancien Actionnaire"},
        "Q5": {"nomfr": "Jeanne Exemple", "humain": "oui"},
    },
    "sirens": {"349163162": [{"qid": "Q9", "nom": "Groupe Le Monde"}]},
}


@pytest.fixture
def w(tmp_path):
    chemin = tmp_path / "extraction.json"
    chemin.write_text(json.dumps(EXTRACTION), encoding="utf-8")
    return wikidata.normaliser_source(chemin, CONFIG)


def test_identifiants_et_liens(w):
    ids = {e.identifiants["qid"]: e.id for e in w["entites"]}
    assert ids["Q1"] == "organisation:wikidata-Q1"
    assert ids["Q2"] == "organisation:siren-602060147"
    assert ids["Q5"] == "personne:wikidata-Q5"
    liens = {(l.de, l.vers): l for l in w["liens"]}
    assert ("organisation:wikidata-Q4", "organisation:siren-602060147") not in liens  # close
    mere = liens[("organisation:siren-602060147", "organisation:wikidata-Q1")]
    assert mere.nature == "controle" and mere.part_min is None
    assert mere.valeur_brute == "société mère, depuis 1954 (Wikidata)"
    tete = liens[("organisation:wikidata-Q3", "organisation:siren-602060147")]
    assert (tete.part_min, tete.part_max, tete.date) == (66.53, 66.53, "2024-12-18")
    assert "https://exemple.org/source" in tete.ids_source
    assert next(e for e in w["entites"] if e.id == "organisation:wikidata-Q3").attributs["wikidata"]["pays"] == "Luxembourg"


def mdiplo_minimal():
    src = Source("mdiplo", "m", "p", "u", "l", "lu", "a", "2024-12-17", "x", "v", "u")
    return {"source": src, "avertissements": [],
            "entites": [Entite("organisation:groupe-mere", "Groupe Mère", "organisation", sources=["mdiplo"]),
                        Entite("personne:jeanne-exemple", "Jeanne Exemple", "personne", sources=["mdiplo"]),
                        Entite("personne:autre", "Autre", "personne", sources=["mdiplo"]),
                        Entite("organisation:groupe-le-monde", "Groupe Le Monde", "organisation", sources=["mdiplo"])],
            "liens": [Lien("m1", "personne:autre", "organisation:groupe-mere", "capital", 50.0, 50.0,
                           "égal à", "50 %", "2024-12-17", "mdiplo")],
            "faits": []}


def test_fusion_sources_cote_a_cote(w):
    regles = {"mdiplo_sirene": {"surs": {"organisation:groupe-mere": "602060147"},
                                "a_confirmer": {"organisation:groupe-le-monde": "349163162"}},
              "wikidata": {"Q5": "personne:jeanne-exemple"}}
    f = fusion.fusionner(mdiplo_minimal(), None, regles, wikidata=w)
    ids = {e.id: e for e in f["entites"]}
    mere = ids["organisation:siren-602060147"]  # mdiplo et Wikidata : une seule fiche
    assert mere.nom == "Groupe Mère" and set(mere.sources) == {"mdiplo", "wikidata"}
    assert mere.identifiants["qid"] == "Q2"
    assert "personne:wikidata-Q5" not in ids  # rapprochée de la personne de mdiplo
    paires = {(l.de, l.vers): l.source for l in f["liens"]}
    # la mère a déjà des détenteurs (mdiplo) : Tête SA donnée à côté, pas dans la chaîne
    assert ("organisation:wikidata-Q3", "organisation:siren-602060147") not in paires
    (cote,) = [x for x in f["faits"] if x.nature == "detenteurs_wikidata"]
    assert cote.entite == "organisation:siren-602060147"
    assert cote.texte == "Détenteurs selon Wikidata : Tête SA (66,53 %, au 18/12/2024)."
    # ailleurs, les liens de Wikidata entrent dans la chaîne
    assert paires[("organisation:siren-602060147", "organisation:wikidata-Q1")] == "wikidata"
    assert paires[("personne:jeanne-exemple", "organisation:wikidata-Q3")] == "wikidata"
    # SIREN douteux confirmé par Wikidata (même SIREN, nom concordant)
    assert "organisation:siren-349163162" in ids
    assert any("confirmé par Wikidata" in j for j in f["journal"])


def test_rapprochement_wikidata_vers_entite_inconnue(w):
    with pytest.raises(fusion.RapprochementManquant, match="entité inconnue"):
        fusion.fusionner(mdiplo_minimal(), None, {"wikidata": {"Q5": "personne:inconnue"}}, wikidata=w)


def test_proposer_noms_identiques(w):
    texte = fusion.proposer_wikidata(mdiplo_minimal(), w, {})
    assert "Q5: personne:jeanne-exemple  # nom identique" in texte
