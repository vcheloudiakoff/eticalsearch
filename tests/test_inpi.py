"""Registre national des entreprises : résumé, modèle, file, client.

Données inventées : aucune personne réelle.
"""

from datetime import datetime, timedelta, timezone

import pytest
import yaml

from eticalsearch.inpi import registre
from eticalsearch.inpi.client import Client, ErreurRegistre, Limiteur, QuotaDepasse
from eticalsearch.inpi.service import Registre
from pathlib import Path

REGLAGES = yaml.safe_load((Path(__file__).resolve().parents[1] / "config/inpi.yaml").read_text("utf-8"))


def personne(role, nom, prenoms, naissance="1970-05", actif=True, **plus):
    return {"roleEntreprise": role, "typeDePersonne": "INDIVIDU", "actif": actif,
            "individu": {"descriptionPersonne": {"nom": nom, "prenoms": prenoms,
                                                 "dateDeNaissance": naissance},
                         "adresseDomicile": {"commune": "VILLE-SECRETE", "voie": "rue cachée"}},
            **plus}


def fiche(siren="123456789", pouvoirs=(), unique=False, unique_dirigeant=False, observations=()):
    return {
        "siren": siren, "updatedAt": "2026-09-27T17:05:51+02:00",
        "formality": {"formeJuridique": "5710", "content": {"personneMorale": {
            "identite": {"entreprise": {"siren": siren, "denomination": "HOLDING TEST",
                                        "formeJuridique": "5710"},
                         "description": {"montantCapital": 1000.0, "deviseCapital": "EUR",
                                         "indicateurAssocieUnique": unique,
                                         "indicateurAssocieUniqueDirigeant": unique_dirigeant}},
            "composition": {"pouvoirs": list(pouvoirs)},
            "observations": {"rcs": list(observations)},
            "adresseEntreprise": {"adresse": {"commune": "VILLE-SIEGE"}},
        }}},
    }


DOCUMENTS = {
    "actes": [
        {"id": "a1", "dateDepot": "2026-05-20", "confidentiality": "Public", "deleted": False,
         "typeRdd": [{"typeActe": "Rapport du commissaire aux apports"},
                     {"typeActe": "Décision(s) de l'associé unique",
                      "decision": "Augmentation du capital social"}]},
        # même dépôt enregistré deux fois : une seule ligne
        {"id": "a2", "dateDepot": "2026-05-20", "confidentiality": "Public", "deleted": False,
         "typeRdd": [{"typeActe": "Rapport du commissaire aux apports"},
                     {"typeActe": "Décision(s) de l'associé unique",
                      "decision": "Augmentation du capital social"}]},
        {"id": "a3", "dateDepot": "2025-01-01", "confidentiality": "Confidentiel", "deleted": False,
         "typeRdd": [{"typeActe": "Statuts"}]},
    ],
    "bilans": [{"id": "b1", "dateCloture": "2024-12-31", "dateDepot": "2025-07-01",
                "typeBilan": "K", "confidentiality": "Public", "deleted": False}],
    "bilansSaisis": [],
}


# --- résumé -------------------------------------------------------------------

def test_resume_sans_donnees_personnelles_superflues():
    r = registre.resumer("123456789", fiche(pouvoirs=[personne("73", "DUPONT", ["JEAN-MARC", "LOUIS"])]),
                         DOCUMENTS, REGLAGES)
    texte = repr(r)
    for interdit in ("1970", "VILLE-SECRETE", "rue cachée", "VILLE-SIEGE", "LOUIS", "dateDeNaissance"):
        assert interdit not in texte
    (d,) = r["dirigeants"]
    assert (d["prenom"], d["nom"], d["role"]) == ("Jean-Marc", "Dupont", "73")


def test_empreinte_distingue_les_homonymes_par_la_naissance():
    a = registre.resumer("1", fiche(pouvoirs=[personne("73", "Dupont", ["Jean"], "1970-05")]), {}, REGLAGES)
    b = registre.resumer("2", fiche(pouvoirs=[personne("65", "DUPONT", ["JEAN"], "1970-05")]), {}, REGLAGES)
    c = registre.resumer("3", fiche(pouvoirs=[personne("65", "Dupont", ["Jean"], "1981-02")]), {}, REGLAGES)
    ea, eb, ec = (x["dirigeants"][0]["empreinte"] for x in (a, b, c))
    assert ea == eb != ec


def test_dirigeant_inactif_ignore():
    r = registre.resumer("1", fiche(pouvoirs=[personne("73", "A", ["B"], actif=False)]), {}, REGLAGES)
    assert r["dirigeants"] == []


def test_actes_dedoublonnes_et_confidentiels_exclus():
    r = registre.resumer("1", fiche(), DOCUMENTS, REGLAGES)
    assert [a["id"] for a in r["actes"]] == ["a1"]
    assert r["bilans"][0]["type"] == "K"


