"""Fiche : ancienneté, comparaison des sources, faits hérités (sans Elasticsearch)."""

from datetime import date

import pytest

from eticalsearch import fiche
from eticalsearch.graphe import Graphe
from eticalsearch.modele import Lien

REGLAGES = {
    "seuil_mois": 12,
    "message_defaut": "Plus de {seuil} mois.",
    "sources": {"mdiplo": "Une version plus récente existe."},
}
AUJOURDHUI = date(2026, 12, 18)


def L(i, de, vers, p=None):
    nature = "capital" if p is not None else "controle"
    return Lien(f"l{i}", de, vers, nature, p, p, "égal à" if p else "contrôle",
                f"{p}%" if p else "", "2024-12-17", "mdiplo")


ENTITES = {i: {"id": i, "nom": i.split(":")[1].title(), "genre": i.split(":")[0], "alias": [],
               "identifiants": {}, "attributs": {}, "sources": ["mdiplo"]}
           for i in ["media:journal", "media:radio", "organisation:groupe",
                     "personne:patron", "personne:autre", "media:seul"]}
SOURCES = {"mdiplo": {"id": "mdiplo", "nom": "mdiplo"}, "carte2025": {"id": "carte2025", "nom": "carte"}}


def ctx(liens):
    return fiche.Contexte(Graphe(liens), ENTITES, SOURCES, AUJOURDHUI, REGLAGES)


def fait(eid, refs, source="carte2025", nature="proprietaire_final", fid="f1"):
    return {"id": fid, "entite": eid, "theme": "capital", "nature": nature, "date": "2026-02-24",
            "texte": " / ".join(r[0] for r in refs), "source": source,
            "references": [{"libelle": l, "entites": e} for l, e in refs]}


# --- ancienneté ---------------------------------------------------------------

@pytest.mark.parametrize("depuis, mois", [
    (date(2024, 12, 17), 24), (date(2026, 12, 18), 0), (date(2026, 11, 19), 0),
    (date(2026, 11, 18), 1), (date(2025, 12, 18), 12),
])
def test_mois_ecoules(depuis, mois):
    assert fiche.mois_ecoules(depuis, AUJOURDHUI) == mois


def test_anciennete_au_dela_du_seuil_message_de_la_source():
    a = fiche.anciennete("2024-12-17", "mdiplo", AUJOURDHUI, REGLAGES)
    assert a["texte"] == "Données de décembre 2024 (il y a 24 mois)."
    assert a["message"] == "Une version plus récente existe."


def test_anciennete_message_par_defaut():
    a = fiche.anciennete("2025-02-24", "carte2025", AUJOURDHUI, REGLAGES)
    assert a["message"] == "Plus de 12 mois."


def test_anciennete_sous_le_seuil_sans_message():
    a = fiche.anciennete("2026-02-24", "carte2025", AUJOURDHUI, REGLAGES)
    assert a["message"] is None and a["mois"] == 9
    assert "périmé" not in a["texte"]


# --- comparaison des sources -----------------------------------------------

LIENS = [L(1, "personne:patron", "organisation:groupe", 60),
         L(2, "organisation:groupe", "media:journal", 100)]


@pytest.mark.parametrize("refs, statut", [
    ([("Patron", ["personne:patron"])], "concordant"),
    ([("Autre", ["personne:autre"])], "desaccord"),
    ([("Patron", ["personne:patron"]), ("Autre", ["personne:autre"])], "partiel"),
    ([("Patron", ["personne:patron"]), ("Inconnu", [])], "partiel"),
    ([("Inconnu", [])], "non_comparable"),
])
def test_comparaison(refs, statut):
    f = fiche.construire("media:journal", ctx(LIENS), {"media:journal": [fait("media:journal", refs)]})
    (c,) = f["comparaisons"]
    assert c["statut"] == statut
    assert c["explication"] == fiche.STATUTS[statut]
    assert [t["id"] for t in c["tetes"]] == ["personne:patron"]


def test_comparaison_seule_source():
    f = fiche.construire("media:seul", ctx(LIENS),
                         {"media:seul": [fait("media:seul", [("Patron", ["personne:patron"])])]})
    assert f["comparaisons"][0]["statut"] == "seule_source"


# --- fiche --------------------------------------------------------------------

def test_fiche_complete():
    liens = LIENS + [L(3, "organisation:groupe", "media:radio", 50)]
    faits = {
        "media:journal": [fait("media:journal", [("Patron", ["personne:patron"])])],
        "personne:patron": [fait("personne:patron", [], source="mdiplo",
                                 nature="sanction", fid="f2")],
    }
    f = fiche.construire("media:journal", ctx(liens), faits)
    (t,) = f["detention"]["tetes"]
    assert t["entite"]["id"] == "personne:patron"
    (c,) = t["chemins"]
    assert c["part"]["texte"] == "60 %"
    assert [e["id"] for e in c["entites"]] == ["personne:patron", "organisation:groupe", "media:journal"]
    assert c["maillons"][0]["anciennete"]["message"] == "Une version plus récente existe."
    # faits propres et hérités
    assert [x["id"] for x in f["faits"]["propres"]] == ["f1"]
    assert [(x["id"], x["via"]["id"]) for x in f["faits"]["herites"]] == [("f2", "personne:patron")]
    assert f["faits"]["message"] is None
    # même portefeuille : la radio, détenue par la même tête
    (p,) = f["portefeuille"]
    assert p["tete"]["id"] == "personne:patron"
    assert {e["id"] for e in p["entites"]} == {"organisation:groupe", "media:radio"}
    assert {s["id"] for s in f["sources"]} == {"mdiplo", "carte2025"}


def test_fiche_sans_detenteur_ni_fait():
    f = fiche.construire("media:seul", ctx(LIENS), {})
    assert not f["detention"]["detenue"]
    assert f["detention"]["message"] == fiche.AUCUN_DETENTEUR
    assert "ne veut pas dire" in f["detention"]["message"]
    assert f["faits"]["message"] == fiche.AUCUN_FAIT
    assert "rien à signaler" in f["faits"]["message"]


def test_fiche_controle_non_chiffre():
    f = fiche.construire("media:journal", ctx([L(1, "personne:patron", "media:journal")]), {})
    assert f["detention"]["tetes"][0]["chemins"][0]["part"] == {
        "min": None, "max": None, "texte": "part non chiffrée"}


def test_fiche_detient():
    f = fiche.construire("organisation:groupe", ctx(LIENS), {})
    assert [m["vers"]["id"] for m in f["detient"]] == ["media:journal"]
