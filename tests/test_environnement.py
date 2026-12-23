"""Faits environnementaux : installations classées (Géorisques), registre des
émissions polluantes (IREP), bilans GES de l'ADEME.

Données fictives, reprenant la structure réelle des sources (API Géorisques,
archive IREP, export CSV de data.ademe.fr).
"""

import csv
import gzip
import io
import json
import zipfile
from pathlib import Path

import pytest

from eticalsearch import fiche
from eticalsearch.imports import bilans_ges, fusion, icpe, irep, sirene
from eticalsearch.modele import Entite, Fait, Source

CONFIG = {"nom": "n", "producteur": "p", "url": "u", "licence": "Licence-Ouverte-2.0",
          "licence_url": "l", "attribution": "a", "date_extraction": "2026-12-23", "api": "https://api",
          "annee": 2025, "date_donnees": "2026-09-16", "url_telechargement": "https://f/2025.zip"}
CONNUS = {"111222333": "organisation:siren-111222333", "444555666": "organisation:siren-444555666"}


# --- installations classées -------------------------------------------------------

def installation(aiot, siret, commune="Rouen", regime="Autorisation", seveso="Non Seveso",
                 etat="En exploitation avec titre", documents=(), inspections=()):
    """Une installation telle que la renvoie l'API Géorisques."""
    return {"raisonSociale": "NOM QUI PEUT ÊTRE UNE PERSONNE", "codeAIOT": aiot, "siret": siret,
            "commune": commune, "codeInsee": "76540", "regime": regime, "statutSeveso": seveso,
            "etatActivite": etat, "ied": False, "prioriteNationale": False, "date_maj": "2026-08-31",
            "inspections": [{"dateInspection": "2026-05-04", "fichierInspection": {
                "nomFichier": "20260504_JeanDUPONT_rapport", "typeFichier": "Rapport d'inspection publiable"}}
                for _ in inspections],
            "documentsHorsInspection": [
                {"typeFichier": t, "dateFichier": d, "nomFichier": n,
                 "urlFichier": f"https://www.georisques.gouv.fr/webappReport/ws/installations/document/{aiot}{i}"}
                for i, (t, d, n) in enumerate(documents)]}


INSTALLATIONS = [
    installation("0005800378", "11122233300011", "Sandouville", seveso="Seveso seuil haut", documents=[
        ("AP mise en demeure", "2024-03-21", "20240321_APMD"),
        ("AP mise en demeure", "2024-03-21", "20240321_APMD annexe"),  # même jour : un seul arrêté
        ("Arrêté de mise en demeure", "2026-04-22", "20260422 APMD + amende Société X"),
        ("AP levée de mise en demeure", "2025-01-10", "levée"),
        ("AP prescriptions complémentaires", "2020-01-01", "APC")], inspections=[1]),
    installation("0005800379", "11122233300029", "Le Havre", regime="Enregistrement"),
    installation("0005800380", "11122233300037", "Rouen", etat="En fin d'exploitation"),
    installation("0005800381", "44455566600012", "Gardanne", regime="Autres régimes"),
    installation("0005800382", "99988877700015", "Marseille", documents=[
        ("AP mise en demeure", "2023-01-01", "APMD")]),          # société absente de la base
    installation("0005800383", None, "Fos", regime="Non ICPE"),  # sans SIRET
]


def test_icpe_reduire_ne_garde_ni_noms_ni_titres_d_inspection():
    r = icpe.reduire(INSTALLATIONS[0])
    texte = json.dumps(r, ensure_ascii=False)
    assert "PERSONNE" not in texte and "DUPONT" not in texte
    assert r["inspections"] == 1
    assert {d["type"] for d in r["documents"]} == {"AP mise en demeure", "Arrêté de mise en demeure",
                                                   "AP levée de mise en demeure"}


def icpe_faits():
    donnees = [icpe.reduire(i) for i in INSTALLATIONS]
    return icpe.normaliser_source(Path("/inexistant"), CONNUS, CONFIG, donnees=donnees)


