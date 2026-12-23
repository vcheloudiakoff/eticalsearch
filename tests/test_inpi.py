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


def test_actes_du_guichet_unique():
    docs = {"actes": [
        {"id": "g1", "dateDepot": "2026-05-12", "confidentiality": "Public", "deleted": False,
         "typeDocument": "PJ_163", "libelle": "Le rapport du commissaire aux apports"},
        {"id": "g2", "dateDepot": "2026-05-12", "confidentiality": "Public", "deleted": False,
         "typeDocument": "PJ_02", "libelle": "Copie des statuts mis à jour"},
        {"id": "g3", "dateDepot": "2026-05-12", "confidentiality": "Public", "deleted": False}]}
    r = registre.resumer("1", fiche(), docs, REGLAGES)
    assert [(a["id"], [t["type"] for t in a["types"]]) for a in r["actes"]] == [
        ("g1", ["Le rapport du commissaire aux apports"]), ("g2", ["Copie des statuts mis à jour"]),
        ("g3", [])]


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


def test_commissaires_aux_comptes_ne_comptent_pas_comme_dirigeants():
    societe = lambda role, nom, siren: {"roleEntreprise": role, "typeDePersonne": "ENTREPRISE", "actif": True,
                                        "entreprise": {"denomination": nom, "siren": siren}}
    m = modele(pouvoirs=[societe("73", "MERE SA", "987654321"), societe("71", "AUDIT A", "111111111"),
                         societe("72", "AUDIT B", "222222222")], unique=True, unique_dirigeant=True)
    (l,) = m["liens"]
    assert l.de == "organisation:siren-987654321"
    (f,) = [f for f in m["faits"] if f.nature == "rne_dirigeants"]
    assert f.texte == ("Dirigeants déclarés au registre : MERE SA (Président). Contrôle des comptes : "
                       "AUDIT A (commissaire aux comptes titulaire) ; AUDIT B (commissaire aux comptes suppléant).")


def test_pas_d_associe_unique_pas_de_lien():
    m = modele(pouvoirs=[personne("73", "Dupont", ["Jean"])])
    assert m["liens"] == []


def test_roles_non_verifies_affiches_avec_leur_code():
    m = modele(pouvoirs=[personne("73", "Dupont", ["Jean"]), personne("28", "Durand", ["Anne"])])
    (f,) = [f for f in m["faits"] if f.nature == "rne_dirigeants"]
    assert f.texte == ("Dirigeants déclarés au registre : Jean Dupont (Président) ; "
                       "Anne Durand (rôle de code 28).")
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


class MemoireFaite:
    def __init__(self, etat=None):
        self.etat = etat

    def charger(self):
        return self.etat

    def sauver(self, etat):
        self.etat = etat


def horloge_fausse(depart=1_800_000_000.0):
    t, dormis = [depart], []
    return t, dormis, (lambda: t[0]), (lambda s: (dormis.append(s), t.__setitem__(0, t[0] + s)))


def test_compteur_jamais_plus_de_dix_par_minute_glissante():
    t, dormis, h, d = horloge_fausse()
    lim = Limiteur(10, horloge=h, dormir=d)
    lim.intervalle = 0.0  # même sans espacement, la fenêtre d'une minute tient
    lim._prochain = 0.0
    for _ in range(10):
        lim.attendre()
    assert dormis == [] and lim.etat()["derniere_minute"] == 10
    lim.attendre()  # la 11e attend que la première sorte de la minute
    assert dormis == [60.0] and lim.etat()["aujourd_hui"] == 11


def test_compteur_survit_au_redemarrage():
    t, dormis, h, d = horloge_fausse()
    memoire = MemoireFaite()
    lim = Limiteur(10, horloge=h, dormir=d, memoire=memoire)
    for _ in range(3):
        lim.attendre()
    lim.noter_refus()
    t[0] += 1
    neuf = Limiteur(10, horloge=h, dormir=d, memoire=memoire)  # serveur redémarré
    assert neuf.etat() | {"jour": None} == {"derniere_minute": 3, "max_par_minute": 10, "aujourd_hui": 3,
                                            "refus_aujourd_hui": 1, "jour": None}
    dormis.clear()
    neuf.attendre()  # l'espacement depuis la dernière requête est respecté
    assert dormis == [5.0]
    t[0] += 86400  # le lendemain, le compte du jour repart de zéro
    assert neuf.etat()["aujourd_hui"] == 0 and neuf.etat()["derniere_minute"] == 0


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

    def pdf_bilan(self, identifiant):
        self.appels.append(("bilan", identifiant))
        return pdf_minimal(["Comptes annuels. Bilan actif et passif."])

    def pdf_acte(self, identifiant):
        self.appels.append(("acte", identifiant))
        return pdf_minimal([
            "Par decisions de l'associe unique en date du 12 mai 2026, apport en nature de",
            "trois mille neuf cent quinze (3.915) actions de la societe Groupe Test SA",
            "(775 662 604 RCS Paris). Groupe Test SA (775 662 604 RCS Paris). Son capital",
            "s'eleve a 1.832.220 euros, divise en 63.180 actions ordinaires.",
        ] * 3)


def pdf_minimal(lignes: list[str]) -> bytes:
    """Un PDF d'une page avec du texte (Helvetica, ASCII)."""
    flux = "BT /F1 9 Tf 40 800 Td 12 TL " + " ".join(
        "(" + l.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)") + ") '" for l in lignes) + " ET"
    objets = [
        "<< /Type /Catalog /Pages 2 0 R >>",
        "<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>",
        "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
        f"<< /Length {len(flux)} >>\nstream\n{flux}\nendstream",
    ]
    sortie, positions = "%PDF-1.4\n", []
    for i, o in enumerate(objets, 1):
        positions.append(len(sortie))
        sortie += f"{i} 0 obj\n{o}\nendobj\n"
    xref = len(sortie)
    sortie += f"xref\n0 {len(objets) + 1}\n0000000000 65535 f \n" + "".join(
        f"{p:010d} 00000 n \n" for p in positions)
    sortie += f"trailer\n<< /Size {len(objets) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n"
    return sortie.encode("latin-1")


@pytest.fixture
def es():
    from eticalsearch import index
    es = index.client()
    try:
        es.info()
    except Exception:
        pytest.skip("Elasticsearch injoignable")
    effacer_registre(es)
    yield es
    effacer_registre(es)


def effacer_registre(es):
    """Index du registre, de la liste d'attente et du compteur des tests."""
    restes = list(es.indices.get(index="test-inpi-registre*").keys())
    if restes:
        es.indices.delete(index=",".join(restes))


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
    assert [a[0] for a in client.appels] == ["fiche", "documents", "acte", "bilan"]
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


