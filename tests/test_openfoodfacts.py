"""Import Open Food Facts : marques, sociétés citées, produits (données fabriquées)."""

from pathlib import Path

import pytest

from eticalsearch.graphe import Graphe
from eticalsearch.imports import fusion, openfoodfacts as off
from eticalsearch.modele import Entite
from eticalsearch.normalisation import cle_societe

FIX = Path(__file__).parent / "fixtures"
CONFIG = {
    "nom": "Open Food Facts test", "producteur": "test", "url": "u", "licence": "ODbL-1.0",
    "licence_url": "l", "attribution": "a", "url_telechargement": "u", "sha256": "abc",
    "date_donnees": "2026-12-23", "pays": "en:france",
    "produits_min_par_marque": 2, "produits_par_marque": 10, "produits_max": 100,
}


def societe(siren, nom):
    return Entite(id=f"organisation:siren-{siren}", nom=nom, genre="organisation",
                  identifiants={"siren": siren}, sources=["sirene"])


LAITA = societe("111111111", "LAITA")
PAR_NOM = {
    "laita": [LAITA],
    "biscuiterie-a": [societe("222222222", "BISCUITERIE A")],
    "dupont": [societe("333333333", "DUPONT"), societe("444444444", "DUPONT SAS")],
}


@pytest.fixture
def lu():
    return off.normaliser_source(FIX / "openfoodfacts.csv", CONFIG, "2026-12-23T00:00:00+00:00")


@pytest.fixture
def relie(lu):
    return off.relier(lu, PAR_NOM, CONFIG)


def par_id(r):
    return {e.id: e for e in r["entites"]}


# --- règles de comparaison -----------------------------------------------------

@pytest.mark.parametrize("nom, cle", [
    ("Laïta SAS", "laita"), ("laita-s-a-s", "laita"), ("LAITA", "laita"),
    ("S.A. Fromageries Bel", "fromageries-bel"), ("Barilla France SA", "barilla-france"),
    ("Ferrero France Commerciale", "ferrero-france-commerciale"),
    ("Groupe Lactalis", "groupe-lactalis"),   # « groupe » n'est pas retiré
])
def test_cle_societe(nom, cle):
    assert cle_societe(nom) == cle


@pytest.mark.parametrize("code, valide", [
    ("3017620422003", True), ("3017620422004", False), ("96385074", True),
    ("123", False), ("abc4567890123", False),
])
def test_ean_valide(code, valide):
    assert off.ean_valide(code) is valide


def test_marques_sans_doublon_ni_prefixe_xx():
    assert off.marques("Ferrero, Nutella, nutella, xx:Kinder") == [
        ("ferrero", "Ferrero"), ("nutella", "Nutella"), ("kinder", "Kinder")]


def test_compte_personnel_ignore():
    assert off.societes({"owner": "user-12", "brand_owner": ""}) == {}


# --- lecture -------------------------------------------------------------------------

def test_lecture_france_seulement(lu):
    assert lu["lues"] == 12 and lu["retenues"] == 10     # 1 hors France, 1 ligne mal formée
    assert any("mal formées" in a for a in lu["avertissements"])
    assert lu["marques"]["paysan-breton"]["produits"] == 4  # Lait (Allemagne) exclu
    assert set(lu["marques"]["paysan-breton"]["societes"]) == {"laita"}
    assert off.cles_societes(lu) == {"laita", "biscuiterie-a", "biscuiterie-b", "dupont", "societe-absente"}


# --- liens -------------------------------------------------------------------------

def test_lien_marque_si_une_seule_societe_et_un_seul_siren(relie):
    liens = [l for l in relie["liens"] if l.vers == "marque:paysan-breton"]
    assert len(liens) == 1
    l = liens[0]
    assert l.de == LAITA.id and l.nature == "marque" and l.source == "openfoodfacts"
    assert (l.part_min, l.part_max) == (None, None)   # part jamais inventée
    assert "Laïta" in l.valeur_brute and "org-laita-s-a-s" in l.valeur_brute
    assert "distributeur" in l.remarque
    assert LAITA.id in {s.id for s in relie["societes"]}


def test_desaccord_donne_en_fait(relie):
    assert not [l for l in relie["liens"] if l.vers == "marque:duo"]
    (f,) = [x for x in relie["faits"] if x.entite == "marque:duo"]
    assert f.nature == "societes_open_food_facts" and f.theme == "capital"
    assert "Biscuiterie A" in f.texte and "org-biscuiterie-b" in f.texte
    # société au nom unique : désignée, mais sans lien de détention
    assert {"libelle": "Biscuiterie A", "entites": ["organisation:siren-222222222"]} in f.references
    assert "organisation:siren-222222222" in {s.id for s in relie["societes"]}