def test_icpe_un_fait_par_societe():
    r = icpe_faits()
    faits = {(f.entite, f.nature): f for f in r["faits"]}
    assert set(faits) == {("organisation:siren-111222333", "icpe_installations"),
                          ("organisation:siren-111222333", "icpe_mise_en_demeure")}
    # 444555666 : seule installation à déclaration (« autres régimes »), aucun fait
    assert r["compte"]["rattachees"] == 2 and r["compte"]["societes"] == 3


def test_icpe_installations_neutre():
    f = next(f for f in icpe_faits()["faits"] if f.nature == "icpe_installations")
    assert f.theme == "environnement"
    # l'installation en fin d'exploitation n'est pas comptée
    assert f.texte.startswith("Exploite 2 installations classées")
    assert "1 Seveso seuil haut, 1 soumise à autorisation, 1 soumise à enregistrement" in f.texte
    assert "Sites Seveso : Sandouville (seuil haut)" in f.texte
    assert f.url == "https://www.georisques.gouv.fr/risques/installations/donnees/details/0005800378"


def test_icpe_mises_en_demeure():
    f = next(f for f in icpe_faits()["faits"] if f.nature == "icpe_mise_en_demeure")
    assert f.date == "2026-04-22"
    assert f.texte.startswith("2 arrêtés préfectoraux de mise en demeure publiés sur Géorisques "
                              "pour 1 installation classée")
    assert "du 21/03/2024 au 22/04/2026" in f.texte
    assert "Derniers : 22/04/2026, Sandouville ; 21/03/2024, Sandouville." in f.texte
    assert "Le titre de 1 de ces documents mentionne une amende ou une astreinte" in f.texte
    assert "1 arrêté de levée de mise en demeure publié." in f.texte
    assert "peut viser l'exploitant précédent" in f.texte
    assert "Société X" not in f.texte  # titres jamais recopiés


def test_icpe_sirens_cites():
    donnees = [icpe.reduire(i) for i in INSTALLATIONS]
    # Seveso en activité ou mise en demeure ; pas les simples exploitantes
    assert icpe.sirens_cites(donnees) == {"111222333", "999888777"}


def test_icpe_telechargement_par_departement(tmp_path):
    appels = []

    def page(api, dep, n):
        appels.append((dep, n))
        return {"total_pages": 2, "data": [INSTALLATIONS[n - 1]]}

    config = {**CONFIG, "departements": ["76", "2A"]}
    dossier = icpe.telecharger_source(config, tmp_path, page=page, attendre=lambda s: None)
    assert appels == [("76", 1), ("76", 2), ("2A", 1), ("2A", 2)]
    assert len(icpe.lire(dossier)) == 4
    assert json.loads((dossier / "recolte.json").read_text())["departements"] == ["2A", "76"]
    # reprise : un département déjà récolté n'est pas refait
    icpe.telecharger_source(config, tmp_path, page=page, attendre=lambda s: None)
    assert len(appels) == 4
    assert icpe.date_recolte(dossier, config) == json.loads(
        (dossier / "recolte.json").read_text())["fin"][:10]


# --- registre des émissions polluantes --------------------------------------------

def _csv(lignes: list[dict]) -> str:
    sortie = io.StringIO()
    w = csv.DictWriter(sortie, fieldnames=list(lignes[0]), delimiter=";", lineterminator="\r\n")
    w.writeheader()
    w.writerows(lignes)
    return sortie.getvalue()


def archive_irep(tmp_path) -> Path:
    etab = lambda i, siret, commune: {"identifiant": i, "nom_etablissement": "X", "numero_siret": siret,
                                      "commune": commune, "code_ape": "2013B"}
    em = lambda i, milieu, polluant, q: {"identifiant": i, "annee_emission": "2025", "milieu": milieu,
                                         "polluant": polluant, "quantite": q, "unite": "kg/an"}
    dech = lambda i, q: {"identifiant": i, "annee": "2025", "quantite": q, "unite": "tonnes/an"}
    chemin = tmp_path / "2025.zip"
    with zipfile.ZipFile(chemin, "w") as z:
        z.writestr("2025/etablissements.csv", _csv([
            etab("0001", "11122233300011", "ROUEN"), etab("0002", "11122233300029", "LE HAVRE"),
            etab("0003", "77788899900011", "LYON")]))
        z.writestr("2025/emissions.csv", _csv([
            em("0001", "Air", "Dioxyde de carbone (CO2) total (d'origine biomasse et non biomasse)", "1500000"),
            em("0001", "Air", "Dioxyde de carbone (CO2) d'origine biomasse", "500000"),
            em("0002", "Air", "Dioxyde de carbone (CO2) total (d'origine biomasse et non biomasse)", "500000"),
            em("0002", "Eau (direct)", "Azote total", "12000"),
            em("0002", "Air", "Méthane (CH4)", "< seuil")]))
        z.writestr("2025/Prod_dechets_dangereux.csv", _csv([dech("0001", "10.5"), dech("0002", "2")]))
        z.writestr("2025/Prod_dechets_non_dangereux.csv", _csv([dech("0001", "100")]))
    return chemin