# --- nombres en lettres -----------------------------------------------------------------

@pytest.mark.parametrize("lettres, valeur", [
    ("trois mille neuf cent quinze", 3915),
    ("trois mille cent cinquante-neuf", 3159),
    ("quatre millions huit cent soixante-seize mille sept cent dix-neuf", 4876719),
    ("neuf millions cent quarante et un mille trois cent soixante- dix", 9141370),
    ("quatre-vingt-dix-neuf", 99), ("quatre-vingts", 80), ("deux cents", 200), ("un", 1),
    ("soixante et onze", 71), ("mille", 1000),
])
def test_nombres_en_lettres(lettres, valeur):
    from eticalsearch.inpi.nombres import en_chiffres
    assert en_chiffres(lettres) == valeur


def test_nombres_divers():
    from eticalsearch.inpi.nombres import en_chiffres, entier, queue_en_lettres
    assert en_chiffres("trois actions") is None
    assert queue_en_lettres("l'apport en nature de trois mille neuf cent quinze") == "trois mille neuf cent quinze"
    assert (entier("3.915"), entier("63 180"), entier("4.876.719"), entier("12")) == (3915, 63180, 4876719, 12)


# --- règle d'apport (texte des pages) ------------------------------------------------------

def test_apport_lettres_et_chiffres_differents():
    from eticalsearch.inpi.actes import apports
    pages = ["relative à l'apport en nature de trois mille cent cinquante-neuf (3.915) actions "
             "de la société Groupe Test, nous avons établi le présent rapport. La société Groupe "
             "Test SA, société anonyme au capital de 1.832.220 euros, immatriculée au registre du "
             "commerce et des sociétés sous le numéro 775 662 604 RCS Paris. Son capital s'élève "
             "à 1.832.220 euros, divisé en 63.180 actions ordinaires. L'apport représente 6 % du "
             "capital de Groupe Test SA."]
    (c,) = apports(pages, "985385574")
    assert (c["siren"], c["nombre"], c["nombre_lettres"], c["total"], c["pourcent_ecrit"]) == \
        ("775662604", 3915, 3159, 63180, 6.0)


def test_apport_de_ses_propres_titres_ignore():
    from eticalsearch.inpi.actes import apports
    pages = ["apport de cent (100) actions de la société Holding Test (123 456 789 RCS Paris)."]
    assert apports(pages, "123456789") == []


def test_total_d_une_autre_societe_non_retenu():
    from eticalsearch.inpi.actes import apports
    pages = ["apport de cent (100) actions de la société Cible SA (775 662 604 RCS Paris) "
             "évaluées à un montant de cent euros. " + "x " * 120 +
             "Le capital social est fixé à 9.141.370 euros, divisé en 9.141.370 actions."]
    (c,) = apports(pages, "985385574")
    assert c["total"] is None


def test_acte_scanne_signale():
    from eticalsearch.inpi import actes
    r = actes.lire(pdf_minimal([]), "1")
    assert r["scanne"] and r["constats"] == []


def test_actes_a_lire_par_priorite():
    from eticalsearch.inpi.actes import a_lire
    liste = [{"id": "s", "date_depot": "2026-01-01", "types": [{"type": "Statuts mis à jour"}]},
             {"id": "p", "date_depot": "2026-02-01", "types": [{"type": "Procès-verbal d'AGO"}]},
             {"id": "r", "date_depot": "2020-01-01", "types": [{"type": "Rapport du commissaire aux apports"}]},
             {"id": "s2", "date_depot": "2025-01-01", "types": [{"type": "Statuts mis à jour"}]}]
    assert [a["id"] for a in a_lire(liste, 3)] == ["r", "s", "s2"]


# --- apports dans le modèle -------------------------------------------------------------------

def constat(nombre, lettres, date=None, total=63180, page=1):
    return {"regle": "apport_titres", "page": page, "siren": "775662604", "nom": "Groupe Test",
            "titres": "actions", "date_operation": date, "nombre": nombre, "nombre_lettres": lettres,
            "lettres": "…", "total": total, "pourcent_ecrit": None}


def resume_avec(lectures):
    return {"siren": "985385574", "denomination": "HOLDING TEST", "mis_a_jour": "2026-09-27",
            "consulte_le": "2026-12-18T10:00:00+00:00", "dirigeants": [], "lectures": lectures}


def test_apport_donne_un_lien_au_moins():
    lect = [{"acte": "a", "date_depot": "2026-05-20", "types": ["Statuts mis à jour"],
             "constats": [constat(3159, 3159, "14 mai 2024", total=None),
                          constat(3915, 3915, "12 mai 2026", total=None)]},
            {"acte": "b", "date_depot": "2026-05-20", "types": ["Rapport du commissaire aux apports"],
             "constats": [constat(3915, 3915)]}]
    m = registre.vers_modele(resume_avec(lect), REGLAGES)
    (l,) = m["liens"]
    assert (l.de, l.vers, l.part_min, l.part_max) == (
        "organisation:siren-985385574", "organisation:siren-775662604", 6.2, 100.0)
    assert l.qualificatif == "au moins" and l.ids_source == ["a", "b"]
    f = next(f for f in m["faits"] if f.entite == "organisation:siren-985385574" and f.nature == "rne_apport")
    assert "apport de 3\u202f915 actions le 12 mai 2026" in f.texte
    assert "au moins 7\u202f074, soit 11,2 %" in f.texte
    # le fait est aussi sur la société détenue
    assert any(f.entite == "organisation:siren-775662604" for f in m["faits"])


def test_apport_ecart_lettres_chiffres_borne_basse():
    lect = [{"acte": "b", "date_depot": "2026-05-20", "types": ["Rapport du commissaire aux apports"],
             "constats": [constat(3915, 3159)]}]
    m = registre.vers_modele(resume_avec(lect), REGLAGES)
    (l,) = m["liens"]
    assert l.part_min == 5.0  # 3 159 / 63 180 : on ne choisit pas
    f = next(f for f in m["faits"] if f.nature == "rne_apport")
    assert "Nombre en lettres et en chiffres différents" in f.texte


def test_apport_sans_total_part_non_chiffree():
    lect = [{"acte": "a", "date_depot": "2026-05-20", "types": ["Statuts"],
             "constats": [constat(100, 100, total=None)]}]
    (l,) = registre.vers_modele(resume_avec(lect), REGLAGES)["liens"]
    assert (l.nature, l.part_min, l.qualificatif) == ("participation", None, "au moins 100 actions")