def test_observations_sensibles_exclues():
    obs = [{"dateAjout": "2020-01-02", "etatObs": "Ajout", "texte": "Apport partiel d'actif à la société X"},
           {"dateAjout": "2021-01-02", "etatObs": "Ajout",
            "texte": "Jugement prononçant une INTERDICTION DE GÉRER à l'encontre de M. Y"},
           {"etatObs": "Ajout", "texte": "Sans date"}]
    r = registre.resumer("1", fiche(observations=obs), {}, REGLAGES)
    assert [o["texte"] for o in r["observations"]] == ["Apport partiel d'actif à la société X"]
    assert r["observations_exclues"] == 1


# --- modèle --------------------------------------------------------------------

def modele(**kw):
    r = registre.resumer("123456789", fiche(**kw), DOCUMENTS, REGLAGES)
    r["consulte_le"] = "2026-12-18T10:00:00+00:00"
    return registre.vers_modele(r, REGLAGES)


def test_associe_unique_seul_dirigeant_detient_100():
    m = modele(pouvoirs=[personne("73", "Dupont", ["Jean"])], unique=True, unique_dirigeant=True)
    (l,) = m["liens"]
    assert l.vers == "organisation:siren-123456789" and l.de.startswith("personne:rne-jean-dupont-")
    assert (l.part_min, l.part_max, l.source, l.date) == (100.0, 100.0, "inpi", "2026-09-27")
    assert l.qualificatif == "associé unique et seul dirigeant déclaré"


def test_associe_unique_parmi_plusieurs_dirigeants_reste_un_fait():
    m = modele(pouvoirs=[personne("73", "Dupont", ["Jean"]), personne("65", "Durand", ["Anne"])],
               unique=True, unique_dirigeant=True)
    assert m["liens"] == []
    (f,) = [f for f in m["faits"] if f.nature == "rne_associe_unique"]
    assert "sans que le registre précise lequel" in f.texte


def test_associe_unique_societe_dirigeante():
    pouvoir = {"roleEntreprise": "73", "typeDePersonne": "ENTREPRISE", "actif": True,
               "entreprise": {"denomination": "MERE SAS", "siren": "987654321"}}
    m = modele(pouvoirs=[pouvoir], unique=True, unique_dirigeant=True)
    (l,) = m["liens"]
    assert l.de == "organisation:siren-987654321"


def test_pas_d_associe_unique_pas_de_lien():
    m = modele(pouvoirs=[personne("73", "Dupont", ["Jean"])])
    assert m["liens"] == []


def test_roles_non_verifies_affiches_avec_leur_code():
    m = modele(pouvoirs=[personne("73", "Dupont", ["Jean"]), personne("51", "Durand", ["Anne"])])
    (f,) = [f for f in m["faits"] if f.nature == "rne_dirigeants"]
    assert f.texte == ("Dirigeants déclarés au registre : Jean Dupont (Président) ; "
                       "Anne Durand (rôle de code 51).")
    roles = [f for f in m["faits"] if f.nature == "rne_role"]
    assert {f.entite.split("-")[1] for f in roles} == {"jean", "anne"}


def test_actes_et_comptes_en_faits_dates():
    m = modele()
    (a,) = [f for f in m["faits"] if f.nature == "rne_acte"]
    assert a.date == "2026-05-20"
    assert a.texte == ("Acte déposé au greffe : Rapport du commissaire aux apports ; "
                       "Décision(s) de l'associé unique (augmentation du capital social).")
    assert a.url == "https://data.inpi.fr/entreprises/123456789"
    (b,) = [f for f in m["faits"] if f.nature == "rne_comptes"]
    assert b.texte == "Comptes de l'exercice clos le 31/12/2024 déposés (comptes consolidés)."


# --- client ----------------------------------------------------------------------

def test_limiteur_espace_les_appels():
    t = [0.0]
    dormis = []
    lim = Limiteur(10, horloge=lambda: t[0], dormir=lambda s: (dormis.append(s), t.__setitem__(0, t[0] + s)))
    for _ in range(3):
        lim.attendre()
    assert dormis == [6.0, 6.0]


def test_client_sans_identifiants(monkeypatch):
    monkeypatch.delenv("INPI_UTILISATEUR", raising=False)
    monkeypatch.delenv("INPI_MOT_DE_PASSE", raising=False)
    assert Client.depuis_environnement("https://x", 10) is None


# --- file (Elasticsearch requis) -------------------------------------------------------

class FauxClient:
    def __init__(self, reponses):
        self.reponses, self.appels = reponses, []

    def fiche(self, siren):
        self.appels.append(("fiche", siren))
        r = self.reponses[siren]
        if isinstance(r, Exception):
            raise r
        return r

    def documents(self, siren):
        self.appels.append(("documents", siren))
        return DOCUMENTS


