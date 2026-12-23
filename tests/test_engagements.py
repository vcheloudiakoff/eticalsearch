"""Engagements et reconnaissances : Sirene (société à mission, ESS), Agence
Bio, entreprises du patrimoine vivant, Écolabel européen. Petites données
fabriquées ; mêmes colonnes que les fichiers publiés le 23/12/2026."""

import csv
from datetime import date
from pathlib import Path

from eticalsearch.imports import engagements, fusion, sirene
from eticalsearch.modele import Entite, Source

FIX = Path(__file__).parent / "fixtures"
CONFIG = {"nom": "n", "producteur": "p", "url": "https://exemple.org/jeu", "licence": "Licence-Ouverte-2.0",
          "licence_url": "l", "attribution": "a", "fichiers": {"f.csv": "https://exemple.org/f.csv"}}


def ecrire(chemin: Path, colonnes: list[str], lignes: list[list[str]], sep: str) -> Path:
    with chemin.open("w", encoding="utf-8", newline="") as f:
        w = csv.writer(f, delimiter=sep)
        w.writerow(colonnes)
        w.writerows(lignes)
    return chemin


# --- Agence Bio -------------------------------------------------------------------

BIO = ["SIRET", "NUMERO BIO", "DENOMINATION", "CODE POSTAL SIEGE SOCIAL", "DATEENGAGEMENT",
       "ACTIVITES", "ORGANISME CERTIFICATEUR"]


def test_agencebio_regroupe_par_siren(tmp_path):
    chemin = ecrire(tmp_path / "bio.csv", BIO, [
        ["10000000100011", "1", "COOP A", "35000", "2019-07-15", "Production,Préparation", "Ecocert France"],
        ["10000000100029", "2", "COOP A", "35000", "2010-03-01", "Distribution", "Certipaq Bio"],
        ["10000000100037", "3", "COOP A", "35000", "None", "Distribution", "Dispense de certification"],
        ["20000000200012", "4", "EARL B", "32300", "2024-01-31", "Production", "Ecocert France"],
        ["", "5", "SANS SIRET", "75000", "2020-01-01", "Production", "Ecocert France"],
    ], ";")
    r = engagements.normaliser_agencebio({"bio.csv": chemin}, CONFIG, "2026-12-22", "v")
    assert r["lues"] == 5 and r["sans_siret"] == 1 and set(r["par_siren"]) == {"100000001", "200000002"}
    (a,) = r["par_siren"]["100000001"]
    assert a.entite == "organisation:siren-100000001" and a.nature == "certification_bio"
    assert a.date == "2026-12-22" and a.theme == "environnement" and a.url == CONFIG["url"]
    assert a.texte.startswith("3 établissements notifiés auprès de l'Agence Bio")
    assert "le premier depuis le 1er mars 2010" in a.texte
    assert "Activités : distribution, production, préparation." in a.texte
    assert "Organismes certificateurs : Certipaq Bio, Ecocert France." in a.texte
    assert "Dont 1 dispensé de certification" in a.texte
    (b,) = r["par_siren"]["200000002"]
    assert b.texte == ("Un établissement notifié auprès de l'Agence Bio comme engagé en agriculture "
                       "biologique, depuis le 31 janvier 2024. Activités : production. "
                       "Organisme certificateur : Ecocert France.")


# --- EPV ------------------------------------------------------------------------------

EPV = ["Raison sociale", "SIRET", "Code NAF", "Date de labellisation", "Date de fin de labellisation",
       "Univers"]


