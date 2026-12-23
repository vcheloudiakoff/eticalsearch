"""Sources sociales et d'influence par SIREN : Egapro (index de l'égalité
professionnelle, représentation aux postes de direction) et répertoire des
représentants d'intérêts de la HATVP. Petites données fabriquées, reprenant
les colonnes réelles des fichiers du 23/12/2026."""

import csv
import io
import zipfile
from pathlib import Path

from eticalsearch import fiche
from eticalsearch.imports import egapro, fusion, hatvp, xlsx
from eticalsearch.imports.__main__ import rapport_par_siren
from eticalsearch.modele import Entite, Fait

RACINE = Path(__file__).resolve().parents[1]


# --- lecteur XLSX -----------------------------------------------------------------

def classeur(chemin: Path, lignes: list[list], partages: list[str] | None = None) -> Path:
    """Classeur minimal : textes en ligne, sauf ceux de `partages` (texte partagé)."""
    partages = partages or []
    def cellule(ref, v):
        if isinstance(v, (int, float)):
            return f'<c r="{ref}" t="n"><v>{v}</v></c>'
        if v in partages:
            return f'<c r="{ref}" t="s"><v>{partages.index(v)}</v></c>'
        return f'<c r="{ref}" t="inlineStr"><is><t>{v}</t></is></c>'
    rangs = "".join(
        f'<row r="{i + 1}">' + "".join(cellule(f"{chr(65 + j)}{i + 1}", v) for j, v in enumerate(l)
                                       if v is not None) + "</row>"
        for i, l in enumerate(lignes))
    ns = 'xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"'
    with zipfile.ZipFile(chemin, "w") as z:
        z.writestr("xl/worksheets/sheet1.xml", f"<worksheet {ns}><sheetData>{rangs}</sheetData></worksheet>")
        if partages:
            z.writestr("xl/sharedStrings.xml", f"<sst {ns}>" + "".join(
                f"<si><t>{t}</t></si>" for t in partages) + "</sst>")
    return chemin


def test_xlsx_textes_nombres_cellules_vides(tmp_path):
    c = classeur(tmp_path / "a.xlsx", [["Année", "SIREN", "Note"], [2024, "111222333", None, "NC"],
                                       [2025.0, "Partagé", 12]], partages=["Partagé"])
    lignes = list(xlsx.dictionnaires(c))
    assert lignes[0] == {"Année": "2024", "SIREN": "111222333", "Note": ""}
    assert lignes[1] == {"Année": "2025", "SIREN": "Partagé", "Note": "12"}


# --- Egapro ---------------------------------------------------------------------------

def ligne_index(annee, siren, note, structure="Entreprise", membres="", tranche="50 à 250", **notes):
    l = {"Année": annee, "Structure": structure, "Tranche d'effectifs": tranche, "SIREN": siren,
         "Raison Sociale": "DUPONT JEAN", "Nom UES": "UES DUPONT" if membres else "",
         "Entreprises UES (SIREN)": membres, "Note Index": note}
    for col, _, _ in egapro.INDICATEURS:
        l.setdefault(col, "")
    l.update(notes)
    return l


def test_index_derniere_annee_en_detail_et_annees_precedentes():
    faits, k = egapro.faits_index([
        ligne_index("2024", "111222333", "88"),
        ligne_index("2025", "111222333", "93", **{"Note Ecart rémunération": "38",
                                                  "Note Retour congé maternité": "NC"}),
        ligne_index("2023", "111222333", "NC"),
    ], "2026-12-23")
    assert k == {"lignes": 3, "societes": 1}
    (f,) = faits
    assert f.entite == "organisation:siren-111222333" and f.nature == "egapro_index"
    assert f.theme == "social" and f.date == "2025-12-31"
    assert "indicateurs de l'année 2025 : 93/100" in f.texte
    assert "écart de rémunération 38/40" in f.texte
    assert "augmentations au retour de congé maternité non calculable" in f.texte
    assert "Années précédentes : 2024 : 88/100 ; 2023 : non calculable." in f.texte
    assert f.url.endswith("query=111222333")
    assert "DUPONT" not in f.texte  # aucun nom repris du fichier


