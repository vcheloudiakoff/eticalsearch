"""Import des sanctions de l'Autorité de la concurrence (Licence Ouverte 2.0),
d'après le fichier de métadonnées des décisions publiées depuis 1988
(`metadata-publications-adlc.csv`, 2,4 Mo, data.gouv.fr). Mesure préalable :
docs/mesure-reproches-officiels.md.

Le fichier donne, par décision : numéro, date, objet (« relative à des
pratiques mises en œuvre dans le secteur… »), entreprises concernées, lien et
montant des sanctions (total de la décision, pas par entreprise). Les
« entreprises concernées » comprennent parfois les plaignants ou des sociétés
mises hors de cause : la liste seule ne dit pas qui est sanctionné.

Règle retenue, sans lire le texte des décisions : une décision contentieuse
(numéro « AA-D-NN ») avec un montant de sanction et **une seule** entreprise
concernée ; cette entreprise est rattachée par son nom exact, s'il n'est
porté que par une société de la base créée avant la décision
(imports/rattachement.py). Les
décisions qui citent plusieurs entreprises ne sont pas importées (la
répartition des sanctions n'est écrite que dans le dispositif, en texte libre,
de formes trop variées pour être lue sans erreur) ; elles sont comptées dans
le rapport.
"""

from __future__ import annotations

import ast
import csv
import re
from collections import Counter
from datetime import date, datetime, timezone
from pathlib import Path

from ..modele import Fait, Source
from ..normalisation import nettoyer
from .cnil import euros
from .rappelconso import date_fr
from .rattachement import Societes
from .telechargement import sha256, telecharger

SOURCE_ID = "concurrence"
NATURE = "sanction_concurrence"
FICHIER = "metadata-publications-adlc.csv"
CONTENTIEUX = re.compile(r"^\d{2}-D-\d+$")


def telecharger_source(config: dict, dossier_raw: Path, aujourd_hui: date | None = None) -> tuple[Path, dict]:
    """Fichier de `date_extraction`, sinon le dernier téléchargé s'il a moins
    de `reutiliser_jours` jours, sinon celui du jour (publié chaque semaine)."""
    dossier = dossier_raw / SOURCE_ID
    jour = str(config.get("date_extraction") or "")
    if not jour:
        aujourd_hui = aujourd_hui or date.today()
        garder = int(config.get("reutiliser_jours", 7))
        deja = sorted((p.parent.name for p in dossier.glob(f"*/{FICHIER}")), reverse=True)
        recents = [j for j in deja if (aujourd_hui - date.fromisoformat(j)).days < garder]
        jour = recents[0] if recents else aujourd_hui.isoformat()
    chemin = telecharger(config["url_telechargement"], dossier / jour / FICHIER, config.get("sha256"))
    return chemin, {**config, "date_extraction": jour}


def _liste(v: str) -> list[str]:
    try:
        x = ast.literal_eval(v or "[]")
    except (ValueError, SyntaxError):
        return []
    return [nettoyer(str(n)) for n in x if nettoyer(str(n))] if isinstance(x, list) else []


def _montant(v: str) -> int | None:
    try:
        n = float((v or "").strip())
    except ValueError:
        return None
    return int(round(n)) if n > 0 else None


def lire(chemin: Path) -> list[dict]:
    with chemin.open(encoding="utf-8-sig", newline="") as f:
        return [{
            "id": nettoyer(l.get("id_decision") or ""),
            "objet": nettoyer(l.get("sous_titre") or ""),
            "date": (l.get("date_decision_datetime") or "")[:10],
            "entreprises": _liste(l.get("entreprises_concernees")),
            "url": (l.get("url_site") or "").strip() or None,
            "montant": _montant(l.get("Montant sanction")),
        } for l in csv.DictReader(f)]


def mettre_en_forme(d: dict, nom: str) -> str:
    objet = f", {d['objet'].rstrip('.')}" if d["objet"] else ""
    return (f"Décision n° {d['id']} du {date_fr(d['date'])} de l'Autorité de la concurrence{objet} : "
            f"sanction pécuniaire de {euros(d['montant'])}. Seule entreprise concernée selon les "
            f"métadonnées publiées par l'Autorité : « {nom} ».")


def construire_source(config: dict, date_consultation: str, version: str) -> Source:
    return Source(
        id=SOURCE_ID, nom=config["nom"], producteur=config["producteur"], url=config["url"],
        licence=config["licence"], licence_url=config["licence_url"],
        attribution=config["attribution"], date_donnees=config["date_extraction"],
        date_consultation=date_consultation, version=version,
        url_telechargement=config["url_telechargement"], note=config.get("note"),
    )


def normaliser_source(chemin: Path, config: dict, date_consultation: str | None = None) -> dict:
    date_consultation = date_consultation or datetime.now(timezone.utc).isoformat(timespec="seconds")
    version = config.get("sha256") or sha256(chemin)
    return {"source": construire_source(config, date_consultation, version), "decisions": lire(chemin)}


def relier(lu: dict, societes: Societes) -> dict:
    faits, compte, non_rattachees = [], Counter(), []
    for d in lu["decisions"]:
        if not CONTENTIEUX.match(d["id"]) or not d["montant"] or not d["date"]:
            continue
        compte["decisions_avec_sanction"] += 1
        if len(d["entreprises"]) != 1:
            compte["plusieurs_entreprises" if d["entreprises"] else "sans_entreprise"] += 1
            continue
        nom = d["entreprises"][0]
        eid, n = societes.nom(nom, d["date"])
        if eid is None:
            compte["non_rattachees"] += 1
            non_rattachees.append(f"{d['id']} : {nom}" + (f" ({n} sociétés de ce nom)" if n > 1 else ""))
            continue
        compte["faits"] += 1
        faits.append(Fait(
            id=f"{SOURCE_ID}:{d['id']}:{eid.rsplit('-', 1)[1]}", entite=eid, theme="juridique",
            nature=NATURE, date=d["date"], texte=mettre_en_forme(d, nom), source=SOURCE_ID,
            url=d["url"], references=[{"libelle": nom, "entites": [eid]}]))
    return {"source": lu["source"], "faits": faits, "compte": compte, "non_rattachees": non_rattachees}