def test_epv_dates_et_renouvellement(tmp_path):
    chemin = ecrire(tmp_path / "epv.csv", EPV, [
        ["ATELIER A", "30000000300015", "90.03A", "2026-09-15", "2031-09-15", "Mode et beauté"],
        ["ATELIER B", "40000000400016", "23.41Z", "2021-07-06", "2026-07-06", "Arts de la table"],
        ["ATELIER B", "40000000400016", "23.41Z", "2026-09-28", "2031-09-28", "Arts de la table"],
        ["ATELIER C", "50000000500017", "25.71Z", "2021-01-14", "2026-01-14", ""],
    ], ";")
    r = engagements.normaliser_epv({"epv.csv": chemin}, CONFIG, "2026-10-26", "v")
    t = {s: f[0].texte for s, f in r["par_siren"].items()}
    assert t["300000003"] == ("Label de l'État « Entreprise du patrimoine vivant » attribué le "
                              "15 septembre 2026, jusqu'au 15 septembre 2031 ; univers : Mode et beauté.")
    assert t["400000004"].count("Label") == 1 and "28 septembre 2026" in t["400000004"]  # renouvelé
    assert "date dépassée à la mise à jour de la liste, le 26 octobre 2026" in t["500000005"]
    assert r["par_siren"]["300000003"][0].nature == "entreprise_patrimoine_vivant"


# --- Écolabel européen ---------------------------------------------------------------

def test_ecolabel_produits_et_hebergements(tmp_path):
    produits = ecrire(tmp_path / "produits.csv", [
        "groupe_type_produit", "type_produit", "organisme_certificateur", "numero_decision",
        "siret_fabricant", "numero_licence", "reference_produit", "marque_produit"], [
        ["Papier", "Papier graphique", "AFNOR", "(EU) 2019/70", "60000000600018", "FR/011/013", "NORX", "NORX"],
        ["Papier", "Papier graphique", "AFNOR", "(EU) 2019/70", "60000000600018", "FR/011/013", "NORY", "NORX"],
        ["Papier", "Papier tissu", "AFNOR", "(EU) 2019/70", "60000000600018", "FR/011/014", "T", "DOUX"],
        ["Papier", "Papier tissu", "AFNOR", "(EU) 2019/70", "", "FR/011/015", "T", "X"]], ",")
    hebergements = ecrire(tmp_path / "hebergements.csv", [
        "organisme_certificateur", "numero_licence", "siret_etablissement", "raison_sociale_etablissement",
        "type_hebergement"], [
        ["AFNOR", "FR/051/730", "70000000700019", "HOTEL DES PINS", "Hôtel"],
        ["AFNOR", "FR/051/731", "N/A (Suisse)", "HOTEL SUISSE", "Hôtel"]], ",")
    config = {**CONFIG, "pages": {"produits": "https://exemple.org/produits"}}
    r = engagements.normaliser_ecolabel({"produits.csv": produits, "hebergements.csv": hebergements},
                                        config, "2026-12-07", "v")
    assert r["lues"] == 6 and r["sans_siret"] == 2
    (p,) = r["par_siren"]["600000006"]
    assert p.id == "ecolabel:produits:600000006" and p.url == "https://exemple.org/produits"
    assert p.texte == ("Fabricant de 3 produits portant l'Écolabel européen (Papier graphique, "
                       "Papier tissu), marques : NORX, DOUX. Licences : FR/011/013, FR/011/014. "
                       "Certifié par : AFNOR.")
    (h,) = r["par_siren"]["700000007"]
    assert h.texte.startswith("Écolabel européen pour 1 hébergement touristique (Hôtel) : HOTEL DES PINS.")
    assert h.url == CONFIG["url"]  # pas de page propre configurée


# --- Haute Valeur Environnementale -------------------------------------------------------

HVE = ["Nom ou Raison sociale", "Siret", "Cvi", "Adresse", "Code Postal", "Région", "Département",
       "Commune", "Site Internet", "Activité animale", "Activité végétale", "Vente directe",
       "Date début certification"]