def test_index_ues_membres_et_declaration_propre_prioritaire():
    ues = ligne_index("2025", "111222333", "80", structure="Unité Economique et Sociale (UES)",
                      membres="FILIALE A (444555666),FILIALE B (777888999)", tranche="1000 et plus")
    propre = ligne_index("2025", "777888999", "95")
    faits, k = egapro.faits_index([ues, propre], "2026-12-23")
    par = {f.entite.rsplit("-", 1)[1]: f for f in faits}
    assert set(par) == {"111222333", "444555666", "777888999"}
    assert "UES) de 3 sociétés" in par["111222333"].texte
    a = par["444555666"]
    assert "80/100" in a.texte and "par la société de SIREN 111222333" in a.texte
    assert a.references == [{"libelle": "SIREN 111222333", "entites": ["organisation:siren-111222333"]}]
    assert "95/100" in par["777888999"].texte  # sa propre déclaration, pas celle de l'UES
    assert not any("FILIALE" in f.texte or "UES DUPONT" in f.texte for f in faits)


def test_representation_postes_de_direction():
    base = {"SIREN": "111222333", "Nom_Entreprise": "X", "Membres_pourcentage_femmes": "33",
            "Membres_pourcentage_hommes": "67"}
    faits, _ = egapro.faits_representation([
        {**base, "Annee_ecarts": "2025", "Cadres_pourcentage_femmes": "19.81", "Cadres_pourcentage_hommes": "80.19"},
        {**base, "Annee_ecarts": "2024", "Cadres_pourcentage_femmes": "NC", "Cadres_pourcentage_hommes": "NC"},
    ])
    (f,) = faits
    assert f.nature == "egapro_representation" and f.date == "2025-12-31"
    assert "cadres dirigeants : 19,81 % de femmes, 80,19 % d'hommes" in f.texte
    assert "2024 : cadres dirigeants : non calculable" in f.texte


def test_egapro_normaliser_source(tmp_path):
    entete = list(ligne_index("2025", "111222333", "90"))
    c = classeur(tmp_path / "i.xlsx", [entete, list(ligne_index("2025", "111222333", "90").values())])
    cfg = {"nom": "n", "producteur": "p", "url": "u", "licence": "Licence-Ouverte-2.0", "licence_url": "l",
           "attribution": "a", "url_telechargement": "https://exemple/i.xlsx"}
    r = egapro.normaliser_source({egapro.SOURCE_INDEX: (c, "2026-12-23")}, {egapro.SOURCE_INDEX: cfg})
    (s,) = r["sources"]
    assert s.id == "egapro_index" and s.date_donnees == "2026-12-23" and len(s.version) == 64
    assert len(r["faits"]) == 1


# --- HATVP ------------------------------------------------------------------------------

def table(lignes: list[dict]) -> str:
    sortie = io.StringIO()
    w = csv.DictWriter(sortie, fieldnames=list(lignes[0]), delimiter=";")
    w.writeheader()
    w.writerows(lignes)
    return sortie.getvalue()


def rep(rid, siren, nom, categorie="Société commerciale", **extra):
    return {"representants_id": rid, "denomination": nom, "identifiant_national": siren,
            "type_identifiant_national": "SIREN", "label_categorie_organisation": categorie,
            "date_premiere_publication": "13/02/2019 09:39:12", "dateCessation": "", **extra}


def exercice(eid, rid, debut, fin, n="0", montant="", incomplet="False", sans="False", publie=""):
    return {"exercices_id": eid, "representants_id": rid, "date_debut": debut, "date_fin": fin,
            "exercice_sans_activite": sans, "nombre_activites": n, "declaration_incomplete": incomplet,
            "date_publication": publie, "montant_depense": montant, "nombre_salaries": "1.5" if montant else ""}


