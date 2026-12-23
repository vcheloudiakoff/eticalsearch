"""API (exige Elasticsearch ; ignoré sinon)."""

from datetime import date

import pytest
from fastapi.testclient import TestClient

from eticalsearch import index
from eticalsearch.api.app import creer_app

PREFIXE = "test-api-"


def E(id, nom, sources=("mdiplo",)):
    return {"id": id, "nom": nom, "genre": id.split(":")[0], "alias": [], "identifiants": {},
            "attributs": {}, "sources": list(sources)}


def L(i, de, vers, p):
    return {"id": f"l{i}", "de": de, "vers": vers, "nature": "capital", "part_min": p,
            "part_max": p, "qualificatif": "égal à", "valeur_brute": f"{p}%",
            "date": "2024-12-17", "source": "mdiplo", "ids_source": [str(i)]}


SOURCE = {"id": "mdiplo", "nom": "mdiplo", "producteur": "p", "url": "https://exemple.org",
          "licence": "ODC-By-1.0", "licence_url": "https://exemple.org/l", "attribution": "a",
          "date_donnees": "2024-12-17", "date_consultation": "2026-12-18T00:00:00+00:00",
          "version": "v", "url_telechargement": "https://exemple.org", "note": None}

DONNEES = {
    "entites": [E("media:bfm-tv", "BFM TV", ("mdiplo", "carte2025")),
                E("organisation:cma-cgm", "CMA CGM"), E("personne:rodolphe-saade", "Rodolphe Saadé"),
                E("personne:patrick-drahi", "Patrick Drahi")],
    "liens": [L(1, "personne:rodolphe-saade", "organisation:cma-cgm", 73),
              L(2, "organisation:cma-cgm", "media:bfm-tv", 100)],
    "faits": [{"id": "carte2025:46", "entite": "media:bfm-tv", "theme": "capital",
               "nature": "proprietaire_final", "date": "2026-02-24",
               "texte": "Patrick Drahi (Altice)", "source": "carte2025",
               "references": [{"libelle": "Patrick Drahi (Altice)",
                               "entites": ["personne:patrick-drahi"]}]}],
    "sources": [SOURCE, {**SOURCE, "id": "carte2025", "nom": "carte",
                         "date_donnees": "2026-02-24"}],
}


@pytest.fixture(scope="module")
def client():
    es = index.client()
    try:
        es.info()
    except Exception:
        pytest.skip("Elasticsearch injoignable")
    index.ecrire(es, DONNEES, PREFIXE)
    yield TestClient(creer_app(es, PREFIXE, aujourdhui=lambda: date(2026, 12, 18)))
    restes = list(es.indices.get(index=f"{PREFIXE}*").keys())
    if restes:
        es.indices.delete(index=",".join(restes))


def test_recherche(client):
    r = client.get("/api/recherche", params={"q": "bfmtv"})
    assert r.status_code == 200
    assert r.json()["resultats"][0]["id"] == "media:bfm-tv"


def test_recherche_sans_resultat_dit_ce_que_ca_ne_veut_pas_dire(client):
    d = client.get("/api/recherche", params={"q": "zzzzzzzz"}).json()
    assert d["resultats"] == [] and "ne veut pas dire" in d["message"]


def test_recherche_genre_inconnu(client):
    assert client.get("/api/recherche", params={"q": "x", "genre": "truc"}).status_code == 400


def test_fiche_bfm_desaccord_affiche(client):
    f = client.get("/api/entite/media:bfm-tv").json()
    (t,) = f["detention"]["tetes"]
    assert t["entite"]["nom"] == "Rodolphe Saadé"
    assert t["chemins"][0]["part"]["texte"] == "73 %"
    (c,) = f["comparaisons"]
    assert c["statut"] == "desaccord"
    assert [x["nom"] for x in c["nommes"]] == ["Patrick Drahi"]
    assert {s["id"] for s in f["sources"]} == {"mdiplo", "carte2025"}


def test_fiche_porte_le_repli(client):
    f = client.get("/api/entite/media:bfm-tv").json()
    assert f["repli"]["intentions"][0]["intention"] == "propriete"


def test_repli_api(client):
    r = client.get("/api/repli", params={"nom": "GROUPE EYROLLES SA"}).json()
    assert r["nom"] == "GROUPE EYROLLES" and len(r["intentions"]) == 6
    assert client.get("/api/repli").status_code == 422


def test_fiche_identifiant_encode(client):
    assert client.get("/api/entite/media%3Abfm-tv").status_code == 200


def test_fiche_inconnue(client):
    r = client.get("/api/entite/media:rien")
    assert r.status_code == 404 and r.json() == {"erreur": "entité inconnue"}