def test_hve_regroupe_par_siren_sans_nom_ni_adresse(tmp_path):
    chemin = ecrire(tmp_path / "hve.csv", HVE, [
        ["GAEC DES PRES", "11000000100015", "", "1 RUE A", "38300", "ARA", "Isère", "X", "",
         "Bovins viande", "Grandes cultures", "Non", "13/07/2023"],
        ["GAEC DES PRES", "11000000100023", "", "2 RUE B", "38300", "ARA", "Isère", "X", "",
         "", "Viticulture", "Oui", "01/02/2025"],
        ["SCEA DU VAL", "22000000200016", "8306200031", "3 RUE C", "83130", "PACA", "Var", "Y",
         "https://exemple.org", "", "Viticulture", "Non", "21/08/2024"],
        ["MAL EXPORTE", "7220045400022", "", "", "", "", "", "", "", "", "Fruits", "", "01/01/2024"],
    ], ";")
    r = engagements.normaliser_hve({"hve.csv": chemin}, CONFIG, "2026-07-01", "v")
    assert r["lues"] == 4 and r["sans_siret"] == 1 and set(r["par_siren"]) == {"110000001", "220000002"}
    (a,) = r["par_siren"]["110000001"]
    assert a.nature == "certification_hve" and a.theme == "environnement" and a.url == CONFIG["url"]
    assert a.texte.startswith("2 exploitations agricoles certifiées « Haute Valeur Environnementale »")
    assert "la première depuis le 13 juillet 2023" in a.texte
    assert "Activités principales : bovins viande, grandes cultures, viticulture. Vente directe." in a.texte
    (b,) = r["par_siren"]["220000002"]
    assert "depuis le 21 août 2024. Activité principale : viticulture. Annuaire au 1er juillet 2026" in b.texte
    for x in r["faits"]:  # ni nom, ni adresse, ni site de l'exploitation
        assert not any(m in x.texte for m in ("GAEC", "SCEA", "RUE", "exemple.org"))


def test_date_lue_dans_le_titre_de_la_ressource():
    assert engagements._date_iso("Annuaire des exploitations agricoles HVE au 01/07/2026 (format .csv)") \
        == "2026-07-01"
    assert engagements._date_iso("2026-12-21T13:09:50+00:00") == "2026-12-21"
    assert engagements._date_iso("None") is None and engagements._date_iso("au 31/02/2026") is None


# --- Relations fournisseurs et achats responsables ----------------------------------------

def test_siren_valide():
    assert engagements.siren_valide("431?476?001") == "431476001"
    assert engagements.siren_valide("55?800?296") == "055800296"   # zéro perdu, clé juste
    assert engagements.siren_valide("55?800?297") is None           # clé fausse : pas deviné
    assert engagements.siren_valide("8?234?461?611") is None and engagements.siren_valide("NA") is None


def test_achats_responsables(tmp_path):
    chemin = ecrire(tmp_path / "rfar.csv", ["ORGANISATION", "CATEGORIE", "PERIMETRE", "ACTIVITE", "SIREN",
                                            "DEPARTEMENT"], [
        ["A2 CONSULTING", "PME", "France – COMPLET", "Conseil", "431?476?001", "75"],
        ["FNAC DARTY", "GE", "Achats indirects", "Distribution", "55?800?296", "94"],
        ["FILIALE ITALIENNE", "GE", "COMPLET", "Banque", "NA", ""],
    ], ";")
    r = engagements.normaliser_achats_responsables({"r.csv": chemin}, CONFIG, "2026-12-02", "v")
    assert r["lues"] == 3 and r["sans_siret"] == 1 and set(r["par_siren"]) == {"431476001", "055800296"}
    (a,) = r["par_siren"]["431476001"]
    assert a.nature == "label_achats_responsables" and a.theme == "social"
    assert a.texte.endswith("Périmètre : France - COMPLET.")
    assert r["par_siren"]["055800296"][0].texte.endswith("Périmètre : Achats indirects.")


# --- Inclusion (data·inclusion) -------------------------------------------------------------