# --- remontée de la chaîne -----------------------------------------------------

from eticalsearch.inpi import pistes


def societe_dirigeante(role, siren, nom="MERE SAS"):
    return {"roleEntreprise": role, "typeDePersonne": "ENTREPRISE", "actif": True,
            "entreprise": {"siren": siren, "denomination": nom}}


def test_mots_distinctifs():
    assert pistes.mots_distinctifs("GROUPE EYROLLES SA") == ["eyrolles"]
    assert pistes.mots_distinctifs("FAMILLE EYROLLES HOLDING (F.E.H)") == ["eyrolles"]
    assert pistes.mots_distinctifs("Éditions Gallimard") == ["gallimard"]
    assert pistes.mots_distinctifs("HOLDING SAS") == []
    assert pistes.requete_homonymes("SAS DE FRANCE", ["64.20Z"]) is None


def test_pistes_dirigeantes_et_mentions_sans_commissaires():
    r = registre.resumer("123456789", fiche(
        pouvoirs=[societe_dirigeante("73", "111222333"), societe_dirigeante("71", "444555666", "CAC")],
        observations=[{"dateAjout": "2018-08-31", "texte": "Apport partiel d'actif consenti par la société MERE 775 662 604 RCS Paris"},
                      {"dateAjout": "2018-08-31", "texte": "Transfert du siège, ancien RCS 999 888 777"}]),
        DOCUMENTS, REGLAGES)
    assert [(p["siren"], p["nom"], p["motif"]) for p in pistes.pistes_registre(r, REGLAGES)] == [
        ("111222333", "MERE SAS", pistes.DIRIGEANTE), ("775662604", None, pistes.CITEE)]


def test_remontee_en_file_de_fond_apres_les_visiteurs(es):
    h = [datetime(2026, 12, 18, tzinfo=timezone.utc)]
    client = FauxClient({
        "123456789": fiche(pouvoirs=[societe_dirigeante("73", "111222333")]),
        "111222333": fiche("111222333", pouvoirs=[societe_dirigeante("73", "444555666")]),
        "444555666": fiche("444555666", pouvoirs=[societe_dirigeante("73", "777888999")]),
        "555555555": fiche("555555555"),
    })
    reg = Registre(es, "test-inpi-", client, {**REGLAGES, "actes_lus_max": 0}, horloge=lambda: h[0])
    reg._demarrer = lambda: None
    reg.demander("123456789")
    assert reg.traiter_un() == "123456789"
    assert reg.etat("123456789")["remontee"] == 1  # la société mère attend
    reg.demander("555555555")                    # un visiteur passe devant
    assert reg.traiter_un() == "555555555"
    assert reg.traiter_un() == "111222333"       # piste de niveau 1
    assert reg.traiter_un() == "444555666"       # piste de niveau 2
    assert reg.traiter_un() is None              # profondeur 2 : on s'arrête
    assert reg.etat("123456789")["remontee"] == 0
    assert reg.etat("777888999")["etat"] == "a_demander"


def test_piste_ouverte_par_un_visiteur_passe_devant(es):
    client = FauxClient({"123456789": fiche(pouvoirs=[societe_dirigeante("73", "111222333")]),
                         "111222333": fiche("111222333"), "222222222": fiche("222222222")})
    reg = Registre(es, "test-inpi-", client, {**REGLAGES, "actes_lus_max": 0})
    reg._demarrer = lambda: None
    reg.demander("123456789"), reg.traiter_un()
    reg.demander("222222222")
    assert reg.demander("111222333")["position"] == 2
    assert list(reg._fond) == []


def test_deroule_visible_pas_a_pas(es):
    client = FauxClient({
        "123456789": fiche(pouvoirs=[societe_dirigeante("73", "111222333", "MERE SAS")], unique=True,
                           unique_dirigeant=True),
        "111222333": fiche("111222333"),
    })
    reg = Registre(es, "test-inpi-", client, {**REGLAGES, "actes_lus_max": 0, "comptes_lus_max": 0})
    reg._demarrer = lambda: None
    reg.demander("123456789")
    (racine,) = reg.etat("123456789")["suivi"]
    assert racine["motif"] == "société ouverte" and racine["etat"] == "en_attente"
    reg.traiter_un()
    suivi = reg.etat("123456789")["suivi"]
    assert [(p["siren"], p["etat"]) for p in suivi] == [("123456789", "fait"), ("111222333", "en_attente")]
    assert suivi[0]["constat"] == "détenue à 100\u00a0% par MERE SAS" and suivi[0]["lien"]
    assert suivi[1]["motif"] == pistes.DIRIGEANTE and suivi[1]["nom"] == "MERE SAS"
    reg.traiter_un()
    piste = reg.etat("123456789")["suivi"][1]
    assert piste["etat"] == "fait" and piste["etape"] is None
    assert piste["constat"] == "détient 100\u00a0% de HOLDING TEST"


# --- accès au registre : liste d'attente, plafond, administrateur (22/12/2026) ---------

def registre_test(es, client, **reglages):
    reg = Registre(es, "test-inpi-", client, {**REGLAGES, "actes_lus_max": 0, "comptes_lus_max": 0, **reglages})
    reg._demarrer = lambda: None  # pas de fil : traitement à la main
    return reg


class ClientCompte(FauxClient):
    """Faux client avec un vrai limiteur, réglé à `aujourd_hui` requêtes du jour."""

    def __init__(self, reponses, aujourd_hui=0):
        super().__init__(reponses)
        t = datetime(2026, 12, 22, 12, tzinfo=timezone.utc).timestamp()
        self.limiteur = Limiteur(10, horloge=lambda: t, dormir=lambda s: None)
        self.limiteur.aujourd_hui = aujourd_hui


def test_liste_pleine_refus_clair(es):
    client = FauxClient({s: fiche(s) for s in ("111111111", "222222222", "333333333")})
    reg = registre_test(es, client, liste_max=2)
    reg.demander("111111111"), reg.demander("222222222")
    e = reg.demander("333333333")
    assert e["refus"] == "liste_pleine" and e["etat"] == "a_demander"
    assert e["liste"] == {"demandes": 2, "pistes": 0, "nuit": 0, "max": 2}
    assert [x["siren"] for x in reg.liste()] == ["111111111", "222222222"]
    assert "refus" not in reg.demander("111111111")  # déjà en liste : compte une demande


