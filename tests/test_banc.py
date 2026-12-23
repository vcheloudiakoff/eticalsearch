"""Banc d'essai du repli web : grille, notes, synthèse et recommandation."""

from pathlib import Path

import pytest

from eticalsearch import banc
from eticalsearch.repli import modeles as repli_modeles

CONFIG = Path(__file__).resolve().parents[1] / "config"


@pytest.fixture(scope="module")
def reglages():
    return repli_modeles.charger(CONFIG)


@pytest.fixture(scope="module")
def b():
    return banc.charger(CONFIG)


def test_vingt_entites_avec_attendu_et_reference(b):
    assert len(b["entites"]) == 20
    assert all(e["attendu"] and e["reference"].startswith("https://") for e in b["entites"])


def test_cellules_moteur_par_requete(reglages, b):
    e = next(x for x in b["entites"] if x["id"] == "nutella")
    ids = [c["id"] for c in banc.cellules(reglages, b, e)]
    assert "generale:brave" in ids and "simplifiee:duckduckgo" in ids
    assert len(ids) == len(set(ids))
    assert all("Nutella" in c["texte"] for c in banc.cellules(reglages, b, e))


def test_site_de():
    assert banc.site_de("https://www.lesechos.fr/industrie/x") == "lesechos.fr"
    assert banc.site_de("Les Échos (lesechos.fr)") == "lesechos.fr"
    assert banc.site_de("  Fr.Wikipedia.org ") == "fr.wikipedia.org"


def test_noter_et_effacer():
    doc = banc.noter({}, "nutella", "generale:brave", "oui", "https://www.ferrero.fr/a")
    assert doc["cellules"]["generale:brave"]["site"] == "ferrero.fr"
    doc = banc.noter({"nutella": doc}, "nutella", "generale:brave", None)
    assert doc["cellules"] == {}
    with pytest.raises(ValueError):
        banc.noter({}, "nutella", "generale:brave", "peut-être")


def test_synthese_et_recommandation(reglages, b):
    b = {**b, "releves": {}}
    reponses = {}
    for i, e in enumerate(b["entites"]):
        doc = banc.noter({}, e["id"], "generale:brave", "oui" if i % 2 else "non", "lesechos.fr")
        reponses[e["id"]] = banc.noter({e["id"]: doc}, e["id"], "generale:qwant", "oui", "wikipedia.org")
    s = banc.synthese(reglages, b, reponses)
    col = {k["id"]: k for k in s["colonnes"]}
    assert col["generale:brave"]["taux"] == 0.5 and col["generale:qwant"]["taux"] == 1.0
    assert s["recommande"]["id"] == "generale:qwant"
    assert s["sites"][0] == ("wikipedia.org", 20)
    texte = banc.rapport(s, b)
    assert "Qwant" in texte and "wikipedia.org : 20" in texte


def test_pas_de_recommandation_trop_tot(reglages, b):
    b = {**b, "releves": {}}
    e = b["entites"][0]
    s = banc.synthese(reglages, b, {e["id"]: banc.noter({}, e["id"], "generale:brave", "oui")})
    assert s["recommande"] is None and s["cases"] == 1


def test_releves_dictes_comptes_et_remplacables(reglages, b):
    s = banc.synthese(reglages, b, {})
    col = {k["id"]: k for k in s["colonnes"]}
    assert col["sources_choisies:brave"]["oui"] >= 2
    assert dict(s["sites"])["lemonde.fr"] >= 2
    # une note faite sur la page l'emporte sur le relevé
    page = {"bfm-tv": banc.noter({}, "bfm-tv", "generale:brave", "non")}
    g = banc.grille(reglages, b, page)
    bfm = next(e for e in g["entites"] if e["id"] == "bfm-tv")
    assert next(c for c in bfm["cellules"] if c["id"] == "generale:brave")["reponse"]["reponse"] == "non"


class Faux:
    id = "brave"

    def __init__(self, resultats):
        self.resultats, self.requetes = resultats, []

    def chercher(self, requete, nombre=5):
        self.requetes.append(requete)
        return self.resultats[:nombre]


