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


def fait(eid, refs, source="carte2025", nature="proprietaire_final", fid="f1", theme="capital"):
    return {"id": fid, "entite": eid, "theme": theme, "nature": nature, "date": "2026-02-24",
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


# --- en bref, répartition, preuve -----------------------------------------------------

def texte(morceaux):
    return "".join(m if isinstance(m, str) else f"[{m['nom']}]" for m in morceaux)


def test_en_bref_phrases_et_part_inconnue():
    c = ctx([L(1, "organisation:groupe", "media:journal", 100), L(2, "personne:patron", "organisation:groupe", 60)])
    f = fiche.construire("media:journal", c, {})
    b = f["en_bref"]
    assert [texte(p) for p in b["phrases"]] == [
        "[Groupe] détient 100\u00a0% de [Journal].", "[Patron] détient 60\u00a0% de [Groupe]."]
    assert [texte(p) for p in b["inconnus"]] == [
        "Les détenteurs du reste de [Groupe] (jusqu'à 40\u00a0%) ne sont pas connus."]
    assert b["reperes"][0] == {"titre": "Tête de chaîne connue", "texte": "une personne"}
    assert [r["entite"]["id"] for r in f["repartition"]] == ["media:journal", "organisation:groupe"]
    assert f["repartition"][1]["inconnu"] == 40.0


def test_en_bref_absent_sans_detenteur():
    f = fiche.construire("media:seul", ctx([]), {})
    assert f["en_bref"] is None and f["repartition"] == []


def test_part_non_chiffree_dite_comme_telle():
    c = ctx([L(1, "personne:patron", "media:journal")])
    b = fiche.construire("media:journal", c, {})["en_bref"]
    assert texte(b["phrases"][0]) == "[Patron] contrôle [Journal] (part non chiffrée)."
    assert texte(b["inconnus"][0]) == "La répartition du capital de [Journal] n'est pas chiffrée dans nos sources."


def test_lien_au_moins_part_possible_et_preuve_acte():
    l = Lien("inpi:1:apport:2", "organisation:groupe", "media:journal", "capital", 5.0, 100.0,
             "au moins", "3 159 actions sur 63 180", "2026-05-12", "inpi", part_possible=10.0,
             remarque="Les actes ne concordent pas.")
    f = fiche.construire("media:journal", ctx([l]), {})
    (seg,) = f["repartition"][0]["segments"]
    assert seg["part_lien"] == "au moins 5\u00a0%"
    assert (seg["largeur"], seg["largeur_possible"]) == (5.0, 5.0)
    assert seg["preuve"]["type"] == "acte" and seg["remarque"] == "Les actes ne concordent pas."
    assert f["repartition"][0]["inconnu"] == 95.0


def test_classements_seulement_pour_les_personnes_de_mdiplo():
    assert fiche.classements({"sources": ["inpi"], "attributs": {}}) is None
    assert "ne dit rien de sa fortune" in fiche.classements({"sources": ["mdiplo"], "attributs": {"mdiplo": {}}})
    e = {"sources": ["mdiplo"], "attributs": {"mdiplo": {"rangChallenges2023": "5", "rangChallenges2024": "4"}}}
    assert fiche.classements(e).startswith("classement Challenges des fortunes de France 2024 : rang 4")


def test_herites_limites_au_capital():
    c = ctx([L(1, "organisation:groupe", "media:journal", 100)])
    faits = {"organisation:groupe": [
        {**fait("organisation:groupe", [], fid="cap"), "theme": "capital"},
        {**fait("organisation:groupe", [], fid="jur"), "theme": "juridique"}]}
    f = fiche.construire("media:journal", c, faits)
    assert [x["id"] for x in f["faits"]["herites"]] == ["cap"]


def test_reperes_classements_et_pays_seulement_pour_qui_les_concerne():
    entites = {**ENTITES, "organisation:groupe": {**ENTITES["organisation:groupe"],
                                                   "identifiants": {"siren": "123456789"}}}
    c = fiche.Contexte(Graphe([L(1, "organisation:groupe", "media:journal", 100)]),
                       entites, SOURCES, AUJOURDHUI, REGLAGES)
    r = {x["titre"]: x["texte"] for x in fiche.construire("media:journal", c, {})["en_bref"]["reperes"]}
    assert "Classements de fortune" not in r  # tête : une organisation
    assert r["Pays"].startswith("toutes les sociétés")  # le titre de presse ne compte pas


def test_phrase_suit_le_chemin_principal_et_resume_les_autres_tetes():
    liens = [L(1, "organisation:groupe", "media:journal", 100),
             L(2, "personne:patron", "organisation:groupe", 60),
             L(3, "personne:autre", "organisation:groupe", 30)]
    b = fiche.construire("media:journal", ctx(liens), {})["en_bref"]
    assert [texte(p) for p in b["phrases"]] == [
        "[Groupe] détient 100\u00a0% de [Journal].", "[Patron] détient 60\u00a0% de [Groupe]."]
    assert [x["id"] for x in b["autres_tetes"]] == ["personne:autre"]


def test_societe_mere():
    l = Lien("w1", "organisation:groupe", "media:journal", "controle", None, None, "société mère",
             "société mère (Wikidata)", "2026-12-18", "wikidata")
    b = fiche.construire("media:journal", ctx([l]), {})["en_bref"]
    assert texte(b["phrases"][0]) == "[Groupe] est la société mère de [Journal]."


NATURES = {
    "rappel": {"rubrique": "reproche", "preuve": "officiel", "heritee": False},
    "sanction_societe": {"rubrique": "reproche", "preuve": "officiel", "heritee": True},
    "societe_a_mission": {"rubrique": "engagement", "preuve": "officiel", "heritee": True,
                          "libelle": "Société à mission"},
}


def test_rubriques_reproches_et_engagements():
    c = fiche.Contexte(Graphe(LIENS), ENTITES, SOURCES, AUJOURDHUI, REGLAGES, NATURES)
    faits = {
        "media:journal": [fait("media:journal", [], nature="rappel", fid="r1", theme="sanitaire")],
        "organisation:groupe": [fait("organisation:groupe", [], nature="sanction_societe", fid="s1", theme="juridique"),
                                fait("organisation:groupe", [], nature="societe_a_mission", fid="m1", theme="social"),
                                fait("organisation:groupe", [], nature="rappel", fid="r2", theme="sanitaire")],
        "personne:patron": [fait("personne:patron", [], nature="sanction_societe", fid="p1", theme="juridique")],
    }
    f = fiche.construire("media:journal", c, faits)
    (r1,) = f["faits"]["propres"]
    assert r1["rubrique"] == "reproche" and r1["preuve"] == {"type": "p-officiel",
                                                             "libelle": "Établi par une institution publique"}
    herites = {x["id"]: x for x in f["faits"]["herites"]}
    # le rappel d'un produit du détenteur ne concerne que lui ; rien d'une personne
    assert set(herites) == {"s1", "m1"}
    assert herites["m1"]["rubrique"] == "engagement" and herites["m1"]["libelle"] == "Société à mission"
    assert herites["s1"]["via"]["id"] == "organisation:groupe"


def test_catalogue_des_natures_verifie(tmp_path):
    (tmp_path / "faits.yaml").write_text("natures:\n  x: {rubrique: bravo, preuve: officiel}\n")
    with pytest.raises(ValueError):
        fiche.charger_natures(tmp_path)
    natures = fiche.charger_natures(fiche.Path(__file__).resolve().parents[1] / "config")
    assert natures["societe_a_mission"]["heritee"] is True
    assert all(natures[n]["rubrique"] == "engagement" and natures[n]["preuve"] == "officiel"
               and natures[n]["heritee"] is False
               for n in ("economie_sociale_solidaire", "certification_bio",
                         "entreprise_patrimoine_vivant", "ecolabel_europeen", "certification_hve",
                         "label_achats_responsables", "insertion_activite_economique", "geiq",
                         "travail_protege"))
    assert all(isinstance(n.get("heritee"), bool) for n in natures.values())
    assert natures["rappel_produit"]["heritee"] is False and natures["sanction_cnil"]["heritee"] is True


def test_rappel_d_un_produit_montre_chez_le_proprietaire_de_la_marque():
    entites = {**ENTITES, **{i: {"id": i, "nom": i.split(":")[1].title(), "genre": i.split(":")[0], "alias": [],
                                 "identifiants": {}, "attributs": {}, "sources": ["x"]}
                             for i in ["marque:lait", "produit:3000000000000"]}}
    liens = [Lien("m1", "organisation:groupe", "marque:lait", "marque", None, None, "marque", "", "2026-12-23", "x"),
             Lien("m2", "marque:lait", "produit:3000000000000", "marque", None, None, "marque", "", "2026-12-23", "x"),
             L(2, "organisation:groupe", "media:journal", 100)]
    natures = {"rappel_produit": {"rubrique": "reproche", "preuve": "officiel", "heritee": False, "remonte": True}}
    c = fiche.Contexte(Graphe(liens), entites, SOURCES, AUJOURDHUI, REGLAGES, natures)
    assert fiche.marques_et_produits(c.graphe, "organisation:groupe") == ["marque:lait", "produit:3000000000000"]
    faits = {"produit:3000000000000": [fait("produit:3000000000000", [], nature="rappel_produit", fid="r",
                                            theme="sanitaire")]}
    f = fiche.construire("organisation:groupe", c, faits)
    (r,) = f["faits"]["des_marques"]
    assert r["sur"]["id"] == "produit:3000000000000" and r["rubrique"] == "reproche"
    # jamais plus haut : le journal, détenu par le groupe, ne le voit pas
    assert fiche.construire("media:journal", c, faits)["faits"]["des_marques"] == []
