"""Import de « Médias français : qui possède quoi ? » (mdiplo, ODC-By 1.0).

Les entités sont désignées par leur nom dans les fichiers de liens : on
rapproche sur le nom exact à l'intérieur de cette base, sans autre
interprétation. Les liens n'ont ni date ni source propres : ils prennent la
date de la version du jeu de données.
"""

from __future__ import annotations

import csv
import re
from datetime import datetime, timezone
from pathlib import Path

from ..modele import Entite, Lien, Source
from ..normalisation import identifiant, nettoyer
from .telechargement import telecharger

SOURCE_ID = "mdiplo"

# fichier d'entités → (genre, colonne du nom)
FICHIERS_ENTITES = {
    "medias.tsv": ("media", "Nom"),
    "organisations.tsv": ("organisation", "nom"),
    "personnes.tsv": ("personne", "Nom"),
}
# fichier de liens → (genre de l'origine, genre de la cible)
FICHIERS_LIENS = {
    "organisation-media.tsv": ("organisation", "media"),
    "organisation-organisation.tsv": ("organisation", "organisation"),
    "personne-media.tsv": ("personne", "media"),
    "personne-organisation.tsv": ("personne", "organisation"),
}

_POURCENT = re.compile(r"^\s*(\d{1,3}(?:[.,]\d+)?)\s*%\s*$")


def lire_pourcentage(valeur: str) -> float:
    m = _POURCENT.match(valeur)
    if not m:
        raise ValueError(f"pourcentage illisible : {valeur!r}")
    p = float(m.group(1).replace(",", "."))
    if not 0 <= p <= 100:
        raise ValueError(f"pourcentage hors de [0, 100] : {valeur!r}")
    return p


def interpreter(qualificatif: str, valeur: str) -> tuple[str, float | None, float | None]:
    """(qualificatif, valeur) de mdiplo → (nature, part_min, part_max).

    Règles écrites dans docs/PLAN.md §1 ; tout autre qualificatif arrête
    l'import plutôt que d'être deviné.
    """
    q = qualificatif.strip()
    if q == "égal à":
        p = lire_pourcentage(valeur)
        return "capital", p, p
    if q == "supérieur à":
        return "capital", lire_pourcentage(valeur), 100.0
    if q == "inférieur à":
        return "capital", 0.0, lire_pourcentage(valeur)
    if q in ("contrôle", "participe"):
        if valeur.strip():
            raise ValueError(f"« {q} » accompagné d'une valeur inattendue : {valeur!r}")
        return ("controle" if q == "contrôle" else "participation"), None, None
    raise ValueError(f"qualificatif inconnu : {qualificatif!r}")


def _lire_tsv(chemin: Path) -> list[dict[str, str]]:
    with chemin.open(encoding="utf-8", newline="") as f:
        return [
            {k: (v or "") for k, v in ligne.items()}
            for ligne in csv.DictReader(f, delimiter="\t")
        ]


def telecharger_source(config: dict, dossier_raw: Path) -> Path:
    dossier = dossier_raw / SOURCE_ID / config["commit"]
    for nom in config["fichiers"]:
        url = f"https://raw.githubusercontent.com/{config['depot']}/{config['commit']}/{nom}"
        telecharger(url, dossier / nom)
    return dossier


def construire_source(config: dict, date_consultation: str) -> Source:
    return Source(
        id=SOURCE_ID,
        nom=config["nom"],
        producteur=config["producteur"],
        url=config["url"],
        licence=config["licence"],
        licence_url=config["licence_url"],
        attribution=config["attribution"],
        date_donnees=config["date_donnees"],
        date_consultation=date_consultation,
        version=config["commit"],
        url_telechargement=f"https://github.com/{config['depot']}/tree/{config['commit']}",
        note=config.get("note"),
    )