def test_sources(client):
    assert {s["id"] for s in client.get("/api/sources").json()} == {"mdiplo", "carte2025"}


def test_interface_et_politique_de_contenu(client):
    r = client.get("/")
    assert r.status_code == 200 and "Qui possède quoi" in r.text
    csp = r.headers["content-security-policy"]
    assert "default-src 'self'" in csp
    # Aucune ressource externe. Seules exceptions : des liens cliquables (pas
    # des chargements) vers les fiches officielles (annuaire, registre INPI).
    liens_autorises = ["https://annuaire-entreprises.data.gouv.fr/entreprise/",
                       "https://data.inpi.fr/entreprises/",
                       "https://github.com/vcheloudiakoff/eticalsearch"]  # code source (AGPL)
    for page in ("index.html", "fiche.html", "sources.html", "admin.html", "style.css", "app.js"):
        texte = client.get(f"/{page}").text
        for lien in liens_autorises:
            texte = texte.replace(lien, "")
        assert "http://" not in texte and "https://" not in texte, page


def test_rechargement_apres_import(client, monkeypatch):
    """Un nouvel import est vu par l'API sans redémarrage."""
    from eticalsearch.api.app import Donnees

    monkeypatch.setattr(Donnees, "VERIFIER_TOUTES_LES", 0)  # pas d'attente de 10 s
    es = index.client()
    index.ecrire(es, {**DONNEES, "liens": DONNEES["liens"][:1]}, PREFIXE)
    try:
        f = client.get("/api/entite/media:bfm-tv").json()
        assert f["detention"]["detenue"] is False
    finally:
        index.ecrire(es, DONNEES, PREFIXE)


def test_dossier_sujet_absent_de_l_index(client, monkeypatch):
    """Carrefour a un dossier : trouvé et consultable même si l'index l'ignore."""
    from eticalsearch.api.app import Donnees

    # relire l'index tout de suite : le test précédent vient de le réécrire
    monkeypatch.setattr(Donnees, "VERIFIER_TOUTES_LES", 0)
    r = client.get("/api/recherche", params={"q": "carrefour"}).json()["resultats"][0]
    assert r["id"] == "organisation:siren-652014051" and r["dossier"] is True
    f = client.get(f"/api/entite/{r['id']}").json()
    assert f["dossiers"][0]["id"] == "carrefour-israel" and f["dossiers"][0]["via"] is None
    bfm = client.get("/api/entite/media:bfm-tv").json()
    assert bfm["dossiers"] == []
    # l'accueil liste les dossiers en bref
    assert [d["sujet"]["id"] for d in client.get("/api/dossiers").json()] == [r["id"]]
    # recherche aussi chez la société détentrice, jamais sur une personne
    assert [r["nom"] for r in bfm["repli_detenteurs"]] == ["CMA CGM"]


def test_banc_d_essai_reserve_et_enregistre():
    from eticalsearch import admin
    es = index.client()
    try:
        es.info()
    except Exception:
        pytest.skip("Elasticsearch injoignable")
    prefixe = "test-banc-"
    index.ecrire(es, DONNEES, prefixe)
    try:
        app = TestClient(creer_app(es, prefixe, aujourdhui=lambda: date(2026, 12, 18),
                                   admin_empreinte=admin.empreinte("mdp banc")), base_url="https://testserver")
        assert app.get("/api/admin/banc").status_code == 401
        assert app.post("/api/admin/connexion", json={"mot_de_passe": "mdp banc"}).status_code == 200
        g = app.get("/api/admin/banc").json()
        assert len(g["entites"]) == 20
        deja = g["synthese"]["cases"]  # relevés dictés de config/banc.yaml
        r = app.post("/api/admin/banc", json={"entite": "nutella", "cellule": "generale:brave",
                                              "reponse": "oui", "site": "https://www.ferrero.fr/x"})
        assert r.status_code == 200 and r.json()["cellule"]["site"] == "ferrero.fr"
        assert app.post("/api/admin/banc", json={"entite": "nutella", "cellule": "inconnue",
                                                 "reponse": "oui"}).status_code == 404
        g = app.get("/api/admin/banc").json()
        assert g["synthese"]["cases"] == deja + (0 if any(
            c["id"] == "generale:brave" and c["reponse"] and c["reponse"].get("releve")
            for e in g["entites"] if e["id"] == "nutella" for c in e["cellules"]) else 1)
        assert "ferrero.fr : 1" in app.get("/api/admin/banc/resultats.md").text
    finally:
        restes = list(es.indices.get(index=f"{prefixe}*").keys())
        if restes:
            es.indices.delete(index=",".join(restes))
