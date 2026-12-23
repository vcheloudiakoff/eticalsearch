"""Reproches établis par des institutions publiques : RappelConso, CNIL,
Autorité de la concurrence (données fabriquées, structures réelles)."""

import csv
import gzip
import io
import json
import tarfile
from datetime import date

import pytest

from eticalsearch.imports import cnil, concurrence, fusion, rappelconso as rc
from eticalsearch.imports.__main__ import rapport_reproches
from eticalsearch.imports.rattachement import Societes
from eticalsearch.modele import Entite, Source

BASE = {"nom": "n", "producteur": "p", "url": "u", "licence": "Licence-Ouverte-2.0",
        "licence_url": "l", "attribution": "a", "date_extraction": "2026-12-23",
        "url_telechargement": "https://exemple.invalid/", "url_export": "https://exemple.invalid/export"}
CONFIG_RC = {**BASE, "marques_ignorees": ["sans marque", "neutre", "/"]}


def societe(siren, nom, creation="1990-01-01"):
    return Entite(id=f"organisation:siren-{siren}", nom=nom, genre="organisation",
                  identifiants={"siren": siren}, attributs={"sirene": {"date_creation": creation}},
                  sources=["sirene"])


SOCIETES = [societe("111111111", "LAITERIE EXEMPLE"), societe("222222222", "EXEMPLE MEDIA SAS"),
            societe("333333333", "FREE"), societe("444444444", "FREE"),
            societe("555555555", "BOULES DU SUD"),
            societe("666666666", "BOULES DU SUD", creation="2020-05-01")]   # homonyme créé après 2017


# --- RappelConso ------------------------------------------------------------------

def rappel(numero, marque, codes=(), **champs):
    r = {"id": numero[-4:], "numero_fiche": numero, "numero_version": 1,
         "date_publication": "2026-12-23T10:51:40+00:00",
         "nature_juridique_rappel": "volontaire (sans arrêté préfectoral)",
         "categorie_produit": "alimentation", "sous_categorie_produit": "lait et produits laitiers",
         "marque_produit": marque, "libelle": "yaourt nature",
         "identification_produits": [f"{c}$lot 12$date limite de consommation$2026-12-30$" for c in codes]
         or ["$lot 12$$$"],
         "motif_rappel": "présence de listeria monocytogenes.",
         "risques_encourus": "listeria monocytogenes (agent responsable de la listériose)|autre risque",
         "lien_vers_la_fiche_rappel": f"https://rappel.conso.gouv.fr/fiche-rappel/{numero[-4:]}/interne"}
    r.update(champs)
    return r


RAPPELS = [
    rappel("2026-12-0001", "exemple", ["3017620422003", "1234567890128"]),
    rappel("2026-12-0002", "sans marque", ["3017620422003"]),
    rappel("2026-12-0003", "inconnue au bataillon"),
    rappel("sr/00001/26", "exemple", numero_version=0, nature_juridique_rappel=None,
           lien_vers_la_fiche_rappel="https://rappel.conso.gouv.fr/fiche-rappel/50131/rapex",
           motif_rappel="x " * 400),
    rappel("2026-12-0004", "/"),
]


@pytest.fixture
def rc_lu(tmp_path):
    dossier = tmp_path / "rappelconso" / "2026-12-23"
    dossier.mkdir(parents=True)
    with gzip.open(dossier / rc.FICHIER, "wt", encoding="utf-8") as f:
        for r in RAPPELS:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    chemin, config = rc.telecharger_source({**CONFIG_RC, "date_extraction": None}, tmp_path,
                                           aujourd_hui=date(2026, 12, 25))
    assert config["date_extraction"] == "2026-12-23"   # export de moins de 7 jours repris
    return rc.normaliser_source(chemin, config, "2026-12-23T00:00:00+00:00")


ENTITES_RC = {e.id: e for e in [
    Entite(id="marque:exemple", nom="Exemple", genre="marque"),
    Entite(id="produit:ean-03017620422003", nom="Yaourt", genre="produit",
           identifiants={"ean": "03017620422003"}),
    *SOCIETES]}


