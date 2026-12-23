"""Import Wikidata : modèle et règles de fusion (données synthétiques, sans réseau)."""

import json

import pytest

from eticalsearch.imports import fusion, wikidata
from eticalsearch.modele import Entite, Lien, Source

CONFIG = {"nom": "Wikidata", "producteur": "p", "url": "u", "licence": "CC0-1.0",
          "licence_url": "l", "attribution": "a"}

EXTRACTION = {
    "extrait_le": "2026-12-18T10:00:00+00:00",
    "graines": ["Q1"],
    "declarations": [
        # Q1 (éditeur, sans SIREN) a pour mère Q2 (SIREN) depuis 1954
        {"e": "Q1", "prop": "P749", "cible": "Q2", "debut": "1954-01-01T00:00:00Z"},
        # Q2 détenue à 66,53 % par Q3
        {"e": "Q2", "prop": "P127", "cible": "Q3", "part": "0.6653", "date": "2024-12-18T00:00:00Z",
         "ref": "https://exemple.org/source"},
        # déclaration close : ignorée
        {"e": "Q2", "prop": "P127", "cible": "Q4", "part": "0.2", "fin": "2021-01-01T00:00:00Z"},
        # Q3 détenue par une personne, part non chiffrée
        {"e": "Q3", "prop": "P127", "cible": "Q5"},
    ],
    "infos": {
        "Q1": {"nomfr": "Éditions Exemple", "description": "maison d'édition française"},
        "Q2": {"nomfr": "Groupe Mère", "siren": "602060147", "pays": "France"},
        "Q3": {"nomfr": "Tête SA", "pays": "Luxembourg"},
        "Q4": {"nomfr": "Ancien Actionnaire"},
        "Q5": {"nomfr": "Jeanne Exemple", "humain": "oui"},
    },
    "sirens": {"349163162": [{"qid": "Q9", "nom": "Groupe Le Monde"}]},
}


@pytest.fixture
def w(tmp_path):
    chemin = tmp_path / "extraction.json"
    chemin.write_text(json.dumps(EXTRACTION), encoding="utf-8")
    return wikidata.normaliser_source(chemin, CONFIG)


def test_identifiants_et_liens(w):
    ids = {e.identifiants["qid"]: e.id for e in w["entites"]}
    assert ids["Q1"] == "organisation:wikidata-Q1"
    assert ids["Q2"] == "organisation:siren-602060147"
    assert ids["Q5"] == "personne:wikidata-Q5"
    liens = {(l.de, l.vers): l for l in w["liens"]}
    assert ("organisation:wikidata-Q4", "organisation:siren-602060147") not in liens  # close
    mere = liens[("organisation:siren-602060147", "organisation:wikidata-Q1")]
    assert mere.nature == "controle" and mere.part_min is None
    assert mere.valeur_brute == "société mère, depuis 1954 (Wikidata)"
    tete = liens[("organisation:wikidata-Q3", "organisation:siren-602060147")]
    assert (tete.part_min, tete.part_max, tete.date) == (66.53, 66.53, "2024-12-18")
    assert "https://exemple.org/source" in tete.ids_source
    assert next(e for e in w["entites"] if e.id == "organisation:wikidata-Q3").attributs["wikidata"]["pays"] == "Luxembourg"


def mdiplo_minimal():
    src = Source("mdiplo", "m", "p", "u", "l", "lu", "a", "2024-12-17", "x", "v", "u")
    return {"source": src, "avertissements": [],
            "entites": [Entite("organisation:groupe-mere", "Groupe Mère", "organisation", sources=["mdiplo"]),
                        Entite("personne:jeanne-exemple", "Jeanne Exemple", "personne", sources=["mdiplo"]),
                        Entite("personne:autre", "Autre", "personne", sources=["mdiplo"]),
                        Entite("organisation:groupe-le-monde", "Groupe Le Monde", "organisation", sources=["mdiplo"])],
            "liens": [Lien("m1", "personne:autre", "organisation:groupe-mere", "capital", 50.0, 50.0,
                           "égal à", "50 %", "2024-12-17", "mdiplo")],
            "faits": []}


