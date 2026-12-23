"""Recherche tolérante (étape 1, point 3).

Les tests marqués `es` exigent Elasticsearch (docker compose up -d
elasticsearch) et sont ignorés sinon. Ils indexent un petit jeu couvrant
les cinq genres, dont marque et produit, absents des données réelles avant
l'étape 2.
"""

import pytest

from eticalsearch import index
from eticalsearch.recherche import _identifiant, chercher, construire_requete

PREFIXE = "test-recherche-"


def E(id, nom, alias=(), **identifiants):
    return {"id": id, "nom": nom, "genre": id.split(":")[0], "alias": list(alias),
            "identifiants": identifiants, "attributs": {}, "sources": ["test"]}


ENTITES = [
    E("media:le-monde", "Le Monde"),
    E("media:le-monde-diplomatique", "Le Monde diplomatique"),
    E("organisation:groupe-le-monde", "Groupe Le Monde"),
    E("media:l-equipe", "L’Équipe"),
    E("media:liberation", "Libération"),
    E("media:france-info", "France Info", alias=["franceinfo:"]),
    E("media:radio-france-international", "Radio France International", alias=["RFI"]),
    E("media:bfm-tv", "BFM TV"),
    E("media:tele-loisirs", "Télé-Loisirs", alias=["Télé Loisirs"]),
    E("personne:daniel-kretinsky", "Daniel Křetínský"),
    E("personne:vincent-bollore", "Vincent Bolloré"),
    E("organisation:bollore", "Bolloré", siren="055804124"),
    E("organisation:danone", "Danone", qid="Q1153637"),
    E("marque:danette", "Danette"),
    E("marque:activia", "Activia"),
    E("produit:3033710065967", "Danette crème dessert chocolat", ean="3033710065967"),
    # enseigne en réseau : magasins au nom légal sans rapport, tête de réseau nommée
    *[E(f"organisation:magasin-{i}", f"SAS DISTRIB {i}", alias=["BRICOTOP"]) for i in range(5)],
    E("organisation:magasin-5", "SARL MAGASIN 5", alias=["BRICO TOP"]),
    E("organisation:bricotop-france", "BRICOTOP FRANCE"),
    # tête de réseau au nom sans rapport, qui a des établissements sous l'enseigne
    {**E("organisation:groupement-top", "GROUPEMENT DES MOUSQUETEURS", alias=["BRICOTOP"]),
     "attributs": {"sirene": {"categorie_entreprise": "ETI"}}},
    # noms d'usage voisins, pas une enseigne
    *[E(f"organisation:voisin-{i}", f"SARL VOISIN {i}", alias=[f"PLANETE VERTE {m}"])
      for i, m in enumerate(["JARDIN", "MAISON", "CUISINE", "BEBE", "FLEURS"])],
]


@pytest.fixture(scope="module")
def es():
    es = index.client()
    try:
        es.info()
    except Exception:
        pytest.skip("Elasticsearch injoignable")
    index.ecrire(es, {"entites": ENTITES}, PREFIXE)
    yield es
    restes = list(es.indices.get(index=f"{PREFIXE}*").keys())
    if restes:
        es.indices.delete(index=",".join(restes))


def premier(es, q, **kw):
    res = chercher(es, q, prefixe=PREFIXE, **kw)
    assert res, f"aucun résultat pour {q!r}"
    return res[0]


# --- sans Elasticsearch ----------------------------------------------------

@pytest.mark.parametrize("q, attendu", [
    ("3033710065967", "3033710065967"),
    ("3 033710 065967", "3033710065967"),
    ("552 102 121", "552102121"),
    ("q1153637", "Q1153637"),
    ("Le Monde", None),
    ("TF1", None),
    ("1234", None),          # trop court pour un identifiant
])
def test_reconnaissance_identifiant(q, attendu):
    assert _identifiant(q) == attendu


def test_genre_inconnu_refuse():
    with pytest.raises(ValueError):
        construire_requete("x", ["entreprise"])


# --- accents, casse, élisions -----------------------------------------------

@pytest.mark.parametrize("q, attendu", [
    ("le monde", "media:le-monde"),
    ("LE MONDE", "media:le-monde"),
    ("liberation", "media:liberation"),
    ("LIBÉRATION", "media:liberation"),
    ("l'equipe", "media:l-equipe"),
    ("L’ÉQUIPE", "media:l-equipe"),
    ("equipe", "media:l-equipe"),
    ("kretinsky", "personne:daniel-kretinsky"),
    ("bollore", "organisation:bollore"),
    ("vincent bollore", "personne:vincent-bollore"),
])
def test_accents_casse_elisions(es, q, attendu):
    assert premier(es, q).id == attendu


# --- espaces, ponctuation ----------------------------------------------------

@pytest.mark.parametrize("q, attendu", [
    ("lemonde", "media:le-monde"),
    ("lequipe", "media:l-equipe"),
    ("bfmtv", "media:bfm-tv"),
    ("bfm-tv", "media:bfm-tv"),
    ("tele loisirs", "media:tele-loisirs"),
    ("teleloisirs", "media:tele-loisirs"),
])
def test_espaces_et_ponctuation(es, q, attendu):
    assert premier(es, q).id == attendu


# --- fautes de frappe --------------------------------------------------------

