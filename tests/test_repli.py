"""Repli web : modèles de requête (config/requetes) et moteurs en mode lien."""

import urllib.parse
from pathlib import Path

import pytest

from eticalsearch.repli import modeles
from eticalsearch.repli.moteurs.base import Moteur, NonDisponible

CONFIG = Path(__file__).resolve().parents[1] / "config"


@pytest.fixture(scope="module")
def reglages():
    return modeles.charger(CONFIG)


def test_intentions_dans_l_ordre_du_brief(reglages):
    # propriété d'abord, puis origine, puis les pratiques
    assert [m.intention for m in reglages.modeles] == [
        "propriete", "origine", "controverses", "sanctions", "social", "environnement"]


def test_quatre_moteurs_interchangeables(reglages):
    assert [m.id for m in reglages.moteurs] == ["brave", "qwant", "duckduckgo", "mojeek"]


@pytest.mark.parametrize("nom, attendu", [
    ("GROUPE EYROLLES SA", "GROUPE EYROLLES"),
    ("SA METROPOLE TELEVISION", "METROPOLE TELEVISION"),
    ("SAS L'EQUIPE", "L'EQUIPE"),
    ("Famille Eyrolles Holding (F.E.H)", "Famille Eyrolles Holding"),
    ("EDITIONS SAS DU MONDE", "EDITIONS SAS DU MONDE"),   # forme au milieu : gardée
    ("Le Monde", "Le Monde"),
    ("Samsara", "Samsara"),                              # « sa » doit être un mot entier
])
def test_nom_de_recherche(reglages, nom, attendu):
    assert modeles.nom_de_recherche(nom, reglages.formes_juridiques) == attendu


MODELE = modeles.Modele(
    intention="propriete", ordre=1, titre="Qui possède {nom} ?",
    termes=['{nom}', "(actionnaire OR \"détenu par\")"],
    exclure_sites=["{site_entite}", "exemple-pub.fr", "{annuaires}"],
    privilegier_sites=["lesechos.fr", "https://www.lemonde.fr/"],
    sites_par_secteur={"58.1": ["livreshebdo.fr"], "media": ["acrimed.org"]})


def test_requete_generale_exclut_le_site_de_l_entite():
    r = modeles.requetes(MODELE, "Eyrolles", "https://www.eyrolles.com/")
    assert r["generale"] == ('"Eyrolles" (actionnaire OR "détenu par") '
                             "-site:eyrolles.com -site:exemple-pub.fr")


def test_requete_sans_site_connu():
    r = modeles.requetes(MODELE, "Eyrolles")
    assert r["generale"].endswith("-site:exemple-pub.fr") and "-site: " not in r["generale"] + " "


def test_requete_sources_choisies():
    r = modeles.requetes(MODELE, "Eyrolles")
    assert r["sources_choisies"].endswith("(site:lesechos.fr OR site:lemonde.fr)")


def test_lien_encode_la_requete():
    m = Moteur("x", "X", "https://moteur.example/?q={requete}")
    url = m.lien('"Groupe Eyrolles" détenu & co')
    assert url.startswith("https://moteur.example/?q=")
    assert urllib.parse.parse_qs(urllib.parse.urlsplit(url).query)["q"] == ['"Groupe Eyrolles" détenu & co']


def test_mode_lien_ne_cherche_pas():
    with pytest.raises(NonDisponible):
        Moteur("x", "X", "https://moteur.example/?q={requete}").chercher("eyrolles")