def test_fusion_sources_cote_a_cote(w):
    regles = {"mdiplo_sirene": {"surs": {"organisation:groupe-mere": "602060147"},
                                "a_confirmer": {"organisation:groupe-le-monde": "349163162"}},
              "wikidata": {"Q5": "personne:jeanne-exemple"}}
    f = fusion.fusionner(mdiplo_minimal(), None, regles, wikidata=w)
    ids = {e.id: e for e in f["entites"]}
    mere = ids["organisation:siren-602060147"]  # mdiplo et Wikidata : une seule fiche
    assert mere.nom == "Groupe Mère" and set(mere.sources) == {"mdiplo", "wikidata"}
    assert mere.identifiants["qid"] == "Q2"
    assert "personne:wikidata-Q5" not in ids  # rapprochée de la personne de mdiplo
    paires = {(l.de, l.vers): l.source for l in f["liens"]}
    # la mère a déjà des détenteurs (mdiplo) : Tête SA donnée à côté, pas dans la chaîne
    assert ("organisation:wikidata-Q3", "organisation:siren-602060147") not in paires
    (cote,) = [x for x in f["faits"] if x.nature == "detenteurs_wikidata"]
    assert cote.entite == "organisation:siren-602060147"
    assert cote.texte == "Détenteurs selon Wikidata : Tête SA (66,53 %, au 18/12/2024)."
    # ailleurs, les liens de Wikidata entrent dans la chaîne
    assert paires[("organisation:siren-602060147", "organisation:wikidata-Q1")] == "wikidata"
    assert paires[("personne:jeanne-exemple", "organisation:wikidata-Q3")] == "wikidata"
    # SIREN douteux confirmé par Wikidata (même SIREN, nom concordant)
    assert "organisation:siren-349163162" in ids
    assert any("confirmé par Wikidata" in j for j in f["journal"])


def test_rapprochement_wikidata_vers_entite_inconnue(w):
    with pytest.raises(fusion.RapprochementManquant, match="entité inconnue"):
        fusion.fusionner(mdiplo_minimal(), None, {"wikidata": {"Q5": "personne:inconnue"}}, wikidata=w)


def test_proposer_noms_identiques(w):
    texte = fusion.proposer_wikidata(mdiplo_minimal(), w, {})
    assert "Q5: personne:jeanne-exemple  # nom identique" in texte


# --- enseignes ----------------------------------------------------------------------

def _el(qid, label, alias=(), p31=(), p17=(), **props):
    """Élément Wikidata minimal (wbgetentities)."""
    def decl(p, vals):
        return [{"rank": "normal", "mainsnak": {"datavalue": {"value": {"id": v} if v.startswith("Q") else v}}}
                for v in vals]
    claims = {"P31": decl("P31", p31), "P17": decl("P17", p17),
              **{p: decl(p, v) for p, v in props.items()}}
    return {"id": qid, "labels": {"fr": {"value": label}},
            "aliases": {"fr": [{"value": a} for a in alias]}, "claims": claims}


def test_cle_enseigne_exacte_sans_ponctuation():
    from eticalsearch.normalisation import cle_enseigne
    assert cle_enseigne("E.Leclerc") == cle_enseigne("E LECLERC") == cle_enseigne("e-leclerc") == "eleclerc"
    assert cle_enseigne("Intermarché") == "intermarche"
    assert cle_enseigne("Nature & Découvertes") != cle_enseigne("Nature et Découvertes")


def test_enseignes_sirene_seuil_et_forme_ecrite():
    magasins = [Entite(f"organisation:siren-{i:09d}", f"SAS DISTRIB {i}", "organisation",
                       alias=["INTERMARCHE" if i else "Intermarché", "SARL"]) for i in range(4)]
    tete = Entite("organisation:siren-999999999", "INTERMARCHE", "organisation", alias=["INTERMARCHE"])
    noms = wikidata.enseignes_sirene(magasins + [tete], seuil=3)
    assert noms == {"intermarche": "INTERMARCHE"}  # forme juridique écartée, nom propre non compté
    assert wikidata.enseignes_sirene(magasins, seuil=5) == {}