def test_homonymes_jamais_rattaches(relie):
    assert not [l for l in relie["liens"] if l.vers == "marque:homonyme"]
    assert relie["compte"]["societe_homonymes"] == 1
    (f,) = [x for x in relie["faits"] if x.entite == "marque:homonyme"]
    assert "2 sociétés actives de ce nom" in f.texte and f.references[0]["entites"] == []


def test_sans_sirene_aucun_lien(lu):
    r = off.relier(lu, None, CONFIG)
    assert not [l for l in r["liens"] if l.de.startswith("organisation:")]
    assert r["societes"] == [] and r["compte"]["produits"] == 0
    assert any("Sirene non lu" in f.texte for f in r["faits"])


def test_seuil_de_produits(relie):
    ids = par_id(relie)
    assert "marque:petite-marque" not in ids          # 1 produit, aucune société
    assert "marque:marque-absente" not in ids         # 1 produit, société absente de Sirene
    assert ids["marque:paysan-breton"].nom == "Paysan Breton"
    assert ids["marque:paysan-breton"].alias == ["paysan breton"]


# --- produits ------------------------------------------------------------------------

def test_produits_de_la_marque_reliee(relie):
    produits = {e.identifiants["ean"]: e for e in relie["entites"] if e.genre == "produit"}
    # citent Laïta eux-mêmes, code valide, vendus en France ; pas la crème
    # (aucune société citée), ni le lait (Allemagne), ni le code faux
    assert set(produits) == {"3412290070101", "3412290070200"}
    p = produits["3412290070101"]
    assert p.id == "produit:ean-3412290070101" and p.nom == "Beurre doux"
    assert p.attributs["openfoodfacts"]["url"] == "https://world.openfoodfacts.org/product/3412290070101"
    (f,) = [x for x in relie["faits"] if x.entite == p.id]
    assert f.theme == "origine" and "Créhen, France" in f.texte and "FR 22.049.001 CE" in f.texte
    assert f.url == "https://world.openfoodfacts.org/product/3412290070101"


def test_plafond_de_produits(lu):
    r = off.relier(lu, PAR_NOM, {**CONFIG, "produits_max": 1})
    produits = [e for e in r["entites"] if e.genre == "produit"]
    assert [e.identifiants["ean"] for e in produits] == ["3412290070200"]  # le plus scanné
    assert r["compte"]["produits_au_dela_du_plafond"] == 1


# --- fusion et chaîne ------------------------------------------------------------------

def test_fusion_et_chaine_produit_marque_societe(relie):
    entites, liens, faits = {}, [], []
    journal = fusion.ajouter_openfoodfacts(entites, liens, faits, relie)
    assert LAITA.id in entites and journal[0].startswith("Open Food Facts : 2 sociétés")
    d = Graphe(liens).detention("produit:ean-3412290070101")
    assert {t.entite for t in d.tetes} == {LAITA.id}
    (chemin,) = d.tetes[0].chemins
    assert not chemin.part.chiffree                   # « part non chiffrée »


def test_fusion_ne_double_pas_une_societe_deja_connue(relie):
    connue = societe("111111111", "LAITA (fiche Sirene du secteur)")
    entites = {connue.id: connue}
    fusion.ajouter_openfoodfacts(entites, [], [], relie)
    assert entites[LAITA.id] is connue


def test_societe_ecrite_dans_le_champ_des_marques_n_est_pas_une_marque(relie):
    # « Paysan Breton, Laïta SAS » : Laïta est la société citée, pas une marque
    assert "marque:laita-sas" not in par_id(relie)
    assert relie["compte"]["marque_nom_de_societe"] == 1


def test_export_recent_reutilise_puis_retelecharge(tmp_path, monkeypatch):
    from datetime import date
    config = {"url_telechargement": "https://exemple.invalid/off.csv.gz", "date_donnees": None,
              "sha256": None, "reutiliser_jours": 7}
    deja = off.destination(config, tmp_path, "2026-12-20")
    deja.parent.mkdir(parents=True)
    deja.write_bytes(b"export")
    chemin, c = off.export_recent(config, tmp_path, date(2026, 12, 23))
    assert chemin == deja and c["date_donnees"] == "2026-12-20" and len(c["sha256"]) == 64
    appels = []
    monkeypatch.setattr(off, "telecharger", lambda url, dest, *a: (
        appels.append(dest), dest.parent.mkdir(parents=True, exist_ok=True), dest.write_bytes(b"neuf"))[0] or dest)
    chemin, c = off.export_recent(config, tmp_path, date(2026, 12, 28))  # 8 jours : trop vieux
    assert appels and c["date_donnees"] == "2026-12-28" and chemin.read_bytes() == b"neuf"