def test_demandes_comptees_sans_doublon(es):
    reg = registre_test(es, FauxClient({"111111111": fiche("111111111")}))
    assert reg.demander("111111111")["demandes"] == 1
    assert reg.demander("111111111")["demandes"] == 2
    assert reg.etat("111111111")["position"] == 1
    assert len(reg.liste()) == 1


def test_liste_survit_au_redemarrage(es):
    client = FauxClient({s: fiche(s) for s in ("111111111", "222222222")})
    avant = registre_test(es, client)
    avant.demander("111111111"), avant.demander("111111111"), avant.demander("222222222")
    apres = registre_test(es, client)  # serveur redémarré : rien en mémoire
    e = apres.etat("111111111")
    assert (e["etat"], e["position"], e["demandes"]) == ("en_attente", 1, 2)
    assert apres.etat("222222222")["position"] == 2
    assert apres.traiter_un() == "111111111"
    encore = registre_test(es, client)  # une société traitée sort de la liste gardée
    assert [x["siren"] for x in encore.liste()] == ["222222222"]


def test_plafond_du_jour_bloque_la_liste_pas_l_administrateur(es):
    client = ClientCompte({s: fiche(s) for s in ("111111111", "222222222")}, aujourd_hui=9)
    reg = registre_test(es, client, requetes_par_jour=10)  # 9 + 2 requêtes > 10
    reg.demander("111111111")
    assert reg.traiter_un() is None and client.appels == []
    e = reg.etat("111111111")
    assert e["bloque"] == "plafond" and e["plafond_jour"] == {"max": 10, "atteint": True}
    assert reg.consulter_maintenant("222222222")["position"] == 1  # passe devant
    assert reg.traiter_un() == "222222222"
    assert reg.traiter_un() is None  # la demande du visiteur attend demain


def test_pause_de_l_administrateur_gardee(es):
    client = FauxClient({s: fiche(s) for s in ("111111111", "222222222")})
    reg = registre_test(es, client)
    reg.demander("111111111")
    reg.suspendre(True)
    assert reg.traiter_un() is None and reg.etat("111111111")["bloque"] == "suspendu"
    assert registre_test(es, client).etat("111111111")["suspendu"]  # survit au redémarrage
    reg.consulter_maintenant("222222222")
    assert reg.traiter_un() == "222222222"  # ses consultations passent
    reg.suspendre(False)
    assert reg.traiter_un() == "111111111"


def test_administrateur_redemande_une_societe_recente_et_retire(es):
    client = FauxClient({s: fiche(s) for s in ("111111111", "222222222")})
    reg = registre_test(es, client)
    reg.demander("111111111"), reg.traiter_un()
    assert reg.demander("111111111")["etat"] == "fait"  # visiteur : pas de nouvel appel
    assert reg.consulter_maintenant("111111111")["etat"] == "en_attente"  # administrateur : si
    reg.demander("222222222")
    assert reg.retirer("222222222") and not reg.retirer("222222222")
    assert [x["siren"] for x in registre_test(es, client).liste()] == ["111111111"]


@pytest.fixture
def api_inpi(es):
    """API sur une base d'une société, faux registre, administration ouverte."""
    from fastapi.testclient import TestClient
    from eticalsearch import admin, index
    from eticalsearch.api.app import creer_app

    prefixe = "test-inpi-"
    societe = {"id": "organisation:siren-123456789", "nom": "Holding Test", "genre": "organisation",
               "alias": [], "identifiants": {"siren": "123456789"},
               "attributs": {"sirene": {"siren": "123456789"}}, "sources": ["sirene"]}
    index.ecrire(es, {"entites": [societe], "liens": [], "faits": [], "sources": []}, prefixe)
    client = FauxClient({"123456789": fiche()})
    app = creer_app(es, prefixe, client_inpi=client, admin_empreinte=admin.empreinte("mot de passe admin"))
    try:
        yield TestClient(app, base_url="https://testserver"), client
    finally:
        restes = list(es.indices.get(index=f"{prefixe}*").keys())
        if restes:
            es.indices.delete(index=",".join(restes))


def test_ouvrir_une_fiche_n_interroge_pas_le_registre(api_inpi):
    import time
    app, client = api_inpi
    f = app.get("/api/entite/organisation:siren-123456789").json()
    assert f["registre"]["etat"] == "a_demander"
    app.get("/api/registre/123456789")
    time.sleep(0.3)
    assert client.appels == []


def test_administration_reservee(api_inpi):
    import time
    app, client = api_inpi
    assert app.get("/api/admin/session").json() == {"ouverte": True, "connecte": False}
    assert app.get("/api/admin/registre").status_code == 401
    assert app.post("/api/admin/registre/123456789").status_code == 401
    assert app.post("/api/admin/pause", json={"suspendu": True}).status_code == 401
    assert app.post("/api/admin/connexion", json={"mot_de_passe": "faux"}).status_code == 401
    assert app.post("/api/admin/connexion", json={"mot_de_passe": "mot de passe admin"},
                    headers={"Origin": "https://ailleurs.example"}).status_code == 403
    r = app.post("/api/admin/connexion", json={"mot_de_passe": "mot de passe admin"})
    assert r.status_code == 200
    cookie = r.headers["set-cookie"].lower()
    assert "httponly" in cookie and "secure" in cookie and "samesite=strict" in cookie
    assert app.get("/api/admin/session").json()["connecte"]
    assert app.post("/api/admin/registre/123456789",
                    headers={"Origin": "https://ailleurs.example"}).status_code == 403
    assert client.appels == []
    assert app.post("/api/admin/registre/123456789").json()["etat"] in ("en_attente", "en_cours")
    for _ in range(50):
        if app.get("/api/registre/123456789").json()["etat"] == "fait":
            break
        time.sleep(0.1)
    assert client.appels[0] == ("fiche", "123456789")
    assert app.get("/api/admin/registre").json()["liste"] == []
    # hors de la base : permis à l'administrateur si la clé du SIREN est valide
    assert app.post("/api/admin/registre/334806502").status_code == 200
    assert app.post("/api/admin/registre/999999999").status_code == 404
    assert app.post("/api/registre/334806502").status_code == 404  # pas aux visiteurs
    app.post("/api/admin/deconnexion")
    assert app.get("/api/admin/registre").status_code == 401


def test_administration_fermee_sans_empreinte(es):
    from fastapi.testclient import TestClient
    from eticalsearch.api.app import creer_app
    app = TestClient(creer_app(es, "test-inpi-", client_inpi=FauxClient({}), admin_empreinte=""),
                     base_url="https://testserver")
    assert app.get("/api/admin/session").json() == {"ouverte": False, "connecte": False}
    assert app.post("/api/admin/connexion", json={"mot_de_passe": ""}).status_code == 404
    assert app.get("/api/admin/registre").status_code == 404