def test_eligible_et_choix():
    ch, so = {"Q507619", "Q18043413"}, {"Q43229"}
    fr = _el("Q1", "Intermarché", p31=["Q18043413"], p17=["Q142"], P127=["Q2"])
    etranger_chaine = _el("Q3", "Lidl", p31=["Q507619"], p17=["Q183"], P749=["Q4"])
    societe_fr = _el("Q9", "Biocoop", p31=["Q43229"], p17=["Q142"], P1616=["382891752"])
    compagnie = _el("Q5", "Norwegian", alias=["NOZ"], p31=["Q43229"], p17=["Q20"], P749=["Q6"])
    labo = _el("Q6", "CDM", p31=["Q30262206"], p17=["Q142"], P749=["Q7"])
    muet = _el("Q7", "Maison de la Presse", p31=["Q43229"], p17=["Q142"])
    personne = _el("Q8", "Krys", p31=["Q5"], p17=["Q142"], P1616=["123456789"])
    assert wikidata.eligible(fr, ch, so) and wikidata.eligible(etranger_chaine, ch, so)
    assert wikidata.eligible(societe_fr, ch, so)
    assert not wikidata.eligible(compagnie, ch, so)   # société, mais pas française
    assert not wikidata.eligible(labo, ch, so)        # français, mais ni chaîne ni société
    assert not wikidata.eligible(muet, ch, so)        # rien sur sa détention
    assert not wikidata.eligible(personne, ch, so)
    # la marque exploitée par la société de même nom : la marque est gardée
    marque = _el("Q10", "Yves Rocher", p31=["Q431289"], p17=["Q142"], P137=["Q11"])
    societe = _el("Q11", "Yves Rocher", p17=["Q142"], P749=["Q12"], P1616=["808529184"])
    assert wikidata.choisir({"Q10": marque, "Q11": societe}) == (["Q10"], None)
    # deux éléments sans lien : le seul français
    assert wikidata.choisir({"Q1": _el("Q1", "Netto", p17=["Q142"], P749=["Q9"]),
                             "Q2": _el("Q2", "Netto", p17=["Q35"], P127=["Q9"])}) == (["Q1"], None)
    # deux français sans lien : aucun
    retenus, doute = wikidata.choisir({"Q1": _el("Q1", "Champion", p17=["Q142"], P749=["Q8"]),
                                       "Q2": _el("Q2", "Champion", p17=["Q142"], P127=["Q9"])})
    assert retenus == [] and "2 éléments" in doute


class FauxWikidata:
    """Répond à wbsearchentities et wbgetentities à partir d'éléments donnés."""

    def __init__(self, elements):
        self.elements, self.appels = elements, []

    def __call__(self, **p):
        self.appels.append(p["action"])
        if p["action"] == "wbsearchentities":
            mot = p["search"].casefold()
            return {"search": [{"id": q} for q, e in self.elements.items()
                               if mot[:4] in e["labels"]["fr"]["value"].casefold()]}
        if p["action"] == "wbgetentities":
            return {"entities": {q: self.elements.get(q, {"missing": ""}) for q in p["ids"].split("|")}}
        raise AssertionError(p)