def ecrire_xlsx(chemin: Path, lignes: list[list[str]]) -> Path:
    """Classeur minimal (cellules en texte en ligne), lu par imports/xlsx.py."""
    import zipfile
    from xml.sax.saxutils import escape

    def ligne(i, valeurs):
        cellules = "".join(f'<c r="{chr(65 + j)}{i}" t="inlineStr"><is><t>{escape(v)}</t></is></c>'
                           for j, v in enumerate(valeurs) if v)
        return f'<row r="{i}">{cellules}</row>'
    feuille = ('<?xml version="1.0" encoding="UTF-8"?><worksheet xmlns='
               '"http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData>'
               + "".join(ligne(i + 1, l) for i, l in enumerate(lignes)) + "</sheetData></worksheet>")
    with zipfile.ZipFile(chemin, "w") as z:
        z.writestr("xl/worksheets/sheet1.xml", feuille)
    return chemin


def test_inclusion_sources_et_types_retenus(tmp_path):
    entete = ["", "id", "siret", "nom", "source", "lien_source", "reseaux_porteurs"]
    chemin = ecrire_xlsx(tmp_path / "s.xlsx", [entete,
        ["0", "e--1", "33000000300013", "CHANTIER A", "emplois-de-linclusion",
         "https://emplois.inclusion.beta.gouv.fr/company/2/card", "['aci']"],
        ["1", "e--2", "33000000300021", "CHANTIER B", "emplois-de-linclusion",
         "https://emplois.inclusion.beta.gouv.fr/company/1/card", "['aci', 'ei']"],
        ["2", "e--3", "33000000300039", "GEIQ C", "emplois-de-linclusion", "", "['geiq']"],
        ["3", "f--4", "44000000400014", "ESAT D", "finess", "", "['esat']"],
        ["4", "d--5", "55000000500015", "DECLARE PAR ELLE-MEME", "dora", "https://dora.exemple", "['ei']"],
        ["5", "e--6", "66000000600016", "MISSION LOCALE", "emplois-de-linclusion", "", "['mission-locale']"],
        ["6", "e--7", "", "SANS SIRET", "emplois-de-linclusion", "", "['ei']"],
    ])
    r = engagements.normaliser_inclusion({"s.xlsx": chemin}, CONFIG, "2026-12-21", "v")
    assert r["lues"] == 5 and r["sans_siret"] == 1 and set(r["par_siren"]) == {"330000003", "440000004"}
    f = {x.nature: x for x in r["par_siren"]["330000003"]}
    assert set(f) == {"insertion_activite_economique", "geiq"}
    siae = f["insertion_activite_economique"]
    assert siae.id == "inclusion:insertion_activite_economique:330000003" and siae.theme == "social"
    assert siae.texte == ("Structure d'insertion par l'activité économique, conventionnée par l'État : "
                          "2 ateliers et chantiers d'insertion, entreprise d'insertion, d'après les emplois "
                          "de l'inclusion (référentiel data·inclusion).")
    assert siae.url == "https://emplois.inclusion.beta.gouv.fr/company/1/card"
    assert f["geiq"].url == CONFIG["url"]  # pas de fiche : page du jeu de données
    (e,) = r["par_siren"]["440000004"]
    assert e.nature == "travail_protege" and "ESAT" in e.texte and "d'après FINESS" in e.texte
    assert not any("CHANTIER" in x.texte or "ESAT D" in x.texte for x in r["faits"])  # noms non repris


# --- téléchargement : liste récente reprise -------------------------------------------

def test_liste_recente_reprise(tmp_path, monkeypatch):
    from eticalsearch.imports import telechargement
    (tmp_path / "2026-12-20").mkdir()
    (tmp_path / "2026-12-20" / "f.csv").write_text("x")
    appels = []
    monkeypatch.setattr(telechargement, "telecharger", lambda u, d, *a: appels.append(d) or d)
    chemins, jour = telechargement.telecharger_recent({"f.csv": "u"}, tmp_path, 7, date(2026, 12, 23))
    assert jour == "2026-12-20" and chemins["f.csv"] == tmp_path / "2026-12-20" / "f.csv"
    _, jour = telechargement.telecharger_recent({"f.csv": "u"}, tmp_path, 2, date(2026, 12, 23))
    assert jour == "2026-12-23"  # trop ancienne : celle du jour