class ClientCompteAppels(FauxClient):
    """Chaque appel passe par un vrai limiteur, dont l'horloge avance quand il attend."""

    def __init__(self, reponses, aujourd_hui=0):
        super().__init__(reponses)
        t = [datetime(2026, 12, 22, 12, tzinfo=timezone.utc).timestamp()]
        self.limiteur = Limiteur(10, horloge=lambda: t[0], dormir=lambda s: t.__setitem__(0, t[0] + s))
        self.limiteur.aujourd_hui = aujourd_hui

    def fiche(self, siren):
        self.limiteur.attendre()
        return super().fiche(siren)

    def documents(self, siren):
        self.limiteur.attendre()
        return super().documents(siren)


def test_prevision_et_historique(es):
    client = ClientCompteAppels({s: fiche(s) for s in ("111111111", "222222222", "333333333")})
    reg = registre_test(es, client, requetes_par_jour=5)  # 2 requêtes par société (sans acte)
    for s in ("111111111", "222222222", "333333333"):
        reg.demander(s)
    t = reg.tableau()
    assert [l["prevu"] for l in t["liste"]] == ["aujourdhui", "aujourdhui", "apres_plafond"]
    assert t["totaux"] == {"societes": 3, "requetes_max": 6, "aujourdhui": 2,
                           "fin_estimee": t["totaux"]["fin_estimee"]} and t["totaux"]["fin_estimee"]
    assert t["liste"][0]["debut_estime"] < t["liste"][1]["debut_estime"]
    assert reg.traiter_un() == "111111111"
    (x,) = reg.historique.dernieres()
    assert (x["siren"], x["priorite"], x["etat"], x["requetes"]) == ("111111111", "demande", "fait", 2)
    reg.suspendre(True)
    assert {l["prevu"] for l in reg.tableau()["liste"]} == {"bloque"}


def test_societes_a_reconsulter(es):
    h = [datetime(2026, 12, 22, tzinfo=timezone.utc)]
    reg = Registre(es, "test-inpi-", FauxClient({"111111111": fiche("111111111")}),
                   {**REGLAGES, "actes_lus_max": 0, "redemander_apres_jours": 90, "bientot_jours": 15},
                   horloge=lambda: h[0])
    reg._demarrer = lambda: None
    reg.demander("111111111"), reg.traiter_un()
    assert reg.echeances() == []
    h[0] += timedelta(days=80)  # échéance dans 10 jours : signalée
    (e,) = reg.echeances()
    assert e["siren"] == "111111111" and not e["depasse"] and not e["en_liste"]
    h[0] += timedelta(days=11)
    assert reg.echeances()[0]["depasse"]
    reg.consulter_maintenant("111111111")
    assert reg.echeances()[0]["en_liste"]


class ClientComptes(FauxClient):
    def pdf_bilan(self, identifiant):
        self.appels.append(("bilan", identifiant))
        return pdf_minimal([
            "ANNEXE. La societe est incluse dans le perimetre de consolidation de la societe",
            "CARREFOUR, societe consolidante, 652 014 051 RCS Evry. Comptes consolides disponibles.",
        ] * 4)


def test_mesure_lit_les_comptes_sans_remonter(es):
    client = ClientComptes({"123456789": fiche(pouvoirs=[societe_dirigeante("73", "111222333")])})
    reg = registre_test(es, client)
    assert reg.lancer_mesure([{"siren": "123456789", "nom": "Holding Test"}]) == {"ajoutees": 1, "deja": 0}
    assert reg.lancer_mesure([{"siren": "123456789"}]) == {"ajoutees": 0, "deja": 1}
    assert reg.etat("123456789")["priorite"] == "admin"
    assert registre_test(es, client).liste()[0]["siren"] == "123456789"  # gardée au redémarrage
    assert reg.traiter_un() == "123456789"
    assert ("bilan", "b1") in client.appels
    assert reg.liste() == []  # pas de remontée : la société dirigeante n'est pas suivie
    ligne = reg.mesures.toutes()["123456789"]
    assert ligne["etat"] == "fait" and ligne["actes"]["confidentiels"] == 1
    (lu,) = ligne["comptes"]["lus"]
    assert lu["type"] == "K" and lu["siren_consolidante"] == ["652014051"]
    assert [(r["nom"], r["siren"]) for r in lu["meres"]] == [("carrefour", "652014051")]
    assert reg.historique.dernieres()[0]["mesure"] is True


def test_mesure_comptes_seulement(es):
    client = ClientComptes({"123456789": fiche()})
    reg = registre_test(es, client)
    reg.lancer_mesure([{"siren": "123456789"}])
    reg.traiter_un()
    avant = reg.lire("123456789")["resume"]["lectures"]
    actes_avant = reg.mesures.toutes()["123456789"]["actes"]
    client.appels.clear()
    reg.actes_mesure = False
    reg.lancer_mesure([{"siren": "123456789"}])
    reg.traiter_un()
    assert not [a for a in client.appels if a[0] == "acte"]  # aucun acte retéléchargé
    assert ("bilan", "b1") in client.appels
    assert reg.lire("123456789")["resume"]["lectures"] == avant
    ligne = reg.mesures.toutes()["123456789"]
    assert ligne["actes"] == actes_avant  # chiffres des actes gardés


def test_erreur_inattendue_n_arrete_pas_le_fil(es):
    client = FauxClient({"222222222": fiche("222222222")})  # 111111111 inconnu : KeyError
    reg = Registre(es, "test-inpi-", client, {**REGLAGES, "actes_lus_max": 0})
    reg.demander("111111111"), reg.demander("222222222")
    import time
    for _ in range(50):
        if reg.etat("222222222")["etat"] == "fait":
            break
        time.sleep(0.1)
    assert reg.etat("222222222")["etat"] == "fait"
    assert {x["siren"]: x["etat"] for x in reg.historique.dernieres()}["111111111"] == "erreur"


def test_api_mesure(api_inpi):
    app, client = api_inpi
    assert app.get("/api/admin/mesure").status_code == 401
    app.post("/api/admin/connexion", json={"mot_de_passe": "mot de passe admin"})
    d = app.get("/api/admin/mesure").json()
    assert len(d["lignes"]) == 30 and {l["etat"] for l in d["lignes"]} == {"a_faire"}
    assert d["cout_max"] == 30 * (2 + 2) and not d["remontee"] and d["actes"] is False  # comptes seulement
    r = app.get("/api/admin/mesure/rapport.md")
    assert r.status_code == 200 and r.text.startswith("# Mesure du ")
    assert client.appels == []