def test_extraire_puis_normaliser_enseignes(tmp_path):
    elements = {
        "Q101": _el("Q101", "Intermarché", p31=["Q18043413"], p17=["Q142"], P127=["Q102"]),
        "Q102": _el("Q102", "Groupement Mousquetaires", p17=["Q142"], P1616=["789169323"]),
        "Q103": _el("Q103", "Interflora", p17=["Q142"], P127=["Q102"]),  # trouvé par la recherche, autre nom
        "Q142": _el("Q142", "France"),
        "Q120": _el("Q120", "Fnac", p31=["Q507619"], p17=["Q142"], P749=["Q121"], P137=["Q122"]),
        "Q121": _el("Q121", "Fnac Darty", p17=["Q142"], P1616=["055800296"]),
        "Q122": _el("Q122", "Fnac Darty Participations et Services", p17=["Q142"], P749=["Q123"]),
        "Q123": _el("Q123", "Tête lointaine"),
    }
    faux = FauxWikidata(elements)
    x = wikidata.extraire_enseignes({"chaines": ["Q507619", "Q18043413"], "profondeur_max": 6},
                                    {"intermarche": "INTERMARCHE", "fnac": "FNAC"}, faux)
    assert x["enseignes"] == {"intermarche": ["Q101"], "fnac": ["Q120"]}
    # l'exploitant (P137) n'est suivi que pour l'enseigne, pas pour ses détenteurs
    props = {(d["e"], d["prop"], d["cible"]) for d in x["declarations"]}
    assert ("Q120", "P137", "Q122") in props and ("Q122", "P749", "Q123") in props
    ens = tmp_path / "enseignes.json"
    ens.write_text(json.dumps(x), encoding="utf-8")
    edit = tmp_path / "extraction.json"
    edit.write_text(json.dumps(EXTRACTION), encoding="utf-8")
    w = wikidata.normaliser_source(edit, CONFIG, ens)
    ids = {e.id: e for e in w["entites"]}
    inter = ids["organisation:wikidata-Q101"]
    assert inter.attributs["wikidata"]["enseigne_de"] == ["intermarche"]
    assert "maison_edition" not in inter.attributs["wikidata"]
    assert inter.nom == "Intermarché"
    assert "organisation:siren-602060147" in ids  # l'extraction des éditeurs est toujours là
    liens = {(l.de, l.vers): l for l in w["liens"]}
    assert liens[("organisation:siren-789169323", "organisation:wikidata-Q101")].qualificatif == "propriétaire"
    assert liens[("organisation:wikidata-Q122", "organisation:wikidata-Q120")].valeur_brute == "exploitant (Wikidata)"
    assert w["enseignes"] == {"intermarche": ["organisation:wikidata-Q101"], "fnac": ["organisation:wikidata-Q120"]}


def test_telecharger_enseignes_reutilise_si_noms_couverts(tmp_path):
    from datetime import date
    dossier = tmp_path / "wikidata" / date.today().isoformat()
    dossier.mkdir(parents=True)
    (dossier / "enseignes.json").write_text(json.dumps({"noms_cherches": ["fnac", "intermarche"]}))
    config = {"enseignes": {"chaines": []}, "reutiliser_jours": 7}
    jamais = lambda **p: (_ for _ in ()).throw(AssertionError("pas d'appel attendu"))
    assert wikidata.telecharger_enseignes(config, tmp_path, {"fnac": "FNAC"}, jamais) == dossier / "enseignes.json"
    # import sans Sirene : la dernière extraction, sans rien demander
    assert wikidata.telecharger_enseignes(config, tmp_path, {}, jamais) == dossier / "enseignes.json"
    # un nom nouveau : nouvelle extraction
    faux = FauxWikidata({})
    wikidata.telecharger_enseignes(config, tmp_path, {"biocoop": "BIOCOOP"}, faux)
    assert "wbsearchentities" in faux.appels


# --- sociétés de droit étranger nommées au registre (23/12/2026) ----------------------

def _resume(meres=(), dirigeants=()):
    return {"siren": "123456789", "dirigeants": list(dirigeants),
            "comptes_lus": [{"date_cloture": "2025-12-31", "meres": list(meres)}]}


def test_meres_etrangeres_lues_dans_le_registre():
    resumes = [
        _resume(meres=[{"genre": "consolidante", "nom": "action holding bv", "siren": None, "siren_nom": None},
                       # française retrouvée par le nom : pas cherchée
                       {"genre": "capital", "nom": "danone", "siren": None, "siren_nom": "552032534"},
                       # sans forme étrangère : la chaîne s'arrête, rien à chercher
                       {"genre": "consolidante", "nom": "inconnue", "siren": None, "siren_nom": None}],
                dirigeants=[{"type": "societe", "nom": "Mere Holding Limited", "siren": None, "role": "73"},
                            {"type": "societe", "nom": "AUDIT SANS SIREN", "siren": None, "role": "71"},
                            {"type": "societe", "nom": "FRANCAISE", "siren": "111222333", "role": "73"},
                            {"type": "personne", "nom": "Dupont", "role": "73"}]),
        _resume(meres=[{"genre": "consolidante", "nom": "Action Holding B.V.", "siren": None}]),  # même nom
    ]
    roles = {"71": {"controle": True}, "73": {}}
    assert wikidata.meres_etrangeres(resumes, roles) == {"actionholding": "action holding bv",
                                                         "mereholding": "Mere Holding Limited"}


