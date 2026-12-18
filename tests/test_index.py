"""Écriture dans Elasticsearch (ignoré si aucun Elasticsearch ne répond).

Lancer d'abord : docker compose up -d elasticsearch
"""

import pytest

from eticalsearch import index

PREFIXE = "test-eticalsearch-"


@pytest.fixture(scope="module")
def es():
    es = index.client()
    try:
        es.info()
    except Exception:
        pytest.skip("Elasticsearch injoignable")
    yield es
    restes = list(es.indices.get(index=f"{PREFIXE}*").keys())
    if restes:
        es.indices.delete(index=",".join(restes))


DONNEES = {
    "entites": [{"id": "media:l-equipe", "nom": "L’Équipe", "genre": "media", "alias": [],
                 "identifiants": {}, "attributs": {"mdiplo": {"Type": "Presse"}},
                 "sources": ["mdiplo"]}],
    "liens": [], "faits": [], "sources": [],
}


def test_rejouer_ne_laisse_pas_de_restes(es):
    index.ecrire(es, DONNEES, PREFIXE)
    index.ecrire(es, DONNEES, PREFIXE)
    assert len(es.indices.get_alias(name=f"{PREFIXE}entites")) == 1
    assert es.count(index=f"{PREFIXE}entites")["count"] == 1


def test_pliage_accents_et_elision(es):
    index.ecrire(es, DONNEES, PREFIXE)
    for q in ("equipe", "L'EQUIPE", "équipe"):
        r = es.search(index=f"{PREFIXE}entites", query={"match": {"nom": q}})
        assert r["hits"]["total"]["value"] == 1, q


def test_mapping_strict_refuse_champ_inconnu(es):
    avant = set(es.indices.get(index=f"{PREFIXE}*").keys())
    with pytest.raises(Exception):
        index.ecrire(es, {**DONNEES, "entites": [{**DONNEES["entites"][0], "note": "x"}]}, PREFIXE)
    # l'échec ne laisse pas d'index orphelin
    assert set(es.indices.get(index=f"{PREFIXE}*").keys()) == avant