def normaliser_source(dossier: Path, config: dict, date_consultation: str | None = None) -> dict:
    """Lit les TSV et renvoie {source, entites, liens, avertissements}."""
    date_consultation = date_consultation or datetime.now(timezone.utc).isoformat(timespec="seconds")
    date = config["date_donnees"]
    avertissements: list[str] = []
    entites: dict[str, Entite] = {}
    par_nom: dict[tuple[str, str], str] = {}  # (genre, nom exact nettoyé) → id

    for fichier, (genre, colonne) in FICHIERS_ENTITES.items():
        for ligne in _lire_tsv(dossier / fichier):
            brut = ligne[colonne]
            nom = nettoyer(brut)
            if not nom:
                avertissements.append(f"{fichier} : ligne sans nom ignorée")
                continue
            eid = identifiant(genre, nom)
            if eid in entites:
                raise ValueError(f"{fichier} : deux noms donnent le même identifiant {eid}")
            attributs = {
                k: v.strip() for k, v in ligne.items() if k != colonne and v.strip()
            }
            if genre == "media" and "Disparu" in attributs:
                attributs["Disparu"] = attributs["Disparu"] == "checked"
            entite = Entite(id=eid, nom=nom, genre=genre, sources=[SOURCE_ID])
            if brut != nom:
                entite.alias.append(brut)
            if attributs:
                entite.attributs[SOURCE_ID] = attributs
            entites[eid] = entite
            par_nom[(genre, nom)] = eid

    liens: dict[str, Lien] = {}
    deja_vus: dict[tuple, str] = {}
    for fichier, (genre_de, genre_vers) in FICHIERS_LIENS.items():
        table = fichier.removesuffix(".tsv")
        for ligne in _lire_tsv(dossier / fichier):
            de_nom, vers_nom = nettoyer(ligne["origine"]), nettoyer(ligne["cible"])
            ids = []
            for genre, nom in ((genre_de, de_nom), (genre_vers, vers_nom)):
                eid = par_nom.get((genre, nom))
                if eid is None:
                    # Nom cité dans un lien mais absent du fichier d'entités :
                    # on crée l'entité, en le signalant.
                    eid = identifiant(genre, nom)
                    if eid in entites:
                        raise ValueError(f"{fichier} : {nom!r} entre en collision avec {eid}")
                    entites[eid] = Entite(id=eid, nom=nom, genre=genre, sources=[SOURCE_ID])
                    par_nom[(genre, nom)] = eid
                    avertissements.append(
                        f"{fichier} ligne {ligne['id']} : « {nom} » absent de {genre}s, entité créée"
                    )
                ids.append(eid)
            nature, pmin, pmax = interpreter(ligne["qualificatif"], ligne["valeur"])
            cle = (ids[0], ids[1], ligne["qualificatif"].strip(), ligne["valeur"].strip())
            if cle in deja_vus:
                liens[deja_vus[cle]].ids_source.append(ligne["id"])
                avertissements.append(
                    f"{fichier} ligne {ligne['id']} : doublon exact de {deja_vus[cle]}, fusionné"
                )
                continue
            lid = f"{SOURCE_ID}:{table}:{ligne['id']}"
            if lid in liens:  # même id d'origine, contenu différent
                lid = f"{lid}-{len(liens)}"
            liens[lid] = Lien(
                id=lid, de=ids[0], vers=ids[1], nature=nature,
                part_min=pmin, part_max=pmax,
                qualificatif=ligne["qualificatif"].strip(),
                valeur_brute=ligne["valeur"].strip(),
                date=date, source=SOURCE_ID, ids_source=[ligne["id"]],
            )
            deja_vus[cle] = lid
            if ligne.get("commentaire", "").strip():
                avertissements.append(
                    f"{fichier} ligne {ligne['id']} : commentaire non importé : {ligne['commentaire']!r}"
                )

    return {
        "source": construire_source(config, date_consultation),
        "entites": list(entites.values()),
        "liens": list(liens.values()),
        "faits": [],
        "avertissements": avertissements,
    }