def test_api_mesure_ne_relance_que_les_restantes(api_inpi, es):
    from eticalsearch.inpi import mesure as inpi_mesure
    from eticalsearch.inpi.service import MemoireMesures
    app, _ = api_inpi
    ech = inpi_mesure.charger(Path(__file__).resolve().parents[1] / "config")["echantillon"]
    mesures = MemoireMesures(es, "test-inpi-")
    for e in ech[:-1]:
        mesures.ecrire({"siren": e["siren"], "etat": "fait"})
    mesures.ecrire({"siren": ech[-1]["siren"], "etat": "erreur"})
    app.post("/api/admin/connexion", json={"mot_de_passe": "mot de passe admin"})
    assert app.post("/api/admin/mesure").json()["ajoutees"] == 1  # seulement celle en erreur


def test_prevision_d_une_mesure(es):
    reg = registre_test(es, ClientComptes({"123456789": fiche()}))
    reg.actes_mesure, reg.comptes_mesure = False, 2
    reg.lancer_mesure([{"siren": "123456789"}])
    (l,) = reg.tableau()["liste"]
    assert l["mesure"] and l["remonter"] is False and l["requetes_max"] == 4  # fiche, documents, 2 comptes



class ClientMere(FauxClient):
    """Les comptes de 123456789 nomment sa mère : SIREN écrit, ou nom seul."""

    def __init__(self, reponses, texte):
        super().__init__(reponses)
        self.texte = texte

    def pdf_bilan(self, identifiant):
        self.appels.append(("bilan", identifiant))
        return pdf_minimal(self.texte * 3)


def test_mere_des_comptes_devient_piste_et_lien(es):
    client = ClientMere({"123456789": fiche(), "652014051": fiche("652014051")},
                        ["Annexe. La societe est incluse dans les comptes consolides de la societe",
                         "Carrefour SA, 652 014 051 RCS Evry. Comptes consolides disponibles au siege."])
    reg = registre_test(es, client, comptes_lus_max=1)
    reg.consulter_maintenant("123456789")
    assert reg.traiter_un() == "123456789"
    assert ("bilan", "b1") in client.appels
    suivi = {p["siren"]: p for p in reg.etat("123456789")["suivi"]}
    assert suivi["652014051"]["motif"] == pistes.MERE and suivi["652014051"]["etat"] == "en_attente"
    m = registre.vers_modele(reg.lire("123456789")["resume"], REGLAGES)
    (lien,) = [l for l in m["liens"] if l.de == "organisation:siren-652014051"]
    assert lien.nature == "controle" and lien.vers == "organisation:siren-123456789"
    (f,) = [f for f in m["faits"] if f.nature == "rne_comptes_mere"]
    assert "incluse dans les comptes consolides de CARREFOUR SA (SIREN 652014051)" in f.texte.replace("é", "e")
    # consultée à son tour : le lien est prouvé par les comptes de la filiale
    assert reg.traiter_un() == "652014051"
    suivi = {p["siren"]: p for p in reg.etat("123456789")["suivi"]}
    assert suivi["652014051"]["lien"] is True


def test_mere_etrangere_fin_de_chaine():
    resume = {"siren": "123456789", "denomination": "ACTION FRANCE", "consulte_le": "2026-12-23T00:00:00Z", "comptes_lus": [
        {"date_cloture": "2025-12-31", "meres": [{"genre": "consolidante", "nom": "action holding bv",
                                                  "siren": None, "siren_nom": None, "part_min": None,
                                                  "ensemble": "grand", "page": 12}]}]}
    m = registre.vers_modele({**resume, "dirigeants": [], "observations": [], "bilans": [], "actes": []}, REGLAGES)
    assert m["liens"] == []
    (f,) = [f for f in m["faits"] if f.nature == "rne_comptes_mere"]
    assert "ACTION HOLDING BV" in f.texte and "droit étranger" in f.texte and "31/12/2025" in f.texte
    assert pistes.pistes_registre(resume, REGLAGES) == []


# --- file de nuit (23/12/2026) ---------------------------------------------------------

from eticalsearch.inpi import nuit as inpi_nuit
from eticalsearch.modele import Entite, Lien

PARIS = inpi_nuit.fuseau("Europe/Paris")


def test_plage_de_nuit_heure_de_paris():
    hiver = datetime(2026, 12, 23, 0, 30, tzinfo=timezone.utc)  # 1 h 30 à Paris
    p = inpi_nuit.plage(hiver, "01:00", "06:00", PARIS)
    assert p["en_plage"] and p["fin"].astimezone(timezone.utc).hour == 5
    midi = inpi_nuit.plage(datetime(2026, 12, 23, 11, tzinfo=timezone.utc), "01:00", "06:00", PARIS)
    assert not midi["en_plage"] and midi["debut"].isoformat() == "2026-12-24T01:00:00+01:00"
    ete = inpi_nuit.plage(datetime(2026, 7, 1, 23, 30, tzinfo=timezone.utc), "01:00", "06:00", PARIS)
    assert ete["en_plage"]  # 1 h 30 à Paris l'été, 23 h 30 UTC la veille
    minuit = inpi_nuit.plage(datetime(2026, 12, 23, 22, 30, tzinfo=timezone.utc), "23:00", "05:00", PARIS)
    assert minuit["en_plage"] and minuit["fin"].isoformat() == "2026-12-24T05:00:00+01:00"


NUIT = {"actif": True, "debut": "01:00", "fin": "06:00", "fuseau": "Europe/Paris", "reserve": 200,
        "file_max": 50, "remontee": True}
DE_NUIT = datetime(2026, 12, 23, 1, 30, tzinfo=timezone.utc)   # 2 h 30 à Paris
DE_JOUR = datetime(2026, 12, 23, 11, 0, tzinfo=timezone.utc)


def org(siren, nom, **sirene):
    return Entite(f"organisation:siren-{siren}", nom, "organisation", identifiants={"siren": siren},
                  attributs={"sirene": {"siren": siren, **sirene}}, sources=["sirene"]).vers_dict()


def lien(de, vers, nature="controle", source="wikidata"):
    return Lien(id=f"{source}:{de}:{vers}", de=de, vers=vers, nature=nature, part_min=None, part_max=None,
                qualificatif="propriétaire", valeur_brute="propriétaire (Wikidata)", date="2026-12-23",
                source=source).vers_dict()