def archive_hatvp(chemin: Path) -> Path:
    tables = {
        "1_informations_generales": [
            rep("0", "111222333", "EXEMPLE SA"),
            rep("1", "444555666", "CABINET CONSEIL", categorie="Cabinet de conseil"),
            rep("2", "999888777", "MARTIN PAUL", categorie="Travailleur indépendant"),
            rep("3", "W751234567", "ASSOCIATION", categorie="Association", type_identifiant_national="RNA"),
        ],
        "2_dirigeants": [{"representants_id": "0", "nom_dirigeant": "DURAND", "prenom_dirigeant": "Marie"}],
        "3_collaborateurs": [{"representants_id": "0", "nom_collaborateur": "LEROY", "prenom_collaborateur": "Luc"}],
        "4_clients": [
            {"representants_id": "1", "ancienClient": "False", "dateAjout": "03-10-2019 19:29", "dateCessation": "",
             "dateDesactivation": "", "denomination_client": "EXEMPLE", "identifiant_national_client": "111222333",
             "type_identifiant_national_client": "SIREN"},
            {"representants_id": "2", "ancienClient": "False", "dateAjout": "01-01-2020 10:00", "dateCessation": "",
             "dateDesactivation": "", "denomination_client": "EXEMPLE", "identifiant_national_client": "111222333",
             "type_identifiant_national_client": "SIREN"},
            {"representants_id": "1", "ancienClient": "True", "dateAjout": "03-10-2019 19:29",
             "dateCessation": "31/12/2023", "dateDesactivation": "22-03-2024 17:30",
             "denomination_client": "AUTRE", "identifiant_national_client": "222333444",
             "type_identifiant_national_client": "SIREN"},
        ],
        "5_affiliations": [{"denomination_affiliation": "FEDERATION EXEMPLE", "identifiant_national_affiliation": "1",
                            "type_identifiant_national_affiliation": "SIREN", "representants_id": "0",
                            "dateCessation": ""}],
        "7_domaines_intervention": [{"domaines_intervention_actions_menees": "Santé", "activite_id": "0"},
                                    {"domaines_intervention_actions_menees": "Santé", "activite_id": "1"},
                                    {"domaines_intervention_actions_menees": "Energie", "activite_id": "1"}],
        "8_objets_activites": [
            {"activite_id": "0", "exercices_id": "0", "date_publication_activite": "2025-03-01",
             "identifiant_fiche": "A", "objet_activite": "Rencontre avec Mme DUBOIS au sujet du texte"},
            {"activite_id": "1", "exercices_id": "1", "date_publication_activite": "2026-03-01",
             "identifiant_fiche": "B", "objet_activite": "Amendement"}],
        "15_exercices": [
            exercice("0", "0", "2024-01-01", "2024-12-31", "1", "< 10 000 €", publie="2025-03-01"),
            exercice("1", "0", "2025-01-01", "2025-12-31", "12", "≥ 100 000 € et < 200 000 €", publie="2026-03-01"),
            exercice("2", "0", "2026-01-01", "2026-12-31"),
            exercice("3", "1", "2025-01-01", "2025-12-31", incomplet="True"),
            exercice("4", "2", "2025-01-01", "2025-12-31", "3", "< 10 000 €", publie="2026-03-01"),
        ],
    }
    with zipfile.ZipFile(chemin, "w") as z:
        for nom, lignes in tables.items():
            z.writestr(f"Vues_Separees/{nom}.csv", table(lignes))
    return chemin


CONFIG_HATVP = {"nom": "Répertoire", "producteur": "HATVP", "url": "u", "licence": "Licence-Ouverte-1.0",
                "licence_url": "l", "attribution": "a",
                "url_telechargement": "https://www.hatvp.fr/agora/opendata/csv/Vues_Separees_CSV.zip"}


def faits_hatvp(tmp_path):
    r = hatvp.normaliser_source(archive_hatvp(tmp_path / "v.zip"), "2026-12-23", CONFIG_HATVP)
    return r, {f.id: f for f in r["faits"]}


