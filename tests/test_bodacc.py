"""Import BODACC : mise en forme des annonces et rattachement aux sociétés.

Annonces fictives, reprenant les structures réelles de l'export
bodacc-datadila (champs JSON encodés en chaînes).
"""

import gzip
import json

import pytest

from eticalsearch.imports import bodacc

CONFIG = {"nom": "BODACC", "producteur": "DILA", "url": "u", "licence": "Licence-Ouverte-2.0",
          "licence_url": "l", "attribution": "a", "date_extraction": "2026-12-18"}


def personne(siren, nom="EDITIONS EXEMPLE SA", **extra):
    return {"typePersonne": "pm", "denomination": nom,
            "numeroImmatriculation": {"numeroIdentification": f"{siren[:3]} {siren[3:6]} {siren[6:]}",
                                      "codeRCS": "RCS", "nomGreffeImmat": "Paris"}, **extra}


def annonce(id, famille, famille_lib, sirens, **champs):
    a = {"id": id, "dateparution": "2024-06-02", "familleavis": famille,
         "familleavis_lib": famille_lib, "typeavis_lib": "Avis initial",
         "registre": [s for x in sirens for s in (x, f"{x[:3]} {x[3:6]} {x[6:]}")],
         "url_complete": f"https://www.bodacc.fr/pages/annonces-commerciales-detail/?q.id=id:{id}"}
    a.update({k: json.dumps(v) if isinstance(v, (dict, list)) else v for k, v in champs.items()})
    return a


MODIF_CAPITAL = annonce(
    "B1", "modification", "Modifications diverses", ["111222333"],
    listepersonnes={"personne": personne("111222333", capital={"montantCapital": "9141370", "devise": "EUR"})},
    modificationsgenerales={"descriptif": "modification survenue sur le capital (augmentation)"})

CREATION = annonce(
    "A2", "creation", "Créations", ["111222333"],
    listepersonnes={"personne": personne("111222333", capital={"montantCapital": "1", "devise": "EUR"},
                                         administration="Président : Exemple, Prénom")},
    acte={"creation": {"categorieCreation": "Immatriculation d'une personne morale"}})

SCISSION = annonce(
    "A3", "vente", "Ventes et cessions", ["111222333", "444555666"],
    listepersonnes={"personne": personne("444555666", nom="EXEMPLE 2")},
    acte={"vente": {"categorieVente": "Autre achat, apport, attribution"},
          "descriptif": "Projet de scission. SociÃ©tÃ© scindÃ©e : EDITIONS EXEMPLE SA, transmission Ã\xa0 la sociÃ©tÃ© bÃ©nÃ©ficiaire."},
    listeprecedentproprietaire={"personne": personne("111222333")})

RADIATION = annonce("C4", "radiation", "Radiations", ["111222333"],
                    radiationaurcs={"radiationPM": "O"})

PROCEDURE = annonce(
    "C5", "collective", "Procédures collectives", ["111222333"],
    jugement={"nature": "Jugement d'ouverture d'une procédure de sauvegarde", "date": "2024-05-30",
              "complementJugement": "Mandataire judiciaire : Me Exemple."})

PRENOM_EN_LISTE = annonce(
    "A6", "vente", "Ventes et cessions", ["111222333"],
    listeprecedentproprietaire={"personne": {"typePersonne": "pp", "nom": "Exemple",
                                             "prenom": ["Jean", "Paul"]}})


def test_modification_de_capital():
    t = bodacc.mettre_en_forme(MODIF_CAPITAL, "111222333")
    assert t == ("Modifications diverses. Modification survenue sur le capital (augmentation). "
                 "Capital : 9 141 370 EUR.")


def test_creation():
    t = bodacc.mettre_en_forme(CREATION, "111222333")
    assert "Capital : 1 EUR." in t and "Administration : Président : Exemple, Prénom." in t
    assert "Immatriculation d'une personne morale." in t


def test_annonce_concernant_une_autre_societe_le_dit():
    t = bodacc.mettre_en_forme(SCISSION, "111222333")
    assert "Concerne EXEMPLE 2 (SIREN 444555666)." in t
    assert "Précédent propriétaire : EDITIONS EXEMPLE SA (SIREN 111222333)." in t


def test_double_encodage_repare():
    t = bodacc.mettre_en_forme(SCISSION, "444555666")
    assert "Société scindée" in t and "transmission à la société bénéficiaire" in t
    assert "Ã" not in t


@pytest.mark.parametrize("brut, attendu", [
    ("ThÃ©nard", "Thénard"),
    ("lâ\x80\x99article", "l’article"),
    ("1â\x82¬", "1€"),
    ("château", "château"),          # un vrai « â » n'est pas touché
    ("déjà réparé", "déjà réparé"),
])
def test_reparer(brut, attendu):
    assert bodacc.reparer(brut) == attendu


def test_radiation_lisible():
    assert bodacc.mettre_en_forme(RADIATION, "111222333") == (
        "Radiations. Radiation de la société du registre du commerce et des sociétés.")


def test_procedure_collective():
    t = bodacc.mettre_en_forme(PROCEDURE, "111222333")
    assert "Jugement : Jugement d'ouverture d'une procédure de sauvegarde du 2024-05-30." in t
    assert "Mandataire judiciaire" in t


def test_prenom_en_liste():
    assert "Précédent propriétaire : Jean Paul Exemple." in bodacc.mettre_en_forme(PRENOM_EN_LISTE, "111222333")


def test_rattachement_aux_societes_connues(tmp_path):
    lot = tmp_path / "lot.jsonl.gz"
    with gzip.open(lot, "wt", encoding="utf-8") as f:
        for a in (MODIF_CAPITAL, CREATION, SCISSION):
            f.write(json.dumps(a) + "\n")
    connus = {"111222333": "organisation:siren-111222333", "444555666": "organisation:siren-444555666"}
    r = bodacc.normaliser_source([lot], connus, CONFIG, "2026-12-18T00:00:00+00:00")
    assert r["lues"] == 3
    # la scission cite deux sociétés connues : un fait pour chacune
    assert sorted(x.id for x in r["faits"]) == [
        "bodacc:A2:111222333", "bodacc:A3:111222333", "bodacc:A3:444555666", "bodacc:B1:111222333"]
    f = next(x for x in r["faits"] if x.id == "bodacc:B1:111222333")
    assert (f.entite, f.theme, f.nature, f.date, f.source) == (
        "organisation:siren-111222333", "juridique", "bodacc_modification", "2024-06-02", "bodacc")
    assert f.url.endswith("id:B1")
    # la scission cite l'autre société connue
    s = next(x for x in r["faits"] if x.id == "bodacc:A3:111222333")
    assert s.references == [{"libelle": "EXEMPLE 2", "entites": ["organisation:siren-444555666"]}]


def test_societe_inconnue_ignoree(tmp_path):
    lot = tmp_path / "lot.jsonl.gz"
    with gzip.open(lot, "wt", encoding="utf-8") as f:
        f.write(json.dumps(MODIF_CAPITAL) + "\n")
    r = bodacc.normaliser_source([lot], {"999999999": "x"}, CONFIG, "2026-12-18T00:00:00+00:00")
    assert r["faits"] == []