# --- Sirene ---------------------------------------------------------------------------

CONFIG_S = {
    "nom": "Sirene test", "producteur": "Insee", "url": "u", "licence": "Licence-Ouverte-2.0",
    "licence_url": "l", "attribution": "a", "url_telechargement": "u", "sha256": "abc",
    "date_donnees": "2026-12-01", "secteurs": {"58.11Z": "Édition de livres"},
    "etat": "A", "exclure_categories_juridiques": ["1000"],
}


def unites(tmp_path) -> Path:
    entete = (FIX / "sirene.csv").read_text("utf-8").splitlines()[0].split(",")

    def ligne(siren, nom, code, cj="5710", mission="", ess=""):
        l = dict.fromkeys(entete, "")
        l.update(siren=siren, statutDiffusionUniteLegale="O", etatAdministratifUniteLegale="A",
                 denominationUniteLegale=nom, categorieJuridiqueUniteLegale=cj,
                 activitePrincipaleUniteLegale=code, nomenclatureActivitePrincipaleUniteLegale="NAFRev2",
                 societeMissionUniteLegale=mission, economieSocialeSolidaireUniteLegale=ess)
        return l

    chemin = tmp_path / "unites.csv"
    with chemin.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, entete)
        w.writeheader()
        w.writerows([ligne("300000001", "EDITIONS A MISSION", "58.11Z", mission="O"),
                     ligne("300000002", "SCOP EDITIONS", "58.11Z", cj="5458", ess="O", mission="N"),
                     ligne("300000003", "CONSEIL A MISSION", "70.22Z", mission="O"),
                     ligne("300000004", "ARTISAN EPV", "23.41Z"),
                     ligne("300000005", "AUTRE SOCIETE", "23.41Z"),
                     ligne("300000006", "", "70.22Z", cj="1000", mission="O")])  # entrepreneur individuel
    return chemin


def test_sirene_societes_a_mission_et_titulaires(tmp_path):
    chemin = unites(tmp_path)
    r = sirene.normaliser_source(chemin, CONFIG_S, "2026-12-23T00:00:00+00:00")
    assert [e.identifiants["siren"] for e in r["entites"]] == ["300000001", "300000002"]
    config = {**CONFIG_S, "toutes_activites_societes_a_mission": True}
    r = sirene.normaliser_source(chemin, config, "2026-12-23T00:00:00+00:00", sirens_en_plus={"300000004"})
    assert [e.identifiants["siren"] for e in r["entites"]] == ["300000001", "300000002", "300000003", "300000004"]
    assert r["par_engagement"] == 2
    a = {e.identifiants["siren"]: e.attributs["sirene"] for e in r["entites"]}
    assert a["300000001"]["societe_mission"] is True and a["300000002"]["societe_mission"] is False
    faits = sirene.faits_engagements(r["entites"], r["source"])
    assert {(x.entite, x.nature) for x in faits} == {
        ("organisation:siren-300000001", "societe_a_mission"),
        ("organisation:siren-300000003", "societe_a_mission"),
        ("organisation:siren-300000002", "economie_sociale_solidaire")}
    m = next(x for x in faits if x.entite.endswith("300000001"))
    assert m.date == "2026-12-01" and "données du 1er décembre 2026" in m.texte
    assert m.url == "https://annuaire-entreprises.data.gouv.fr/entreprise/300000001"


# --- fusion -------------------------------------------------------------------------------