@pytest.fixture
def base_nuit(es):
    """Petite base : une enseigne et sa chaîne Wikidata, deux sociétés de
    marques, des grandes entreprises et une ETI, une PME (jamais prise)."""
    from eticalsearch import index
    enseigne = Entite("organisation:wikidata-Q101", "Intermarché", "organisation", identifiants={"qid": "Q101"},
                      attributs={"wikidata": {"qid": "Q101", "enseigne_de": ["intermarche"]}},
                      sources=["wikidata"]).vers_dict()
    entites = [enseigne, org("789169323", "GROUPEMENT MOUSQUETAIRES"), org("111111118", "TETE"),
               org("222222226", "MARQUES A ET B"), org("333333334", "MARQUE C"),
               org("444444442", "GRANDE PETITE", categorie_entreprise="grande entreprise", effectif="50 à 99 salariés"),
               org("555555556", "GRANDE GRANDE", categorie_entreprise="grande entreprise",
                   effectif="10 000 salariés et plus"),
               org("666666664", "ETI", categorie_entreprise="ETI", effectif="10 000 salariés et plus"),
               org("777777772", "PME", categorie_entreprise="PME", effectif="10 000 salariés et plus")]
    liens = [lien("organisation:siren-789169323", "organisation:wikidata-Q101"),
             lien("organisation:siren-111111118", "organisation:siren-789169323"),
             lien("organisation:siren-222222226", "marque:a", "marque", "openfoodfacts"),
             lien("organisation:siren-222222226", "marque:b", "marque", "openfoodfacts"),
             lien("organisation:siren-333333334", "marque:c", "marque", "openfoodfacts")]
    index.ecrire(es, {"entites": entites, "liens": liens, "faits": [], "sources": []}, "test-inpi-")
    yield es
    restes = list(es.indices.get(index="test-inpi-*").keys())
    if restes:
        es.indices.delete(index=",".join(restes))


def registre_nuit(es, client, h, **reglages):
    reg = Registre(es, "test-inpi-", client, {**REGLAGES, "actes_lus_max": 0, "comptes_lus_max": 0,
                                               "nuit": NUIT, **reglages}, horloge=lambda: h[0])
    reg._demarrer = lambda: None
    return reg


def test_candidats_de_nuit_dans_l_ordre(base_nuit):
    c = list(inpi_nuit.candidats(base_nuit, "test-inpi-"))
    assert [(x["siren"], x["motif"]) for x in c] == [
        ("111111118", inpi_nuit.ENSEIGNE), ("789169323", inpi_nuit.ENSEIGNE),  # la plus haute d'abord
        ("222222226", inpi_nuit.MARQUE), ("333333334", inpi_nuit.MARQUE),      # le plus de marques d'abord
        ("555555556", inpi_nuit.GRANDE), ("444444442", inpi_nuit.GRANDE),      # par effectif décroissant
        ("666666664", inpi_nuit.ETI)]


def test_file_de_nuit_remplie_sans_les_societes_recentes(base_nuit):
    h = [DE_JOUR]
    reg = registre_nuit(base_nuit, FauxClient({}), h)
    reg._ecrire({"siren": "333333334", "etat": "fait", "consulte_le": (h[0] - timedelta(days=10)).isoformat()})
    reg._ecrire({"siren": "555555556", "etat": "fait", "consulte_le": (h[0] - timedelta(days=100)).isoformat()})
    reg.demander("444444442")  # déjà demandée par un visiteur : pas en double
    assert reg.remplir_nuit()["ajoutees"] == 5
    assert list(reg._nuit) == ["111111118", "789169323", "222222226", "555555556", "666666664"]
    assert reg.liste()[0]["siren"] == "444444442" and len(reg.liste()) == 1  # la nuit est à part
    e = reg.nuit_etat()
    assert e["file"] == 5 and e["motifs"][inpi_nuit.ENSEIGNE] == 2 and e["limite"] == 200
    assert not e["en_plage"] and e["debut"] == "2026-12-24T01:00+01:00"
    apres = registre_nuit(base_nuit, FauxClient({}), h)  # redémarrage : la file de nuit est gardée
    assert apres.nuit_etat()["file"] == 5 and apres._nuit == reg._nuit


def test_file_de_nuit_seulement_la_nuit_et_en_dernier(base_nuit):
    sirens = ["111111118", "789169323", "222222226", "999999999", "123456789"]
    client = ClientCompte({s: fiche(s) for s in sirens})
    h = [DE_JOUR]
    reg = registre_nuit(base_nuit, client, h, nuit={**NUIT, "remontee": False})
    reg.remplir_nuit()
    assert reg.traiter_un() is None and client.appels == []          # le jour : rien
    assert reg.etat("111111118")["bloque"] == "nuit"
    h[0] = DE_NUIT
    reg.demander("999999999")
    assert reg.traiter_un() == "999999999"                            # le visiteur d'abord
    assert reg.traiter_un() == "111111118"                            # puis la nuit
    reg.demander("789169323")                                         # demandée : quitte la nuit
    assert reg.etat("789169323")["priorite"] == "demande" and "789169323" not in reg._nuit
    reg.suspendre_nuit(True)
    assert reg.traiter_un() == "789169323" and reg.traiter_un() is None  # nuit suspendue, visiteur servi
    assert registre_nuit(base_nuit, client, h).nuit_etat()["suspendue"]  # gardé au redémarrage
    reg.suspendre_nuit(False)
    reg.suspendre(True)
    assert reg.traiter_un() is None                                   # tout est bloqué
    reg.suspendre(False)
    assert reg.traiter_un() == "222222226"


def test_file_de_nuit_garde_la_reserve_et_le_plafond(base_nuit):
    client = ClientCompte({s: fiche(s) for s in ("111111118", "123456789")}, aujourd_hui=198)
    h = [DE_NUIT]
    reg = registre_nuit(base_nuit, client, h, requetes_par_jour=400)
    reg.remplir_nuit()
    # 198 + 2 requêtes au plus = 200 : tient juste sous 400 - 200
    assert reg._nuit_ouverte(reg._compteur()) and reg.nuit_etat()["restant"] == 2
    client.limiteur.aujourd_hui = 199
    assert reg.traiter_un() is None and client.appels == []           # la réserve est gardée
    assert not reg.nuit_etat()["ouverte"]
    reg.demander("123456789")
    assert reg.traiter_un() == "123456789"                            # un visiteur, lui, passe
    client.limiteur.aujourd_hui = 399
    reg.consulter_maintenant("111111118")
    assert reg.traiter_un() == "111111118"                            # l'administrateur aussi


