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


def test_consommation_par_groupes_naf(tmp_path):
    """Groupes de la NAF : « 47.7 » couvre « 47.71Z », « 14 » couvre « 14.13Z » ;
    vente à distance (47.9) gardée seulement avec des salariés."""
    import csv
    entete = (Path(__file__).parent / "fixtures" / "sirene.csv").read_text("utf-8").splitlines()[0].split(",")

    def ligne(siren, nom, code, tranche=""):
        l = dict.fromkeys(entete, "")
        l.update(siren=siren, statutDiffusionUniteLegale="O", etatAdministratifUniteLegale="A",
                 denominationUniteLegale=nom, categorieJuridiqueUniteLegale="5710",
                 activitePrincipaleUniteLegale=code, nomenclatureActivitePrincipaleUniteLegale="NAFRev2",
                 trancheEffectifsUniteLegale=tranche)
        return l

    chemin = tmp_path / "sirene.csv"
    with chemin.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, entete)
        w.writeheader()
        w.writerows([ligne("100000001", "ENSEIGNE BIO", "47.29Z", "12"),
                     ligne("100000002", "SLIP TEST", "14.13Z"),
                     ligne("100000003", "BOUTIQUE EN LIGNE", "47.91B", "00"),
                     ligne("100000004", "VPC AVEC SALARIES", "47.91B", "11"),
                     ligne("100000005", "RESTAURANT", "56.10A", "11"),
                     ligne("100000006", "EDITEUR", "58.11Z", "11"),
                     ligne("100000007", "PAS UN COMMERCE", "47.30Z", "11"),
                     {**ligne("100000008", "GRAND GROUPE", "68.20B", "52"), "categorieEntreprise": "GE"},
                     {**ligne("100000009", "SCI", "68.20B", "00"), "categorieEntreprise": "PME"}])
    config = {**CONFIG, "consommation": {"47.2": "Commerce de détail alimentaire", "14": "Habillement",
                                         "47.9": "Hors magasin"},
              "consommation_avec_salaries": ["47.9"], "toutes_activites_categories": ["GE"]}
    r = sirene.normaliser_source(chemin, config, "2026-12-23T00:00:00+00:00")
    retenues = {e.identifiants["siren"]: e.attributs["sirene"]["activite_libelle"] for e in r["entites"]}
    assert retenues == {"100000001": "Commerce de détail alimentaire", "100000002": "Habillement",
                        "100000004": "Hors magasin", "100000006": "Édition de livres",
                        "100000008": "68.20B"}  # grande entreprise : code exact, faute de libellé


def test_etablissements_enseignes_et_secteur(tmp_path):
    """Cas Aroma-Zone : société en 46.75Z dont les établissements sont en
    20.42Z (cosmétiques) sous l'enseigne « AROMA ZONE »."""
    import csv
    entete = (Path(__file__).parent / "fixtures" / "sirene.csv").read_text("utf-8").splitlines()[0].split(",")

    def unite(siren, nom, code, tranche="", usuel=""):
        l = dict.fromkeys(entete, "")
        l.update(siren=siren, statutDiffusionUniteLegale="O", etatAdministratifUniteLegale="A",
                 denominationUniteLegale=nom, categorieJuridiqueUniteLegale="5599",
                 activitePrincipaleUniteLegale=code, nomenclatureActivitePrincipaleUniteLegale="NAFRev2",
                 trancheEffectifsUniteLegale=tranche, denominationUsuelle1UniteLegale=usuel)
        return l

    unites = tmp_path / "unites.csv"
    with unites.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, entete)
        w.writeheader()
        w.writerows([unite("200000001", "HYTECK", "46.75Z", "32"),
                     unite("200000002", "CHIMIE SANS SALARIE", "46.75Z", "00"),
                     unite("200000003", "EDITIONS TEST", "58.11Z", "11", usuel="ED TEST"),
                     unite("200000004", "CHIMIE INDUSTRIELLE", "46.75Z", "32")])
    colonnes = ["siren", "statutDiffusionEtablissement", "etatAdministratifEtablissement",
                "activitePrincipaleEtablissement", *sirene.ENSEIGNES]

    def etab(siren, code, e1="", etat="A"):
        return dict(zip(colonnes, [siren, "O", etat, code, e1, "", "", ""]))

    etabs = tmp_path / "etabs.csv"
    with etabs.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, colonnes)
        w.writeheader()
        w.writerows([etab("200000001", "20.42Z", "AROMA ZONE"), etab("200000001", "20.42Z", "AROMA-ZONE"),
                     etab("200000001", "52.29B", "AROMA ZONE"), etab("200000001", "20.42Z", "VIEILLE", etat="F"),
                     etab("200000002", "20.42Z", "SANS SALARIE"), etab("200000001", "20.42Z", "[ND]"),
                     etab("200000003", "58.11Z", "EDITIONS TEST"), etab("200000003", "58.11Z", "LIBRAIRIE TEST"),
                     etab("200000004", "46.75Z", "CHIMIE PRO")])
    config = {**CONFIG, "consommation": {"20.4": "Savons, parfums"}, "etablissements": {"alias_max": 8}}
    r = sirene.normaliser_source(unites, config, "2026-12-23T00:00:00+00:00", etablissements=etabs)
    par = {e.identifiants["siren"]: e for e in r["entites"]}
    # retenue par ses établissements en 20.42Z ; « AROMA-ZONE » doublon de « AROMA ZONE »
    assert par["200000001"].alias == ["AROMA ZONE"] and r["par_etablissement"] == 1
    assert "200000002" not in par and "200000004" not in par  # sans salarié ; aucun établissement suivi
    # enseigne identique au nom écartée, enseigne nouvelle ajoutée après le nom d'usage
    assert par["200000003"].alias == ["ED TEST", "LIBRAIRIE TEST"]


def test_recherche_par_nom_pour_open_food_facts():
    # « sci-eyrolles » cherché dans l'immobilier (68) : trouvé hors secteurs
    # importés ; « editions-fermees » : cessée ; « editions-protegees » : non
    # diffusible ; rien hors des activités demandées
    r = sirene.normaliser_source(
        Path(__file__).parent / "fixtures" / "sirene.csv", CONFIG, "2026-12-18T00:00:00+00:00",
        noms={"sci-eyrolles", "eyrolles", "editions-fermees", "editions-protegees", "radio-asso"},
        activites_noms=("68", "58"))
    assert {k: [e.identifiants["siren"] for e in v] for k, v in r["par_nom"].items()} == {
        "sci-eyrolles": ["111111111"]}
    assert [e.identifiants["siren"] for e in r["entites"]] == ["775662604", "555555555"]


def test_sans_noms_rien_n_est_cherche():
    assert importer()["par_nom"] == {}
