"""Tête de réseau d'une enseigne d'après Wikidata (sans Elasticsearch : faux client)."""

from eticalsearch.reseau import reseau


class FauxES:
    def __init__(self, entites, liens):
        self.entites = {e["id"]: e for e in entites}
        self.liens = liens

    def search(self, index, query, size, _source=None):
        if index.endswith("liens"):
            f = {k: v for c in query["bool"]["filter"] for k, v in c["term"].items()}
            hits = [l for l in self.liens if l["vers"] == f["vers"] and l["source"] == f["source"]]
        else:
            cles = set(query["terms"]["attributs.wikidata.enseigne_de"])
            hits = [e for e in self.entites.values()
                    if cles & set(e.get("attributs", {}).get("wikidata", {}).get("enseigne_de", []))]
        return {"hits": {"hits": [{"_source": h} for h in hits[:size]]}}

    def mget(self, index, ids, _source=None):
        return {"docs": [{"_id": i, "found": i in self.entites, "_source": self.entites.get(i)} for i in ids]}


def E(id, nom, enseigne_de=None, qid=None):
    return {"id": id, "nom": nom, "identifiants": {"qid": qid} if qid else {},
            "attributs": {"wikidata": {"enseigne_de": enseigne_de}} if enseigne_de else {}}


def L(de, vers, qualif="propriétaire", source="wikidata"):
    return {"de": de, "vers": vers, "qualificatif": qualif, "source": source}


ENTITES = [
    E("organisation:wikidata-Q3153200", "Intermarché", ["intermarche"], "Q3153200"),
    E("organisation:siren-789169323", "Groupement Mousquetaires"),
    E("organisation:siren-552018020", "MONOPRIX", ["monoprix"], "Q3321241"),
    E("organisation:siren-554501171", "Plesio"),
    E("organisation:a", "A"), E("organisation:b", "B"), E("personne:x", "X"),
]
LIENS = [
    L("organisation:siren-789169323", "organisation:wikidata-Q3153200"),
    L("organisation:siren-554501171", "organisation:siren-552018020", "société mère"),
    L("organisation:a", "organisation:siren-554501171"),
    L("organisation:b", "organisation:siren-554501171"),
    L("personne:x", "organisation:a"),  # au-delà d'un niveau à plusieurs détenteurs : non suivi
    L("personne:x", "organisation:siren-789169323", source="mdiplo"),  # autre source : pas ici
]


def test_reseau_remonte_tant_qu_un_seul_detenteur():
    es = FauxES(ENTITES, LIENS)
    (r,) = reseau(es, ["INTERMARCHE", "INTERMARCHE SUPER"])
    assert r["enseigne"] == {"id": "organisation:wikidata-Q3153200", "nom": "Intermarché",
                             "qid": "Q3153200", "forme": "INTERMARCHE"}
    assert r["chaine"] == [[{"id": "organisation:siren-789169323", "nom": "Groupement Mousquetaires",
                             "qualificatif": "propriétaire"}]]
    assert r["source"] == "wikidata"
    (m,) = reseau(es, ["Monoprix"])
    assert [[d["nom"] for d in niveau] for niveau in m["chaine"]] == [["Plesio"], ["A", "B"]]


def test_reseau_nom_exact_seulement():
    es = FauxES(ENTITES, LIENS)
    assert reseau(es, ["INTERMARCH"]) == []
    assert reseau(es, ["Inter-Marché"])[0]["enseigne"]["nom"] == "Intermarché"  # ponctuation, accents
    assert reseau(es, []) == []


def test_reseau_trop_d_elements_rien():
    es = FauxES([E(f"organisation:{i}", "Champion", ["champion"]) for i in range(4)], [])
    assert reseau(es, ["CHAMPION"]) == []


def test_reseau_cooperatif_relu_sans_element_wikidata():
    from pathlib import Path
    from eticalsearch.reseau import charger_reseaux
    reseaux = charger_reseaux(Path(__file__).resolve().parents[1] / "config")
    es = FauxES(ENTITES + [E("organisation:siren-304602956", "COOPERATIVE U")], [])
    (r,) = reseau(es, ["SUPER U"], reseaux=reseaux)
    assert r["source"] == "relu" and r["enseigne"]["nom"] == "Magasins U (Système U)"
    assert [d["nom"] for d in r["chaine"][0]] == ["COOPERATIVE U"]
    assert "coopérative" in r["structure"].lower()
    (l,) = reseau(es, ["E.LECLERC", "CENTRE LECLERC"], reseaux=reseaux)
    assert l["chaine"][0][0]["id"] == "organisation:siren-642007991"
    # forme approchée : rien
    assert reseau(es, ["SUPER UNIVERS"], reseaux=reseaux) == []