@pytest.mark.parametrize("q, attendu", [
    ("liberaton", "media:liberation"),
    ("le mondee", "media:le-monde"),
    ("bolore", "organisation:bollore"),
    ("kretinski", "personne:daniel-kretinsky"),
    ("danonne", "organisation:danone"),
    ("dannette", "marque:danette"),
])
def test_fautes_de_frappe(es, q, attendu):
    r = premier(es, q)
    assert r.id == attendu
    assert r.approximatif


def test_trop_loin_rien_trouve(es):
    assert chercher(es, "xyzzyqwerty", prefixe=PREFIXE) == []


# --- alias -------------------------------------------------------------------

@pytest.mark.parametrize("q, attendu", [
    ("rfi", "media:radio-france-international"),
    ("franceinfo", "media:france-info"),
    ("franceinfo:", "media:france-info"),
])
def test_alias(es, q, attendu):
    r = premier(es, q)
    assert r.id == attendu and not r.approximatif


# --- trois niveaux : entreprise, marque, produit ----------------------------

def test_trois_niveaux(es):
    res = chercher(es, "danette", prefixe=PREFIXE)
    assert [r.id for r in res[:2]] == ["marque:danette", "produit:3033710065967"]
    assert premier(es, "danone").genre == "organisation"
    assert premier(es, "danette chocolat").genre == "produit"


def test_filtre_par_genre(es):
    res = chercher(es, "danette", genres=["produit"], prefixe=PREFIXE)
    assert [r.genre for r in res] == ["produit"]
    res = chercher(es, "le monde", genres=["organisation"], prefixe=PREFIXE)
    assert [r.id for r in res] == ["organisation:groupe-le-monde"]


# --- identifiants ------------------------------------------------------------

@pytest.mark.parametrize("q, attendu", [
    ("3033710065967", "produit:3033710065967"),
    ("3 033710 065967", "produit:3033710065967"),
    ("055 804 124", "organisation:bollore"),
    ("Q1153637", "organisation:danone"),
])
def test_identifiants(es, q, attendu):
    r = premier(es, q)
    assert r.id == attendu and r.par[0] == "identifiant"


# --- classement ---------------------------------------------------------------

def test_nom_exact_avant_nom_plus_long(es):
    ids = [r.id for r in chercher(es, "le monde", prefixe=PREFIXE)]
    assert ids[0] == "media:le-monde"
    assert set(ids[1:3]) == {"media:le-monde-diplomatique", "organisation:groupe-le-monde"}


def test_nom_exact_signale_comme_sur(es):
    r = premier(es, "le monde")
    assert r.par[0] == "nom_exact" and not r.approximatif


def test_saisie_en_cours(es):
    assert premier(es, "le monde dipl").id == "media:le-monde-diplomatique"


def test_requete_vide(es):
    assert chercher(es, "   ", prefixe=PREFIXE) == []


def test_detail_distingue_les_homonymes():
    from eticalsearch.recherche import detail, taille_connue
    s = {"sources": ["sirene"], "identifiants": {"siren": "542042486"},
         "attributs": {"sirene": {"activite_libelle": "Édition de revues et périodiques",
                                  "effectif": "1 000 à 1 999 salariés", "date_creation": "1954-01-01"}}}
    assert detail(s) == ("Édition de revues et périodiques · 1 000 à 1 999 salariés · "
                         "créée en 1954 · SIREN 542 042 486")
    assert taille_connue(s) == 1000
    vide = {"sources": ["sirene"], "attributs": {"sirene": {"effectif": "non employeuse ou effectif inconnu"}}}
    assert taille_connue(vide) == -1 and detail(vide) is None
    assert taille_connue({"sources": ["mdiplo"]}) > 1000


def test_holdings_sans_activite_rangees_a_part():
    from eticalsearch.recherche import est_secondaire
    holding = {"sources": ["sirene"], "attributs": {"sirene": {"activite": "64.20Z", "effectif": "1 ou 2 salariés"}}}
    groupe = {"sources": ["sirene"], "attributs": {"sirene": {"activite": "70.10Z", "effectif": "5 000 à 9 999 salariés"}}}
    connue = {"sources": ["mdiplo", "sirene"], "attributs": {"sirene": {"activite": "64.20Z"}}}
    editeur = {"sources": ["sirene"], "attributs": {"sirene": {"activite": "58.11Z", "effectif": "20 à 49 salariés"}}}
    assert est_secondaire(holding)
    assert not est_secondaire(groupe) and not est_secondaire(connue) and not est_secondaire(editeur)


def test_enseigne_regroupee(es):
    from eticalsearch.recherche import enseigne
    e = enseigne(es, "bricotop", prefixe=PREFIXE)
    assert e["societes"] == 6 and e["nom"] == "BRICOTOP"  # « BRICO TOP » compté aussi
    res = chercher(es, "bricotop", prefixe=PREFIXE, exclure=e["filtre"])
    assert {r.id for r in res[:2]} == {"organisation:bricotop-france", "organisation:groupement-top"}
    assert not [r for r in res if r.id.startswith("organisation:magasin")]
    seuls = chercher(es, "bricotop", prefixe=PREFIXE, taille=20, seulement=e["filtre"])
    assert len(seuls) == 6 and all(r.id.startswith("organisation:magasin") for r in seuls)


def test_noms_d_usage_voisins_ne_font_pas_une_enseigne(es):
    from eticalsearch.recherche import enseigne
    assert enseigne(es, "planete verte", prefixe=PREFIXE) is None
    assert enseigne(es, "le monde", prefixe=PREFIXE) is None
