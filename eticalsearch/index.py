"""Index Elasticsearch : réglages, mappings, écriture.

Quatre index : entites, liens, faits, sources. Chaque import écrit dans des
index neufs datés (ex. entites-20261218t101500) puis bascule les alias
`entites`, `liens`… d'un coup : la lecture ne voit jamais un index à moitié
rempli, et rejouer un import ne laisse pas de restes.
"""

from __future__ import annotations

import os
from datetime import datetime, timezone

from elasticsearch import Elasticsearch, helpers

PREFIXE = os.environ.get("ES_PREFIXE", "")

ANALYSE = {
    "char_filter": {
        # « L’Équipe » → « LÉquipe » : on retire tout ce qui n'est ni lettre ni chiffre
        "sans_separateurs": {"type": "pattern_replace", "pattern": "[^\\p{L}\\p{N}]", "replacement": ""},
    },
    "filter": {
        "elision_fr": {
            "type": "elision",
            "articles_case": True,
            "articles": ["l", "m", "t", "qu", "n", "s", "j", "d", "c",
                         "jusqu", "quoiqu", "lorsqu", "puisqu"],
        },
        "racine_fr": {"type": "stemmer", "language": "light_french"},
    },
    "analyzer": {
        # accents, casse, élisions ; pas de racinisation (pour la recherche floue)
        "pliage": {
            "tokenizer": "standard",
            "filter": ["elision_fr", "lowercase", "asciifolding"],
        },
        # nom entier collé, sans espaces ni ponctuation : « lemonde », « bfmtv »
        "colle": {
            "tokenizer": "keyword",
            "char_filter": ["sans_separateurs"],
            "filter": ["lowercase", "asciifolding"],
        },
        "francais": {
            "tokenizer": "standard",
            "filter": ["elision_fr", "lowercase", "asciifolding", "racine_fr"],
        },
    },
    "normalizer": {
        "pliage": {"type": "custom", "filter": ["lowercase", "asciifolding"]},
    },
}

_NOM = {
    "type": "text",
    "analyzer": "pliage",
    "fields": {
        "exact": {"type": "keyword", "normalizer": "pliage"},
        "fr": {"type": "text", "analyzer": "francais"},
        "colle": {"type": "text", "analyzer": "colle"},
    },
}

MAPPINGS = {
    "entites": {
        "dynamic": "strict",
        "properties": {
            "id": {"type": "keyword"},
            "nom": _NOM,
            "alias": _NOM,
            "genre": {"type": "keyword"},
            "identifiants": {
                "properties": {k: {"type": "keyword"} for k in ("qid", "siren", "lei", "ean")}
            },
            "attributs": {"type": "flattened"},
            "sources": {"type": "keyword"},
        },
    },
    "liens": {
        "dynamic": "strict",
        "properties": {
            "id": {"type": "keyword"},
            "de": {"type": "keyword"},
            "vers": {"type": "keyword"},
            "nature": {"type": "keyword"},
            "part_min": {"type": "float"},
            "part_max": {"type": "float"},
            "qualificatif": {"type": "keyword"},
            "valeur_brute": {"type": "keyword"},
            "date": {"type": "date"},
            "source": {"type": "keyword"},
            "ids_source": {"type": "keyword"},
            "part_possible": {"type": "float"},
            "remarque": {"type": "text", "index": False},
        },
    },
    "faits": {
        "dynamic": "strict",
        "properties": {
            "id": {"type": "keyword"},
            "entite": {"type": "keyword"},
            "theme": {"type": "keyword"},
            "nature": {"type": "keyword"},
            "date": {"type": "date"},
            "texte": {"type": "text", "analyzer": "francais"},
            "source": {"type": "keyword"},
            "references": {
                "properties": {
                    "libelle": {"type": "keyword"},
                    "entites": {"type": "keyword"},
                }
            },
            "url": {"type": "keyword", "index": False},
        },
    },
    "sources": {
        "dynamic": "strict",
        "properties": {
            **{k: {"type": "keyword"} for k in (
                "id", "nom", "producteur", "url", "licence", "licence_url",
                "version", "url_telechargement")},
            "attribution": {"type": "text", "index": False},
            "note": {"type": "text", "index": False},
            "date_donnees": {"type": "date"},
            "date_consultation": {"type": "date"},
        },
    },
}


def client() -> Elasticsearch:
    return Elasticsearch(os.environ.get("ES_URL", "http://localhost:9200"), request_timeout=60)


def ecrire(es: Elasticsearch, donnees: dict[str, list[dict]], prefixe: str = PREFIXE) -> dict[str, int]:
    """Remplit un index neuf par collection, puis bascule tous les alias d'un coup.

    Si une écriture échoue, les index neufs sont supprimés et les alias
    restent sur l'import précédent : jamais de mélange de deux imports.
    """
    horodatage = datetime.now(timezone.utc).strftime("%Y%m%dt%H%M%S%f")
    neufs: dict[str, str] = {}
    comptes: dict[str, int] = {}
    try:
        for nom, mapping in MAPPINGS.items():
            neuf = f"{prefixe}{nom}-{horodatage}"
            es.indices.create(
                index=neuf,
                settings={"number_of_shards": 1, "number_of_replicas": 0, "analysis": ANALYSE},
                mappings=mapping,
            )
            neufs[nom] = neuf
            actions = ({"_index": neuf, "_id": d["id"], "_source": d} for d in donnees.get(nom, []))
            # un seul rafraîchissement à la fin (par paquet, c'est ~1 s chacun)
            comptes[nom], _ = helpers.bulk(es, actions, raise_on_error=True, chunk_size=2000)
            es.indices.refresh(index=neuf)
    except Exception:
        if neufs:
            es.indices.delete(index=",".join(neufs.values()))
        raise

    actions_alias, anciens = [], []
    for nom, neuf in neufs.items():
        alias = f"{prefixe}{nom}"
        if es.indices.exists_alias(name=alias):
            anciens += list(es.indices.get_alias(name=alias).keys())
        actions_alias.append({"add": {"index": neuf, "alias": alias}})
    actions_alias += [{"remove_index": {"index": a}} for a in anciens]
    es.indices.update_aliases(actions=actions_alias)  # atomique
    return comptes