def test_irep_un_fait_par_societe(tmp_path):
    chemin = archive_irep(tmp_path)
    r = irep.normaliser_source(chemin, CONNUS, CONFIG)
    assert len(r["faits"]) == 1 and r["compte"] == {"etablissements": 3, "societes": 2, "rattachees": 1}
    f = r["faits"][0]
    assert f.nature == "irep_declaration" and f.theme == "environnement" and f.date == "2026-09-16"
    assert "2 établissements (Le Havre, Rouen)" in f.texte
    # CO2 total additionné sur les deux établissements ; sa part biomasse n'est pas répétée
    assert ("dans l'air : Dioxyde de carbone (CO2) total (d'origine biomasse et non biomasse) 2\u202f000 t"
            in f.texte)
    assert "biomasse 500" not in f.texte
    assert "dans l'eau (rejet direct) : Azote total 12 t" in f.texte
    assert "1 déclaration « sous le seuil »" in f.texte
    assert "Déchets produits : dangereux 12,5 t, non dangereux 100 t." in f.texte
    assert "pas un dépassement de valeur limite" in f.texte
    assert f.url.endswith("/details/0001")
    assert irep.sirens_cites(irep.lire(chemin)) == {"111222333", "777888999"}


# --- bilans GES -------------------------------------------------------------------

ENTETE = {"id": "Id", "methode_beges_v4v5": "Méthode BEGES (V4,V5)",
          "date_de_publication": "Date de publication", "type_de_structure": "Type de structure",
          "raison_sociale": "Raison sociale", "siren_principal": "SIREN principal",
          "siren_des_entites_consolidees": "SIREN des entités consolidées",
          "mode_de_consolidation": "Mode de consolidation", "annee_de_reporting": "Année de reporting"}


def ligne_ges(id, siren, annee, publication, postes=None, type_="Entreprise", consolides="",
              nom="EXEMPLE SA", methode="v5"):
    l = {c: "" for c in bilans_ges.COLONNES}
    l.update(id=id, siren_principal=siren, annee_de_reporting=str(annee), date_de_publication=publication,
             type_de_structure=type_, raison_sociale=nom, siren_des_entites_consolidees=consolides,
             methode_beges_v4v5=methode)
    for p, v in (postes or {}).items():
        l[f"emissions_publication_p{p.replace('.', '')}"] = str(v)
    # libellés de colonnes, comme l'export CSV de data.ademe.fr
    return {ENTETE.get(k, f"Emissions publication P{k[-2]}.{k[-1]}" if k.startswith("emissions") else k): v
            for k, v in l.items()}


def fichier_ges(tmp_path, lignes) -> Path:
    chemin = tmp_path / "bilans.csv.gz"
    sortie = io.StringIO()
    w = csv.DictWriter(sortie, fieldnames=list(lignes[0]))
    w.writeheader()
    w.writerows(lignes)
    chemin.write_bytes(gzip.compress(("\ufeff" + sortie.getvalue()).encode()))
    return chemin