def test_rappelconso_codes_barres():
    assert rc.codes_barres(RAPPELS[0]) == ["3017620422003", "1234567890128"]
    assert rc.codes_barres(rappel("x", "m")) == []


def test_rappelconso_rattachement(rc_lu):
    r = rc.relier(rc_lu, ENTITES_RC, CONFIG_RC)
    par_id = {f.id: f for f in r["faits"]}
    # produit trouvé par son code-barres (zéro de tête ignoré), marque par son identifiant
    assert set(par_id) == {"rappelconso:2026-12-0001:produit:ean-03017620422003",
                           "rappelconso:2026-12-0001:marque:exemple",
                           "rappelconso:2026-12-0002:produit:ean-03017620422003",
                           "rappelconso:sr/00001/26:marque:exemple"}
    k = r["compte"]
    assert k["rappels"] == 5 and k["rappels_rattaches"] == 3 and k["sans_marque"] == 2
    f = par_id["rappelconso:2026-12-0001:produit:ean-03017620422003"]
    assert (f.theme, f.nature, f.date, f.source) == ("sanitaire", "rappel_produit", "2026-12-23", "rappelconso")
    assert f.url == "https://rappel.conso.gouv.fr/fiche-rappel/0001/interne"
    assert f.texte == (
        "Rappel de produit publié sur RappelConso le 23 décembre 2026 (fiche 2026-12-0001) : "
        "« yaourt nature », marque « exemple », code-barres 3017620422003. "
        "Catégorie : alimentation / lait et produits laitiers. Motif : Présence de listeria monocytogenes. "
        "Risques : Listeria monocytogenes (agent responsable de la listériose) ; autre risque. "
        "Rappel volontaire (sans arrêté préfectoral).")
    europe = par_id["rappelconso:sr/00001/26:marque:exemple"].texte
    assert europe.startswith("Alerte européenne (Safety Gate) relayée par RappelConso le 23 décembre 2026")
    assert "…" in europe and len(europe) < 900


def test_rappelconso_marque_vers_societe_seulement_si_relue(rc_lu):
    sans = rc.relier(rc_lu, ENTITES_RC, CONFIG_RC)
    assert not [f for f in sans["faits"] if f.entite.startswith("organisation:")]
    avec = rc.relier(rc_lu, ENTITES_RC, CONFIG_RC, {"exemple": ["organisation:siren-111111111"]})
    soc = [f for f in avec["faits"] if f.entite == "organisation:siren-111111111"]
    assert len(soc) == 2 and soc[0].references == [{"libelle": "exemple", "entites": ["organisation:siren-111111111"]}]
    with pytest.raises(ValueError):
        rc.relier(rc_lu, ENTITES_RC, CONFIG_RC, {"exemple": ["organisation:inconnue"]})


# --- CNIL ------------------------------------------------------------------------------