def test_fusion_garde_les_faits_des_societes_connues(tmp_path):
    from eticalsearch.imports import mdiplo
    m = mdiplo.normaliser_source(FIX / "mdiplo", {
        "nom": "m", "producteur": "p", "url": "u", "licence": "ODC-By-1.0", "licence_url": "l",
        "attribution": "a", "date_donnees": "2024-12-17", "commit": "abc", "depot": "x/y"},
        "2026-12-18T00:00:00+00:00")
    s = sirene.normaliser_source(unites(tmp_path), CONFIG_S, "2026-12-23T00:00:00+00:00")
    bio = ecrire(tmp_path / "bio.csv", BIO, [
        ["30000000100011", "1", "EDITIONS", "75000", "2020-01-01", "Préparation", "Ecocert France"],
        ["99999999900019", "2", "INCONNUE", "75000", "2020-01-01", "Production", "Ecocert France"]], ";")
    eng = engagements.normaliser_agencebio({"bio.csv": bio}, CONFIG, "2026-12-22", "v")
    f = fusion.fusionner(m, None, {}, s, engagements=[eng])
    natures = {(x.entite, x.nature) for x in f["faits"] if x.source in ("agencebio", "sirene")}
    assert natures == {("organisation:siren-300000001", "certification_bio"),
                       ("organisation:siren-300000001", "societe_a_mission"),
                       ("organisation:siren-300000002", "economie_sociale_solidaire")}
    assert eng["rattaches"] == 1 and any("1 laissés de côté" in j for j in f["journal"])
    assert "agencebio" in [x.id for x in f["sources"]]


def test_rapport_compte_les_engagements(tmp_path):
    from eticalsearch.imports import __main__ as imports, mdiplo
    m = mdiplo.normaliser_source(FIX / "mdiplo", {
        "nom": "m", "producteur": "p", "url": "u", "licence": "ODC-By-1.0", "licence_url": "l",
        "attribution": "a", "date_donnees": "2024-12-17", "commit": "abc", "depot": "x/y"},
        "2026-12-18T00:00:00+00:00")
    s = sirene.normaliser_source(unites(tmp_path), CONFIG_S, "2026-12-23T00:00:00+00:00")
    bio = ecrire(tmp_path / "bio.csv", BIO, [
        ["30000000100011", "1", "EDITIONS", "75000", "2020-01-01", "Préparation", "Ecocert France"]], ";")
    eng = engagements.normaliser_agencebio({"bio.csv": bio}, CONFIG, "2026-12-22", "v")
    f = fusion.fusionner(m, None, {}, s, engagements=[eng])
    texte = imports.rapport(m, {"avertissements": []}, f, s, eng=[eng])
    assert "## Engagements et reconnaissances" in texte
    assert "- societe_a_mission : 1 faits" in texte and "- certification_bio : 1 faits" in texte
    assert "liste agencebio (mise à jour du 2026-12-22) : 1 lignes" in texte


def test_date_de_mise_a_jour(tmp_path, monkeypatch):
    """Date lue dans les métadonnées et gardée ; illisible : jour du
    téléchargement, non gardé, avec un avertissement."""
    def recent(fichiers, dossier, jours):
        (dossier / "2026-12-23").mkdir(parents=True, exist_ok=True)
        return {n: dossier / "2026-12-23" / n for n in fichiers}, "2026-12-23"
    monkeypatch.setattr(engagements, "telecharger_recent", recent)
    monkeypatch.setattr(engagements.time, "sleep", lambda s: None)
    config = {**CONFIG, "meta_url": "https://exemple.org/meta", "meta_cle": "metas.modified"}
    monkeypatch.setattr(engagements, "lire_json", lambda u: (_ for _ in ()).throw(OSError("réseau")))
    _, d, avert = engagements.telecharger_source("epv", config, tmp_path)
    assert d == "2026-12-23" and "illisible" in avert
    assert not (tmp_path / "epv" / "2026-12-23" / "date_donnees.txt").exists()
    monkeypatch.setattr(engagements, "lire_json", lambda u: {"metas": {"modified": "2026-10-26T16:43:37+00:00"}})
    assert engagements.telecharger_source("epv", config, tmp_path)[1:] == ("2026-10-26", None)
    monkeypatch.setattr(engagements, "lire_json", lambda u: {})
    assert engagements.telecharger_source("epv", config, tmp_path)[1] == "2026-10-26"  # gardée