def test_entretien_de_nuit_remplit_pendant_la_plage(base_nuit):
    h = [DE_JOUR]
    reg = registre_nuit(base_nuit, FauxClient({}), h)
    assert reg.entretenir_nuit() == 0 and not reg._nuit               # le jour : rien
    h[0] = DE_NUIT
    assert reg.entretenir_nuit() == 7
    reg.vider_nuit()
    assert reg.entretenir_nuit() == 0                                 # pas plus d'une fois par demi-heure…
    h[0] += timedelta(minutes=31)
    assert reg.entretenir_nuit() == 7                                 # … puis de nouveau
    reg.vider_nuit()
    reg.suspendre_nuit(True)
    assert reg.entretenir_nuit() == 0


def test_remontee_de_nuit_reste_dans_la_nuit(base_nuit):
    client = FauxClient({"111111118": fiche("111111118", pouvoirs=[societe_dirigeante("73", "121212121")]),
                         "121212121": fiche("121212121")})
    h = [DE_NUIT]
    reg = registre_nuit(base_nuit, client, h)
    reg.remplir_nuit()
    assert reg.traiter_un() == "111111118"
    assert reg._nuit[0] == "121212121" and reg._priorite["121212121"] == "nuit"
    assert not reg._fond                                              # rien pour la journée
    assert reg.traiter_un() == "121212121"


def test_api_file_de_nuit(api_inpi):
    app, _ = api_inpi
    assert app.post("/api/admin/nuit", json={"suspendue": True}).status_code == 401
    app.post("/api/admin/connexion", json={"mot_de_passe": "mot de passe admin"})
    d = app.get("/api/admin/registre").json()
    assert d["nuit"]["actif"] and d["nuit"]["plage"] == "01:00–06:00"
    assert app.post("/api/admin/nuit", json={"suspendue": True}).json()["suspendue"] is True
    assert app.post("/api/admin/nuit/remplir").json()["ajoutees"] == 0  # la base n'a pas de grande entreprise
    assert app.delete("/api/admin/nuit").json() == {"retirees": 0}


# --- mères étrangères : la chaîne continue par Wikidata (23/12/2026) -------------------

def resume_mere_etrangere(**plus):
    return {"siren": "123456789", "denomination": "ACTION FRANCE", "consulte_le": "2026-12-23T00:00:00Z",
            "dirigeants": [], "observations": [], "bilans": [], "actes": [], "comptes_lus": [
                {"date_cloture": "2025-12-31", "meres": [{"genre": "consolidante", "nom": "action holding bv",
                                                          "siren": None, "siren_nom": None, "part_min": None,
                                                          "ensemble": "grand", "page": 12}]}], **plus}


def test_mere_etrangere_continuee_par_wikidata():
    from eticalsearch.inpi.comptes import cle_societe
    assert cle_societe("Action Holding B.V.") == cle_societe("ACTION HOLDING BV") == "actionholding"
    m = registre.vers_modele(resume_mere_etrangere(), REGLAGES, {"actionholding": "organisation:wikidata-Q200"})
    (l,) = m["liens"]
    assert (l.de, l.vers, l.nature, l.source) == ("organisation:wikidata-Q200", "organisation:siren-123456789",
                                                  "controle", "inpi")
    assert "Wikidata" in l.remarque and "nom exact" in l.remarque
    (f,) = [f for f in m["faits"] if f.nature == "rne_comptes_mere"]
    assert "vient de Wikidata" in f.texte and f.references[0]["entites"] == ["organisation:wikidata-Q200"]
    assert not [e for e in m["entites"] if e.id == "organisation:wikidata-Q200"]  # déjà dans la base
    # autre nom : rien n'est approché
    m = registre.vers_modele(resume_mere_etrangere(), REGLAGES, {"actionholdings": "organisation:wikidata-Q200"})
    assert m["liens"] == []


def test_dirigeante_sans_siren_associee_unique_par_wikidata():
    r = registre.resumer("123456789", fiche(pouvoirs=[
        {"roleEntreprise": "73", "typeDePersonne": "ENTREPRISE", "entreprise": {"denomination": "Mere Holding Limited"}}],
        unique=True, unique_dirigeant=True), DOCUMENTS, REGLAGES)
    r["consulte_le"] = "2026-12-18T10:00:00+00:00"
    assert registre.vers_modele(r, REGLAGES)["liens"] == []  # sans Wikidata : rien, comme avant
    (l,) = registre.vers_modele(r, REGLAGES, {"mereholding": "organisation:wikidata-Q300"})["liens"]
    assert (l.de, l.part_min) == ("organisation:wikidata-Q300", 100.0) and "Wikidata" in l.remarque


def test_api_relie_la_mere_etrangere_a_son_element_wikidata(es):
    from eticalsearch import index
    from eticalsearch.api.app import Donnees
    prefixe = "test-inpi-"
    action = Entite("organisation:wikidata-Q200", "Action Holding B.V.", "organisation", identifiants={"qid": "Q200"},
                    attributs={"wikidata": {"qid": "Q200", "mere_etrangere_de": ["actionholding"]}},
                    sources=["wikidata"]).vers_dict()
    trois = Entite("organisation:wikidata-Q201", "3i Group", "organisation", identifiants={"qid": "Q201"},
                   attributs={"wikidata": {"qid": "Q201"}}, sources=["wikidata"]).vers_dict()
    index.ecrire(es, {"entites": [org("123456789", "ACTION FRANCE"), action, trois],
                      "liens": [lien("organisation:wikidata-Q201", "organisation:wikidata-Q200")],
                      "faits": [], "sources": []}, prefixe)
    try:
        reg = registre_test(es, FauxClient({}))
        reg._ecrire({"siren": "123456789", "etat": "fait", "consulte_le": "2026-12-23T00:00:00+00:00",
                     "resume": resume_mere_etrangere()})
        d = Donnees(es, prefixe, reg, REGLAGES).a_jour()
        assert d.etrangeres == {"actionholding": "organisation:wikidata-Q200"}
        paires = {(l["de"], l["vers"], l["source"]) for l in d._liens_import + d._ajouter_registre()}
        assert ("organisation:wikidata-Q200", "organisation:siren-123456789", "inpi") in paires
        assert ("organisation:wikidata-Q201", "organisation:wikidata-Q200", "wikidata") in paires
    finally:
        restes = list(es.indices.get(index=f"{prefixe}*").keys())
        if restes:
            es.indices.delete(index=",".join(restes))