def test_extraire_meres_nom_exact_sinon_rien(tmp_path):
    elements = {
        "Q200": _el("Q200", "Action Holding B.V.", p17=["Q55"], P127=["Q201"]),
        "Q201": _el("Q201", "3i Group", p17=["Q145"]),
        "Q202": _el("Q202", "Action Holdings Corp", P127=["Q201"]),         # autre nom : écarté
        # deux éléments de même nom, sans lien entre eux : aucun
        "Q300": _el("Q300", "Mere Holding Ltd", P749=["Q9"]),
        "Q301": _el("Q301", "Mere Holding", alias=["Mere Holding Limited"], P127=["Q8"]),
        "Q400": _el("Q400", "Muette GmbH"),                                  # rien sur sa détention
        "Q500": _el("Q500", "Personne SA", p31=["Q5"], P127=["Q201"]),       # une personne
    }
    faux = FauxWikidata(elements)
    x = wikidata.extraire_meres({"profondeur_max": 6}, {
        "actionholding": "action holding bv", "mereholding": "Mere Holding Limited",
        "muette": "muette gmbh", "personne": "personne sa"}, faux)
    assert x["meres"] == {"actionholding": ["Q200"]}
    assert set(x["doutes"]) == {"mereholding"} and x["sans_detenteur"] == ["muette"]
    assert ("Q200", "P127", "Q201") in {(d["e"], d["prop"], d["cible"]) for d in x["declarations"]}
    mer = tmp_path / "meres_etrangeres.json"
    mer.write_text(json.dumps(x), encoding="utf-8")
    edit = tmp_path / "extraction.json"
    edit.write_text(json.dumps(EXTRACTION), encoding="utf-8")
    w = wikidata.normaliser_source(edit, CONFIG, None, mer)
    ids = {e.id: e for e in w["entites"]}
    assert ids["organisation:wikidata-Q200"].attributs["wikidata"]["mere_etrangere_de"] == ["actionholding"]
    (l,) = [l for l in w["liens"] if l.vers == "organisation:wikidata-Q200"]
    assert (l.de, l.source, l.valeur_brute) == ("organisation:wikidata-Q201", "wikidata", "propriétaire (Wikidata)")
    assert w["meres_etrangeres"] == {"actionholding": ["organisation:wikidata-Q200"]}
    assert any(a.startswith("société étrangère « mereholding »") for a in w["avertissements"])
    assert "organisation:siren-602060147" in ids  # l'extraction des éditeurs est toujours là


def test_telecharger_meres_reutilise_si_noms_couverts(tmp_path):
    from datetime import date
    dossier = tmp_path / "wikidata" / date.today().isoformat()
    dossier.mkdir(parents=True)
    (dossier / "meres_etrangeres.json").write_text(json.dumps({"noms_cherches": ["actionholding"]}))
    config = {"reutiliser_jours": 7}
    jamais = lambda **p: (_ for _ in ()).throw(AssertionError("pas d'appel attendu"))
    attendu = dossier / "meres_etrangeres.json"
    assert wikidata.telecharger_meres(config, tmp_path, {"actionholding": "action holding bv"}, jamais) == attendu
    assert wikidata.telecharger_meres(config, tmp_path, {}, jamais) == attendu  # registre vide : la dernière
    faux = FauxWikidata({})
    wikidata.telecharger_meres(config, tmp_path, {"autre": "autre gmbh"}, faux)
    assert "wbsearchentities" in faux.appels