def test_bilans_ges(tmp_path):
    chemin = fichier_ges(tmp_path, [
        # SIREN sans ses zéros de tête (colonne numérique dans la source)
        ligne_ges("b-2023", "111222333", 2023, "2024-12-12", {"1.1": 30, "1.2": 4.5, "2.1": 3, "4.1": 2000},
                  consolides="111222333,444555666"),
        ligne_ges("b-2019", "111222333", 2019, "2020-06-01", {"1.1": 1000}, methode="v4"),
        ligne_ges("c-2022", "12345678", 2022, "2023-01-01", {"1.1": 1}, type_="Collectivité territoriale (dont EPCI)"),
    ])
    r = bilans_ges.normaliser_source(chemin, CONNUS, {**CONFIG, "sha256": "abc"})
    assert r["compte"] == {"bilans": 2, "societes": 1, "rattachees": 1, "consolidees": 1}
    f = next(f for f in r["faits"] if f.nature == "bilan_ges")
    assert f.entite == "organisation:siren-111222333" and f.date == "2024-12-12"
    assert f.texte.startswith("Bilan d'émissions de gaz à effet de serre de l'année 2023 publié sur la "
                              "plateforme de l'ADEME le 12/12/2024 (méthode v5) : 2\u202f038 tCO2e déclarées")
    assert "catégorie 1 (émissions directes, scope 1) 34,5 t" in f.texte
    assert "Bilan consolidé de 2 sociétés" in f.texte
    assert "Bilans précédents publiés : 2019 (1\u202f000 t)" in f.texte
    assert f.url == "https://bilans-ges.ademe.fr/bilans/consultation/b-2023/fiche-identite"
    c = next(f for f in r["faits"] if f.nature == "bilan_ges_consolide")
    assert c.entite == "organisation:siren-444555666"
    assert c.references == [{"libelle": "EXEMPLE SA", "entites": ["organisation:siren-111222333"]}]
    assert bilans_ges.sirens_cites(bilans_ges.lire(chemin)) == {"111222333"}


def test_bilans_ges_colonnes_sans_donnees_personnelles():
    assert not {"responsable_du_suivi", "fonction", "telephone", "courriel"} & set(bilans_ges.COLONNES)


# --- Sirene, fusion, fiche --------------------------------------------------------------

SIRENE_CONFIG = {
    "nom": "Sirene test", "producteur": "Insee", "url": "u", "licence": "Licence-Ouverte-2.0",
    "licence_url": "l", "attribution": "a", "url_telechargement": "u", "sha256": "abc",
    "date_donnees": "2026-12-01", "secteurs": {"58.11Z": "Édition de livres", "60.10Z": "Radio"},
    "etat": "A", "exclure_categories_juridiques": ["1000"],
}


def test_sirene_sirens_en_plus():
    chemin = Path(__file__).parent / "fixtures" / "sirene.csv"
    # 111111111 : SCI hors secteur, ajoutée ; 222222222 : entrepreneur individuel, jamais
    r = sirene.normaliser_source(chemin, SIRENE_CONFIG, "2026-12-18T00:00:00+00:00",
                                 sirens_en_plus={"111111111", "222222222"})
    assert [e.identifiants["siren"] for e in r["entites"]] == ["775662604", "111111111", "555555555"]
    assert r["par_engagement"] == 1


def test_ajouter_faits_refuse_entite_inconnue():
    src = Source("icpe", "n", "p", "u", "l", "lu", "a", "2026-12-23", "2026-12-23", "v", "u")
    f = {"sources": [], "faits": [], "entites": [Entite("organisation:siren-111222333", "X", "organisation",
                                                        identifiants={"siren": "111222333"})]}
    assert fusion.par_siren(f["entites"]) == {"111222333": "organisation:siren-111222333"}
    bon = Fait("icpe:1", "organisation:siren-111222333", "environnement", "icpe_installations",
               "2026-12-23", "t", "icpe")
    fusion.ajouter_faits(f, {"source": src, "faits": [bon]})
    assert f["faits"] == [bon] and f["sources"] == [src]
    with pytest.raises(fusion.RapprochementManquant):
        fusion.ajouter_faits(f, {"source": src, "faits": [Fait("icpe:2", "organisation:siren-0", "environnement",
                                                                "icpe_installations", "2026", "t", "icpe")]})


def test_natures_environnement():
    natures = fiche.charger_natures(Path(__file__).parents[1] / "config")
    med = natures["icpe_mise_en_demeure"]
    assert med["rubrique"] == "reproche" and med["preuve"] == "officiel" and med["heritee"] is True
    # faits neutres : aucune rubrique
    assert not {"icpe_installations", "irep_declaration", "bilan_ges", "bilan_ges_consolide"} & set(natures)