def deliberation(ident, numero, titre, dispositif, nature="Sanction", jour="2026-07-21", corps=""):
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<TEXTE_CNIL><META><META_COMMUN><ID>{ident}</ID><NATURE>DELIBERATION</NATURE></META_COMMUN>
<META_SPEC><META_CNIL><TITRE>Délibération {numero}</TITRE><TITREFULL>{titre}</TITREFULL>
<NUMERO>{numero}</NUMERO><NATURE_DELIB>{nature}</NATURE_DELIB><DATE_TEXTE>{jour}</DATE_TEXTE>
<DATE_PUBLI>{jour}</DATE_PUBLI></META_CNIL></META_SPEC></META>
<BLOC_TEXTUEL><CONTENU><p>La Commission nationale de l'informatique et des libertés, {corps}<br/>
PAR CES MOTIFS<br/>La formation restreinte de la CNIL, après en avoir délibéré, décide de :<br/>
{dispositif}</p></CONTENU></BLOC_TEXTUEL></TEXTE_CNIL>""".encode()


NOMME = deliberation(
    "CNILTEXT000000000001", "SAN-2026-009",
    "Délibération de la formation restreinte n°SAN-2026-009 du 21 juillet 2026 concernant la société LAITERIE EXEMPLE",
    "- prononcer à l’encontre de la société LAITERIE EXEMPLE une amende administrative d’un montant de "
    "cinq cent mille euros (500 000 €) au regard des manquements constitués aux articles 32 et 34 du RGPD ; "
    "- rendre publique sa délibération, qui ne permettra plus d’identifier nommément la société à l’issue "
    "d’une durée de deux ans à compter de sa publication.")
DEUX = deliberation(
    "CNILTEXT000000000002", "SAN-2026-015",
    "Délibération n° SAN-2026-015 du 22 octobre 2026 prononçant une sanction pécuniaire à l'encontre "
    "des sociétés FREE et EXEMPLE MEDIA SAS",
    "- prononcer à l’encontre de la société FREE une amende administrative d’un montant de "
    "27 000 000 (vingt-sept millions) d’euros ; - prononcer à l’encontre de la société EXEMPLE MEDIA SAS "
    "une amende administrative d’un montant d’un million (1 000 000) d’euros ;",
    jour="2026-10-22", corps="la société FREE, immatriculée au RCS de Paris sous le numéro 444 444 444 ;")
ANONYME = deliberation("CNILTEXT000000000003", "SAN-2023-024",
                       "Délibération n°SAN-2023-024 du 29 décembre 2023 concernant la société X",
                       "- prononcer à l’encontre de la société X une amende de 10 000 euros ;", jour="2023-12-29")
PERSONNE = deliberation("CNILTEXT000000000004", "SAN-2020-015",
                        "Délibération n° SAN-2020-015 du 7 décembre 2020 concernant Monsieur […]",
                        "- prononcer une amende de 3 000 euros ;", jour="2020-12-07")
EXPIREE = deliberation(
    "CNILTEXT000000000005", "SAN-2024-019",
    "Délibération n°SAN-2024-019 du 14 novembre 2024 concernant la société BOULES DU SUD",
    "• prononcer une amende administrative à l’encontre de la société BOULES DU SUD d’un montant de "
    "cinquante millions (50 000 000) d’euros ; • rendre publique sa délibération, qui n’identifiera plus "
    "nommément la société à l’expiration d’un délai de deux ans.", jour="2024-11-14")
AVIS = deliberation("CNILTEXT000000000006", "2026-100", "Délibération portant avis sur un projet de décret",
                    "émet un avis favorable.", nature="Avis")


def archive(chemin, fichiers: dict[str, bytes]):
    with tarfile.open(chemin, "w:gz") as tar:
        for nom, contenu in fichiers.items():
            info = tarfile.TarInfo(nom)
            info.size = len(contenu)
            tar.addfile(info, io.BytesIO(contenu))
    return chemin


@pytest.fixture
def cnil_lu(tmp_path):
    complete = archive(tmp_path / "Freemium_cnil_global_20261108-140000.tar.gz", {
        "cnil/global/CNIL/TEXT/1.xml": NOMME.replace(b"cinq cent mille euros (500 000", b"cent (100"),
        "cnil/global/CNIL/TEXT/3.xml": ANONYME, "cnil/global/CNIL/TEXT/4.xml": PERSONNE,
        "cnil/global/CNIL/TEXT/5.xml": EXPIREE, "cnil/global/CNIL/TEXT/6.xml": AVIS,
        "cnil/global/CNIL/TEXT/7.xml": deliberation("CNILTEXT000000000007", "SAN-2026-099",
                                                    "concernant la société LAITERIE EXEMPLE", "amende de 1 000 €"),
    })
    # archive quotidienne : délibération 1 corrigée, 2 ajoutée, 7 supprimée
    jour = archive(tmp_path / "CNIL_20261117-212708.tar.gz", {
        "20261117/CNIL/TEXT/1.xml": NOMME, "20261117/CNIL/TEXT/2.xml": DEUX,
        "20261117/liste_suppression_cnil.dat": b"cnil/global/CNIL/TEXT/00/00/CNILTEXT000000000007.xml\n"})
    return cnil.normaliser_source([complete, jour], BASE, "2026-12-23T00:00:00+00:00")


def test_cnil_archives_de_l_index():
    page = ('<a href="CNIL_20261020-212708.tar.gz">x</a> <a href="Freemium_cnil_global_20261108-140000.tar.gz">'
            '<a href="CNIL_20261117-212708.tar.gz"> <a href="CNIL_20261119-214726.tar.gz">')
    assert cnil.archives(page) == ["Freemium_cnil_global_20261108-140000.tar.gz",
                                   "CNIL_20261117-212708.tar.gz", "CNIL_20261119-214726.tar.gz"]


def test_cnil_lecture(cnil_lu):
    assert [s["numero"] for s in cnil_lu["sanctions"]] == [
        "SAN-2020-015", "SAN-2023-024", "SAN-2024-019", "SAN-2026-009", "SAN-2026-015"]


@pytest.mark.parametrize("titre, noms", [
    ("Délibération n° SAN-2025-010 concernant la société LES PUBLICATIONS EXEMPLE", ["LES PUBLICATIONS EXEMPLE"]),
    ("à l'encontre des sociétés FNAC DIRECT et FNAC DARTY PARTICIPATIONS ET SERVICES",
     ["FNAC DIRECT", "FNAC DARTY PARTICIPATIONS ET SERVICES"]),
    ("concernant la société x", None), ("concernant la société […]", None), ("concernant les sociétés X et Y", None),
    ("relative à l’injonction prononcée à l’encontre de la société X par la délibération n° 2021-024", None),
    ("concernant la commune de x", None), ("concernant Madame x, députée de x", None),
])
def test_cnil_societes_du_titre(titre, noms):
    assert cnil.societes_du_titre(titre) == noms


def test_cnil_rattachement(cnil_lu):
    r = cnil.relier(cnil_lu, Societes(SOCIETES), aujourd_hui=date(2026, 12, 23))
    k = r["compte"]
    assert k["sanctions"] == 5 and k["anonymes_ou_hors_societes"] == 2
    assert k["publication_nominative_expiree"] == 1 and k["faits"] == 3
    par_entite = {f.entite: f for f in r["faits"]}
    # FREE : deux sociétés de ce nom, départagées par le SIREN écrit dans la délibération
    assert set(par_entite) == {"organisation:siren-111111111", "organisation:siren-444444444",
                               "organisation:siren-222222222"}
    f = par_entite["organisation:siren-111111111"]
    assert (f.theme, f.nature, f.date, f.source) == ("juridique", "sanction_cnil", "2026-07-21", "cnil")
    assert f.url == "https://www.legifrance.gouv.fr/cnil/id/CNILTEXT000000000001"
    assert "Amende administrative : 500 000 €." in f.texte    # version corrigée de l'archive quotidienne
    assert f.texte.endswith("La CNIL a décidé de ne plus nommer la société après le 21 juillet 2028.")
    assert "27 000 000 €" in par_entite["organisation:siren-444444444"].texte
    assert "1 000 000 €" in par_entite["organisation:siren-222222222"].texte


def test_cnil_homonymes_sans_siren_non_rattaches(cnil_lu):
    sans_siren = dict(cnil_lu, sanctions=[dict(s, texte=s["texte"].replace("444 444 444", ""))
                                          for s in cnil_lu["sanctions"]])
    r = cnil.relier(sans_siren, Societes(SOCIETES), aujourd_hui=date(2026, 12, 23))
    assert "SAN-2026-015 : FREE (2 sociétés de ce nom)" in r["non_rattachees"]


# --- Autorité de la concurrence ---------------------------------------------------------

DECISIONS = [
    ("17-D-02", "relative à des pratiques mises en oeuvre dans le secteur des boules", "2017-02-10",
     "['Boules du Sud SAS']", "320000.0"),
    ("24-D-09", "relative à des pratiques dans le secteur du matériel électrique", "2024-10-29",
     "['Laiterie Exemple', 'Exemple Media']", "470000000.0"),
    ("26-DCC-235", "relative à la prise de contrôle", "2026-11-26", "['Laiterie Exemple']", ""),
    ("23-D-03", "relative à des pratiques", "2023-03-20", "['Free']", "25000.0"),
    ("22-D-02", "relative à des pratiques", "2022-01-13", "['Personne Inconnue']", "485350.0"),
    ("21-D-01", "relative à des pratiques", "2021-01-13", "['Laiterie Exemple']", ""),
]


@pytest.fixture
def adlc_lu(tmp_path):
    chemin = tmp_path / "concurrence" / "2026-12-23" / concurrence.FICHIER
    chemin.parent.mkdir(parents=True)
    with chemin.open("w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(["id_decision", "sous_titre", "date_decision_year", "date_decision_datetime",
                    "liste_secteurs", "entreprises_concernees", "url_site", "Montant sanction"])
        for i, objet, d, ent, montant in DECISIONS:
            w.writerow([i, objet, d[:4], d, "[]", ent, f"https://www.autoritedelaconcurrence.fr/fr/decision/{i}",
                        montant])
    chemin, config = concurrence.telecharger_source(BASE, tmp_path)
    return concurrence.normaliser_source(chemin, config, "2026-12-23T00:00:00+00:00")


def test_concurrence_une_seule_entreprise_rattachee(adlc_lu):
    r = concurrence.relier(adlc_lu, Societes(SOCIETES))
    k = r["compte"]
    assert k["decisions_avec_sanction"] == 4 and k["plusieurs_entreprises"] == 1
    assert k["faits"] == 1 and k["non_rattachees"] == 2
    assert r["non_rattachees"] == ["23-D-03 : Free (2 sociétés de ce nom)", "22-D-02 : Personne Inconnue"]
    f, = r["faits"]
    assert (f.entite, f.theme, f.nature, f.date) == (
        "organisation:siren-555555555", "juridique", "sanction_concurrence", "2017-02-10")
    assert f.texte == ("Décision n° 17-D-02 du 10 février 2017 de l'Autorité de la concurrence, relative à "
                       "des pratiques mises en oeuvre dans le secteur des boules : sanction pécuniaire de "
                       "320 000 €. Seule entreprise concernée selon les métadonnées publiées par l'Autorité : "
                       "« Boules du Sud SAS ».")
    assert f.url == "https://www.autoritedelaconcurrence.fr/fr/decision/17-D-02"


# --- fusion et rapport -------------------------------------------------------------------

def test_ajouter_reproches_et_rapport(rc_lu, cnil_lu, adlc_lu):
    src = Source(id="sirene", nom="s", producteur="p", url="u", licence="l", licence_url="l",
                 attribution="a", date_donnees="2026-12-01", date_consultation="c", version="v",
                 url_telechargement="u")
    f = {"sources": [src], "entites": list(ENTITES_RC.values()), "liens": [], "faits": [], "journal": []}
    relies = fusion.ajouter_reproches(f, {"rappelconso": rc_lu, "cnil": cnil_lu, "concurrence": adlc_lu},
                                      {}, {"rappelconso": CONFIG_RC}, aujourd_hui=date(2026, 12, 23))
    assert [s.id for s in f["sources"]] == ["sirene", "rappelconso", "cnil", "concurrence"]
    assert len(f["faits"]) == 4 + 3 + 1
    assert all(x.entite in ENTITES_RC for x in f["faits"])
    texte = "\n".join(rapport_reproches(relies))
    assert "RappelConso : 5 fiches lues, 3 rattachées" in texte
    assert "CNIL : 5 délibérations de sanction" in texte
    assert "Autorité de la concurrence : 4 décisions" in texte
    assert fusion.ajouter_reproches(f, {}, {}, {}) == {}