def test_hatvp_representant(tmp_path):
    r, faits = faits_hatvp(tmp_path)
    f = faits["hatvp:representant:111222333"]
    assert f.theme == "juridique" and f.nature == "hatvp_representant" and f.date == "2025-12-31"
    assert f.url == "https://www.hatvp.fr/fiche-organisation/?organisation=111222333"
    assert "depuis le 13/02/2019" in f.texte
    assert ("Dernier exercice du 01/01/2025 au 31/12/2025 : 12 activités de représentation d'intérêts, "
            "dépenses déclarées ≥ 100 000 € et < 200 000 €, personnes employées à ces activités : 1,5 au plus"
            ) in f.texte
    assert "Exercices précédents : 2024 : 1 activité, < 10 000 €." in f.texte
    assert "Santé (2), Energie (1)" in f.texte
    assert "FEDERATION EXEMPLE" in f.texte
    assert r["sources"][0].id == "hatvp"


def test_hatvp_aucun_nom_de_personne(tmp_path):
    r, faits = faits_hatvp(tmp_path)
    tout = " ".join(f.texte + " " + " ".join(x["libelle"] for x in f.references) for f in r["faits"])
    for nom in ("DURAND", "Marie", "LEROY", "DUBOIS", "MARTIN PAUL"):
        assert nom not in tout
    # le travailleur indépendant n'a pas de fiche, ni comme cabinet chez un client
    assert "hatvp:representant:999888777" not in faits
    assert r["comptes"]["hatvp"]["individuels_ecartes"] == 1
    assert r["comptes"]["hatvp"]["clients_de_individuels_ecartes"] == 1
    assert r["comptes"]["hatvp"]["sans_siren"] == 1


def test_hatvp_declaration_incomplete_reproche_officiel(tmp_path):
    _, faits = faits_hatvp(tmp_path)
    f = faits["hatvp:incomplete:444555666:3"]
    assert f.nature == "hatvp_declaration_incomplete" and f.date == "2026-12-23"
    assert "exercice du 01/01/2025 au 31/12/2025" in f.texte and "situation au 23/12/2026" in f.texte
    natures = fiche.charger_natures(RACINE / "config")
    assert natures["hatvp_declaration_incomplete"]["rubrique"] == "reproche"
    assert natures["hatvp_declaration_incomplete"]["preuve"] == "officiel"
    # les faits chiffrés restent sans rubrique (« autres faits »)
    for n in ("egapro_index", "egapro_representation", "hatvp_representant", "hatvp_client"):
        assert n not in natures


def test_hatvp_clients(tmp_path):
    _, faits = faits_hatvp(tmp_path)
    f = faits["hatvp:client:111222333"]
    assert f.texte == ("Déclarée cliente par 1 représentant d'intérêts inscrit au répertoire de la HATVP : "
                       "CABINET CONSEIL (depuis le 03/10/2019).")
    assert f.references == [{"libelle": "CABINET CONSEIL", "entites": ["organisation:siren-444555666"]}]
    assert f.url.endswith("organisation=444555666")
    g = faits["hatvp:client:222333444"]
    assert "ancienne cliente par 1 représentant" in g.texte and "(jusqu'au 31/12/2023)" in g.texte


# --- fusion et rapport -------------------------------------------------------------------

def test_fusion_garde_les_societes_connues_seulement():
    entites = {"organisation:siren-111222333": Entite(id="organisation:siren-111222333", nom="Exemple",
                                                      genre="organisation")}
    lot = {"sources": [], "faits": [
        Fait(id="a", entite="organisation:siren-111222333", theme="juridique", nature="hatvp_client",
             date="2026-12-23", texte="t", source="hatvp",
             references=[{"libelle": "CABINET", "entites": ["organisation:siren-444555666"]}]),
        Fait(id="b", entite="organisation:siren-999999999", theme="social", nature="egapro_index",
             date="2025-12-31", texte="t", source="egapro_index"),
    ]}
    faits = []
    journal = fusion.ajouter_faits_par_siren(entites, faits, lot)
    assert [f.id for f in faits] == ["a"]
    assert faits[0].references == [{"libelle": "CABINET", "entites": []}]
    assert lot["rattaches"] == {"hatvp_client": 1}
    assert journal == ["egapro_index : 1 faits sur des sociétés absentes de la base, non repris"]
    texte = "\n".join(rapport_par_siren([{**lot, "comptes": {"hatvp": {"clients": 1}}}]))
    assert "- hatvp : clients 1" in texte and "hatvp_client : 1 faits rattachés" in texte