def test_repli_complet(reglages):
    r = modeles.repli(reglages, "GROUPE EYROLLES SA")
    assert r["nom"] == "GROUPE EYROLLES"
    premiere = r["intentions"][0]
    assert premiere["titre"] == "Qui possède GROUPE EYROLLES ?"
    assert [q["type"] for q in premiere["requetes"]] == ["generale", "sources_choisies", "simplifiee"]
    assert [l["moteur"] for l in premiere["requetes"][0]["liens"]] == ["brave", "qwant", "mojeek"]
    simple = premiere["requetes"][2]
    assert [l["moteur"] for l in simple["liens"]] == ["duckduckgo"]
    # DuckDuckGo : ni OR ni parenthèses (essai du 18/12/2026)
    assert " OR " not in simple["texte"] and "(" not in simple["texte"]
    assert simple["texte"].startswith('"EYROLLES" actionnaire -site:')
    # aucun site privilégié militant : des faits, pas de jugement
    for i in r["intentions"]:
        for q in i["requetes"]:
            assert "greenpeace" not in q["texte"]


@pytest.mark.parametrize("nom, attendu", [
    ("GROUPE EYROLLES", "EYROLLES"),
    ("EDITIONS DU SEUIL", "SEUIL"),
    ("LES EDITIONS DE L'OLIVIER", "L'OLIVIER"),
    ("SOCIETE DU FIGARO", "FIGARO"),
    ("Le Monde", None),
    ("Groupe", None),
    ("GROUPE M6", None),   # trop court pour être cherché seul
])
def test_nom_court(reglages, nom, attendu):
    assert modeles.nom_court(nom, reglages.mots_generiques) == attendu


def test_nom_complet_et_court_dans_la_requete():
    r = modeles.requetes(MODELE, "GROUPE EYROLLES", court="EYROLLES")
    assert r["generale"].startswith('("GROUPE EYROLLES" OR "EYROLLES") (actionnaire')


def test_annuaires_exclus():
    r = modeles.requetes(MODELE, "Eyrolles", annuaires=["societe.com", "pappers.fr"])
    assert r["generale"].endswith("-site:exemple-pub.fr -site:societe.com -site:pappers.fr")
    assert "societe.com" not in r["sources_choisies"]


def test_sites_selon_le_secteur():
    edition = modeles.requetes(MODELE, "Eyrolles", secteurs=["58.11Z"])["sources_choisies"]
    assert edition.endswith("(site:livreshebdo.fr OR site:lesechos.fr OR site:lemonde.fr)")
    media = modeles.requetes(MODELE, "BFM TV", secteurs=["media"])["sources_choisies"]
    assert "acrimed.org" in media and "livreshebdo" not in media
    autre = modeles.requetes(MODELE, "Danone", secteurs=["10.51A"])["sources_choisies"]
    assert autre.endswith("(site:lesechos.fr OR site:lemonde.fr)")


def test_secteurs_de_l_entite():
    assert modeles.secteurs_de({"genre": "organisation",
                                "attributs": {"sirene": {"activite": "58.11Z"}}}) == ["58.11Z"]
    assert modeles.secteurs_de({"genre": "media"}) == ["media"]
    assert modeles.secteurs_de({"genre": "personne"}) == []


def test_operateurs_inconnus_refuses():
    with pytest.raises(ValueError):
        Moteur("x", "X", "https://x/?q={requete}", operateurs="magiques")


def test_requete_simple_sans_nom_court():
    m = modeles.Modele(intention="x", ordre=1, titre="", termes=[], exclure_sites=["a.fr"],
                       privilegier_sites=[], mot_simple="usine")
    assert modeles.requete_simple(m, "Le Monde") == '"Le Monde" usine -site:a.fr'


def test_seulement_une_intention(reglages):
    r = modeles.repli(reglages, "Lactalis", seulement={"controverses"})
    (i,) = r["intentions"]
    assert i["titre"] == "Que reproche-t-on à Lactalis ?"
    assert "boycott" in i["requetes"][0]["texte"]


def test_brave_sans_reponse_d_ia(reglages):
    brave = next(m for m in reglages.moteurs if m.id == "brave")
    assert brave.lien("x").endswith("&summary=0")


def test_qwant_en_premier_pour_les_reproches(reglages):
    r = modeles.repli(reglages, "Lactalis", seulement={"controverses"})
    assert [l["moteur"] for l in r["intentions"][0]["requetes"][0]["liens"]] == ["qwant", "brave", "mojeek"]