@pytest.fixture
def es():
    from eticalsearch import index
    es = index.client()
    try:
        es.info()
    except Exception:
        pytest.skip("Elasticsearch injoignable")
    yield es
    if es.indices.exists(index="test-inpi-registre"):
        es.indices.delete(index="test-inpi-registre")


def test_file_consulte_garde_et_ne_redemande_pas(es):
    h = [datetime(2026, 12, 18, tzinfo=timezone.utc)]
    client = FauxClient({"123456789": fiche(pouvoirs=[personne("73", "Dupont", ["Jean"])])})
    reg = Registre(es, "test-inpi-", client, REGLAGES, horloge=lambda: h[0])
    reg._demarrer = lambda: None  # pas de fil : traitement à la main
    assert reg.demander("123456789")["etat"] == "en_attente"
    assert reg.demander("123456789")["position"] == 1  # pas de doublon
    assert reg.traiter_un() == "123456789"
    assert reg.etat("123456789")["etat"] == "fait"
    assert reg.demander("123456789")["etat"] == "fait"  # mémoire partagée
    assert len(client.appels) == 2
    (resume,) = reg.tout()
    assert resume["dirigeants"][0]["nom"] == "Dupont"
    h[0] += timedelta(days=91)  # trop ancien : redemandé
    assert reg.demander("123456789")["etat"] == "en_attente"


def test_file_inconnu_erreur_quota(es):
    h = [datetime(2026, 12, 18, tzinfo=timezone.utc)]
    client = FauxClient({"111111111": ErreurRegistre(404, "x"), "222222222": ErreurRegistre(500, "x"),
                         "333333333": QuotaDepasse(429, "x")})
    reg = Registre(es, "test-inpi-", client, REGLAGES, horloge=lambda: h[0])
    reg._demarrer = lambda: None
    for s in ("111111111", "222222222", "333333333"):
        reg.demander(s)
    reg.traiter_un(), reg.traiter_un(), reg.traiter_un()
    assert reg.etat("111111111")["etat"] == "inconnu"
    assert reg.etat("222222222")["etat"] == "erreur"
    e = reg.etat("333333333")
    assert e["etat"] == "en_attente" and "pause_jusqua" in e  # remis en tête de file
    h[0] += timedelta(hours=7)
    assert reg.demander("222222222")["etat"] == "en_attente"  # erreur : réessayée plus tard


def test_sans_client_indisponible(es):
    reg = Registre(es, "test-inpi-", None, REGLAGES)
    assert reg.demander("123456789")["etat"] == "indisponible"


# --- API (Elasticsearch requis) ---------------------------------------------------------

def test_api_fiche_puis_registre(es):
    import time
    from fastapi.testclient import TestClient
    from eticalsearch import index
    from eticalsearch.api.app import creer_app

    prefixe = "test-inpi-"
    societe = {"id": "organisation:siren-123456789", "nom": "Holding Test", "genre": "organisation",
               "alias": [], "identifiants": {"siren": "123456789"},
               "attributs": {"sirene": {"siren": "123456789"}}, "sources": ["sirene"]}
    index.ecrire(es, {"entites": [societe], "liens": [], "faits": [], "sources": []}, prefixe)
    try:
        client = FauxClient({"123456789": fiche(pouvoirs=[personne("73", "Dupont", ["Jean"])],
                                                unique=True, unique_dirigeant=True)})
        app = TestClient(creer_app(es, prefixe, client_inpi=client))
        f = app.get("/api/entite/organisation:siren-123456789").json()
        assert f["registre"]["etat"] == "a_demander" and not f["detention"]["detenue"]
        assert app.post("/api/registre/999999999").status_code == 404  # hors de la base
        assert app.post("/api/registre/12345").status_code == 400
        app.post("/api/registre/123456789")
        for _ in range(50):
            if app.get("/api/registre/123456789").json()["etat"] == "fait":
                break
            time.sleep(0.1)
        time.sleep(0.05)
        f = app.get("/api/entite/organisation:siren-123456789").json()
        assert f["registre"]["etat"] == "fait"
        (t,) = f["detention"]["tetes"]
        assert t["entite"]["nom"] == "Jean Dupont" and t["chemins"][0]["part"]["texte"] == "100 %"
        assert f["entite"]["nom"] == "Holding Test"  # le nom de l'import est gardé
        assert "inpi" in [s["id"] for s in f["sources"]]
        assert any(x["nature"] == "rne_acte" for x in f["faits"]["propres"])
        # la personne a sa fiche, avec son rôle
        p = app.get(f"/api/entite/{t['entite']['id']}").json()
        assert p["faits"]["propres"][0]["texte"].startswith("Président de HOLDING TEST")
        assert [m["vers"]["nom"] for m in p["detient"]] == ["Holding Test"]
    finally:
        restes = list(es.indices.get(index=f"{prefixe}*").keys())
        if restes:
            es.indices.delete(index=",".join(restes))
