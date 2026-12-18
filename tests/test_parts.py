"""Calcul des parts indirectes et des chaînes (étape 1, point 2)."""

import pytest

from eticalsearch.graphe import NON_CHIFFREE, Graphe, Part, produit
from eticalsearch.modele import Lien

_n = 0


def L(de, vers, pmin=None, pmax="=", nature=None):
    """Lien de test : L("A", "B", 40) = A détient 40 % de B."""
    global _n
    _n += 1
    if pmax == "=":
        pmax = pmin
    if nature is None:
        nature = "capital" if pmin is not None else "controle"
    return Lien(f"l{_n}", de, vers, nature, pmin, pmax, "", "", "2024-12-17", "test")


def tetes(graphe, eid):
    d = graphe.detention(eid)
    return {t.entite: [c.part for c in t.chemins] for t in d.tetes}


# --- produit -----------------------------------------------------------------

def test_produit_simple():
    assert produit([Part(40, 40), Part(50, 50)]) == Part(20, 20)


def test_produit_sans_erreur_d_arrondi():
    assert produit([Part(72.5, 72.5), Part(100, 100), Part(40, 40)]) == Part(29, 29)


def test_produit_intervalle():
    # « supérieur à 50 % » puis 40 % → entre 20 % et 40 %
    assert produit([Part(50, 100), Part(40, 40)]) == Part(20, 40)


def test_produit_plafonne_a_100_par_etage():
    assert produit([Part(100, 130), Part(50, 50)]) == Part(50, 50)


def test_produit_non_chiffrable_si_un_maillon_ne_l_est_pas():
    assert produit([Part(100, 100), NON_CHIFFREE, Part(50, 50)]) == NON_CHIFFREE


@pytest.mark.parametrize("part, texte", [
    (Part(40, 40), "40 %"),
    (Part(72.5, 72.5), "72,5 %"),
    (Part(20, 40), "entre 20 % et 40 %"),
    (NON_CHIFFREE, "part non chiffrée"),
])
def test_affichage(part, texte):
    assert str(part) == texte


# --- chaînes -----------------------------------------------------------------

def test_chaine_simple():
    g = Graphe([L("Holding", "Groupe", 72.5), L("Groupe", "Journal", 40)])
    assert tetes(g, "Journal") == {"Holding": [Part(29, 29)]}
    c = g.detention("Journal").tetes[0].chemins[0]
    assert [(l.de, l.vers) for l in c.depuis_la_tete] == [("Holding", "Groupe"), ("Groupe", "Journal")]
    assert c.entites == ["Journal", "Groupe", "Holding"]


def test_controle_sans_pourcentage_jamais_100():
    g = Graphe([L("Milliardaire", "Groupe"), L("Groupe", "Journal", 100)])
    (part,) = tetes(g, "Journal")["Milliardaire"]
    assert part == NON_CHIFFREE and str(part) == "part non chiffrée"


def test_participation_sans_pourcentage():
    g = Graphe([L("P", "Groupe", nature="participation"), L("Groupe", "Journal", 100)])
    assert tetes(g, "Journal") == {"P": [NON_CHIFFREE]}


def test_chemins_multiples_vers_la_meme_tete_non_additionnes():
    # A détient B (60 %) et C (100 %) ; B et C détiennent chacun 50 % du Journal
    g = Graphe([L("A", "B", 60), L("A", "C", 100), L("B", "J", 50), L("C", "J", 50)])
    parts = tetes(g, "J")["A"]
    assert sorted(p.min for p in parts) == [30, 50]   # deux chemins, pas 80 %


def test_plusieurs_tetes():
    g = Graphe([L("X", "J", 50), L("Y", "J", 50)])
    assert tetes(g, "J") == {"X": [Part(50, 50)], "Y": [Part(50, 50)]}


def test_entite_sans_detenteur():
    d = Graphe([L("A", "B", 10)]).detention("A")
    assert not d.detenue and d.tetes == [] and d.boucles == []


def test_entite_inconnue():
    assert not Graphe([]).detention("Rien").detenue


# --- boucles -----------------------------------------------------------------

def test_boucle_sans_sortie():
    # A ↔ B, A détient le Journal : aucune tête de chaîne, une boucle signalée
    g = Graphe([L("A", "J", 100), L("B", "A", 50), L("A", "B", 50)])
    d = g.detention("J")
    assert d.tetes == []
    assert len(d.boucles) == 1 and d.boucles[0].boucle
    assert d.boucles[0].entites == ["J", "A", "B", "A"]


def test_boucle_avec_sortie():
    # même boucle, mais B a aussi un détenteur extérieur C
    g = Graphe([L("A", "J", 100), L("B", "A", 50), L("A", "B", 50), L("C", "B", 50)])
    d = g.detention("J")
    assert tetes(g, "J") == {"C": [Part(25, 25)]}
    assert len(d.boucles) == 1


def test_auto_detention():
    g = Graphe([L("A", "A", 10), L("A", "J", 100)])
    d = g.detention("J")
    assert d.tetes == [] and len(d.boucles) == 1


def test_boucle_qui_revient_au_depart():
    g = Graphe([L("A", "J", 100), L("J", "A", 5)])
    d = g.detention("J")
    assert d.boucles[0].entites == ["J", "A", "J"]


# --- incohérences et limites ------------------------------------------------

def test_detenteurs_au_dela_de_100_signales_pas_corriges():
    # cas réel mdiplo : Croque Futur détenue à 100 % par Claude Perdriel
    # et à 100 % par le Groupe Perdriel
    g = Graphe([L("Claude Perdriel", "Croque Futur", 100), L("Groupe Perdriel", "Croque Futur", 100),
                L("Croque Futur", "Challenges", 100)])
    d = g.detention("Challenges")
    assert tetes(g, "Challenges") == {"Claude Perdriel": [Part(100, 100)],
                                      "Groupe Perdriel": [Part(100, 100)]}
    assert d.incoherences == [{"entite": "Croque Futur", "liens": [
        l.id for l in g.detenteurs("Croque Futur")], "total_min": 200.0}]


def test_intervalles_ne_comptent_que_leur_minimum_pour_l_incoherence():
    g = Graphe([L("X", "J", 50, 100), L("Y", "J", 50)])
    assert g.incoherence("J") is None


def test_chaine_tres_longue_tronquee(monkeypatch):
    import eticalsearch.graphe as module
    monkeypatch.setattr(module, "PROFONDEUR_MAX", 5)
    g = Graphe([L(f"E{i+1}", f"E{i}", 100) for i in range(10)])
    d = g.detention("E0")
    assert d.tronque and d.tetes == []


def test_explosion_de_chemins_tronquee(monkeypatch):
    import eticalsearch.graphe as module
    monkeypatch.setattr(module, "CHEMINS_MAX", 10)
    # 2^8 chemins : chaque étage a deux détenteurs qui détiennent tous deux l'étage au-dessus
    liens = []
    for i in range(8):
        for x in "ab":
            liens.append(L(f"{x}{i+1}", f"a{i}", 50))
            liens.append(L(f"{x}{i+1}", f"b{i}", 50))
    d = Graphe(liens).detention("a0")
    assert d.tronque


# --- portefeuille ------------------------------------------------------------

def test_portefeuille():
    g = Graphe([L("A", "B", 60), L("B", "C", 100), L("A", "D"), L("Z", "C", 10)])
    assert g.portefeuille("A") == {"B", "C", "D"}
    assert g.portefeuille("C") == set()


def test_portefeuille_avec_boucle():
    g = Graphe([L("A", "B", 50), L("B", "A", 50)])
    assert g.portefeuille("A") == {"B"}