class MemoireFaux:
    def __init__(self):
        self.docs = {}

    def toutes(self):
        return {k: {"cellules": dict(v["cellules"])} for k, v in self.docs.items()}

    def ecrire(self, eid, doc):
        self.docs[eid] = doc


def R(titre, url, extrait=""):
    from eticalsearch.repli.moteurs.base import Resultat
    return Resultat(titre, url, extrait)


def test_juger_par_extrait_puis_par_page():
    res = [R("Accueil", "https://www.exemple.fr/a"),
           R("Rodolphe Saadé est officiellement propriétaire de BFM-TV", "https://www.lemonde.fr/x")]
    j = banc.juger(res, ["CMA CGM", "Rodolphe Saadé"], lire=lambda u: "")
    assert j["reponse"] == "oui" and j["sites"] == ["lemonde.fr"] and "2. lemonde.fr (extrait" in j["note"]
    j = banc.juger(res[:1], ["Ferrero"], lire=lambda u: "<p>La marque appartient au groupe FERRERO.</p>")
    assert j["reponse"] == "oui" and "(page : Ferrero)" in j["note"]
    j = banc.juger(res[:1], ["LVMH"], lire=lambda u: "rien")
    assert j["reponse"] == "non" and j["auto"] is True


def test_juger_mot_entier():
    # « Adeo » ne doit pas se trouver dans « vidéo »
    assert banc.juger([R("Une vidéo de Weldom", "https://x.fr")], ["Adeo"], lire=lambda u: "")["reponse"] == "non"


def test_executer_ne_remplace_pas_une_note_a_la_main(reglages, b):
    b = {**b, "entites": b["entites"][:2], "releves": {}}
    m = MemoireFaux()
    eid = b["entites"][0]["id"]
    m.ecrire(eid, banc.noter({}, eid, "generale:brave", "non"))
    moteur = Faux([R("Xavier Niel et CMA CGM", "https://www.lesechos.fr/a")])
    r = banc.executer(reglages, b, moteur, m, lire=lambda u: "", journal=lambda *_: None)
    assert r == {"faites": 3, "erreurs": 0}  # 2 entités × 2 requêtes Brave, moins la case à la main
    assert m.docs[eid]["cellules"]["generale:brave"]["reponse"] == "non"
    assert m.docs[eid]["cellules"]["sources_choisies:brave"]["auto"] is True
    s = banc.synthese(reglages, b, m.toutes())
    assert {k["id"]: k for k in s["colonnes"]}["sources_choisies:brave"]["oui"] == 2


def test_releve_humain_garde_devant_la_mesure_automatique(reglages, b):
    auto = banc.juger([], ["x"], lire=lambda u: "")
    g = banc.avec_releves(b, {"bfm-tv": {"cellules": {"generale:brave": auto}}})
    assert g["bfm-tv"]["cellules"]["generale:brave"].get("releve") is True


def test_brave_api_sans_cle_non_disponible():
    from eticalsearch.repli.moteurs.base import NonDisponible
    from eticalsearch.repli.moteurs.brave import BraveApi
    m = BraveApi(cle="")
    assert not m.disponible
    with pytest.raises(NonDisponible):
        m.chercher("x")


def test_brave_api_lit_les_resultats():
    import io
    import json as _json
    from eticalsearch.repli.moteurs.brave import BraveApi
    vu = {}

    class Rep(io.BytesIO):
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    def ouvrir(req, timeout):
        vu["url"], vu["cle"] = req.full_url, req.get_header("X-subscription-token")
        return Rep(_json.dumps({"web": {"results": [
            {"title": "T", "url": "https://a.fr", "description": "D", "extra_snippets": ["E"]}]}}).encode())
    (r,) = BraveApi(cle="k", intervalle_s=0, ouvrir=ouvrir).chercher('"Le Monde" actionnaire')
    assert r.titre == "T" and r.extrait == "D E" and vu["cle"] == "k" and "count=5" in vu["url"]
