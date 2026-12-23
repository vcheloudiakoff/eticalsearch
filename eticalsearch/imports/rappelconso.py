"""Import de RappelConso (DGCCRF, DGAL, DGEC, DGPR ; Licence Ouverte 2.0) :
rappels de produits publiés sur rappel.conso.gouv.fr.

Jeu de données « RappelConso V2 - Rappels de produits »
(`rappelconso-v2-gtin-espaces`, data.economie.gouv.fr) : une ligne par
fiche de rappel, dans sa dernière version. Mesure préalable :
docs/mesure-reproches-officiels.md.

L'export est téléchargé avec les seuls champs utiles (environ 19 Mo pour
19 500 fiches), en JSON Lines compressé, et gardé dans
data/raw/rappelconso/<date>/ : relancer l'import le même jour rejoue les
mêmes fiches. Ni les images, ni les distributeurs, ni le numéro de contact ne
sont gardés (les distributeurs et contacts nomment parfois des personnes ou
des magasins précis).

La source ne nomme pas le fabricant : seulement la marque, le libellé et les
codes-barres (GTIN). Règles de rattachement, sans rien deviner :
1. produit : entité de la base dont `identifiants.ean` est l'un des
   codes-barres de la fiche (zéros de tête ignorés) ;
2. marque : entité `marque:<identifiant du nom>` déjà dans la base (créée par
   Open Food Facts), sauf pour les mentions qui ne sont pas des marques
   (« sans marque », « neutre »… : `marques_ignorees` de config/sources.yaml) ;
3. société : seulement par config/rapprochements.yaml (section
   `rappelconso_marques`, relue à la main). Le nom de marque n'est jamais
   comparé seul aux noms de sociétés : la mesure du 23/12/2026 a montré des
   rapprochements faux (« neutre », « jeep », « kia » → sociétés homonymes).
Aucune entité n'est créée : un rappel sans entité correspondante est
seulement compté dans le rapport.
"""

from __future__ import annotations

import gzip
import hashlib
import json
import re
import urllib.parse
from collections import Counter
from datetime import date, datetime, timezone
from pathlib import Path

from ..modele import Fait, Source
from ..normalisation import nettoyer, normaliser, slug
from .telechargement import telecharger

SOURCE_ID = "rappelconso"
NATURE = "rappel_produit"
CHAMPS = ("id,numero_fiche,numero_version,date_publication,nature_juridique_rappel,"
          "categorie_produit,sous_categorie_produit,marque_produit,modeles_ou_references,"
          "identification_produits,motif_rappel,risques_encourus,lien_vers_la_fiche_rappel,libelle")
FICHIER = "rappels.jsonl.gz"
MOTIF_MAX = 500

MOIS = ["janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août",
        "septembre", "octobre", "novembre", "décembre"]


# --- téléchargement -----------------------------------------------------------

def url_export(config: dict) -> str:
    return config["url_export"] + "?" + urllib.parse.urlencode({"select": CHAMPS})


def telecharger_source(config: dict, dossier_raw: Path, aujourd_hui: date | None = None
                       ) -> tuple[Path, dict]:
    """L'export à lire et la configuration datée qui va avec : celui de
    `date_extraction` s'il est renseigné, sinon le dernier téléchargé s'il a
    moins de `reutiliser_jours` jours, sinon celui du jour."""
    dossier = dossier_raw / SOURCE_ID
    if config.get("date_extraction"):
        jour = str(config["date_extraction"])
    else:
        aujourd_hui = aujourd_hui or date.today()
        garder = int(config.get("reutiliser_jours", 7))
        deja = sorted((p.parent.name for p in dossier.glob(f"*/{FICHIER}")), reverse=True)
        recents = [j for j in deja if (aujourd_hui - date.fromisoformat(j)).days < garder]
        jour = recents[0] if recents else aujourd_hui.isoformat()
    chemin = dossier / jour / FICHIER
    if not chemin.exists():
        brut = telecharger(url_export(config), dossier / jour / "rappels.jsonl")
        with brut.open("rb") as f, gzip.open(chemin.with_suffix(".part"), "wb") as g:
            g.write(f.read())
        chemin.with_suffix(".part").rename(chemin)
        brut.unlink()
    return chemin, {**config, "date_extraction": jour}


def lire(chemin: Path):
    with gzip.open(chemin, "rt", encoding="utf-8") as f:
        for ligne in f:
            if ligne.strip():
                yield json.loads(ligne)


# --- mise en forme ----------------------------------------------------------------

def date_fr(iso: str) -> str:
    d = date.fromisoformat(iso[:10])
    return f"{d.day}{'er' if d.day == 1 else ''} {MOIS[d.month - 1]} {d.year}"


def codes_barres(r: dict) -> list[str]:
    """GTIN de la fiche : premier champ de chaque ligne de `identification_produits`
    (« code$lot$type de date$date$ »), chiffres seulement, 8 à 14 chiffres."""
    lignes = r.get("identification_produits") or []
    if isinstance(lignes, str):
        lignes = [lignes]
    codes = []
    for l in lignes:
        for morceau in str(l).split("$", 1)[0].split():
            if morceau.isdigit() and 8 <= len(morceau) <= 14 and morceau not in codes:
                codes.append(morceau)
    return codes


def cle_ean(code: str) -> str:
    return code.lstrip("0")


def _phrase(texte: str, longueur: int | None = None) -> str:
    t = nettoyer(texte or "").rstrip(" .;")
    if longueur and len(t) > longueur:
        t = t[:longueur].rsplit(" ", 1)[0] + "…"
    return (t[:1].upper() + t[1:]) if t else ""


def europeen(r: dict) -> bool:
    """Alerte européenne Safety Gate relayée par RappelConso (fiches « rapex »)."""
    return (r.get("lien_vers_la_fiche_rappel") or "").rstrip("/").endswith("/rapex")


def mettre_en_forme(r: dict, gtin: str | None = None) -> str:
    """Texte factuel d'un rappel, tel que publié (la source est en minuscules)."""
    quoi = nettoyer(r.get("libelle") or r.get("modeles_ou_references") or "produit")
    debut = (f"Alerte européenne (Safety Gate) relayée par RappelConso le {date_fr(r['date_publication'])}"
             if europeen(r) else
             f"Rappel de produit publié sur RappelConso le {date_fr(r['date_publication'])}")
    morceaux = [f"{debut} (fiche {r['numero_fiche']}) : « {quoi} »"
                + (f", marque « {nettoyer(r['marque_produit'])} »" if r.get("marque_produit") else "")
                + (f", code-barres {gtin}" if gtin else "") + "."]
    categorie = " / ".join(nettoyer(c) for c in (r.get("categorie_produit"), r.get("sous_categorie_produit")) if c)
    if categorie:
        morceaux.append(f"Catégorie : {categorie}.")
    if r.get("motif_rappel"):
        morceaux.append(f"Motif : {_phrase(r['motif_rappel'], MOTIF_MAX)}.")
    if r.get("risques_encourus"):
        morceaux.append(f"Risques : {_phrase(' ; '.join(r['risques_encourus'].split('|')))}.")
    if r.get("nature_juridique_rappel"):
        morceaux.append(f"Rappel {nettoyer(r['nature_juridique_rappel'])}.")
    return " ".join(morceaux)


# --- normalisation -------------------------------------------------------------------

def construire_source(config: dict, date_consultation: str, version: str) -> Source:
    return Source(
        id=SOURCE_ID, nom=config["nom"], producteur=config["producteur"], url=config["url"],
        licence=config["licence"], licence_url=config["licence_url"],
        attribution=config["attribution"], date_donnees=config["date_extraction"],
        date_consultation=date_consultation, version=version,
        url_telechargement=config["url_export"], note=config.get("note"),
    )


def normaliser_source(chemin: Path, config: dict, date_consultation: str | None = None) -> dict:
    """Fiches lues, sans rattachement (voir `relier`)."""
    date_consultation = date_consultation or datetime.now(timezone.utc).isoformat(timespec="seconds")
    rappels = sorted(lire(chemin), key=lambda r: (r.get("date_publication") or "", str(r.get("id"))))
    empreinte = hashlib.sha256()
    for r in rappels:
        empreinte.update(f"{r.get('id')}:{r.get('numero_version')};".encode())
    return {"source": construire_source(config, date_consultation, empreinte.hexdigest()[:16]),
            "rappels": rappels}


def relier(lu: dict, entites: dict, config: dict, rapprochements: dict | None = None) -> dict:
    """Faits « rappel_produit » sur les produits, marques et sociétés connus.

    `entites` : identifiant → Entite de la base fusionnée ;
    `rapprochements` : marque telle qu'écrite (minuscules) → [entités], relu à la main."""
    ignorees = {re.sub(r"[^a-z0-9]+", "-", normaliser(m)).strip("-") for m in config.get("marques_ignorees") or []}
    regles = {nettoyer(k).casefold(): v or [] for k, v in (rapprochements or {}).items()}
    par_ean: dict[str, list[str]] = {}
    for e in entites.values():
        if e.identifiants.get("ean"):
            par_ean.setdefault(cle_ean(e.identifiants["ean"]), []).append(e.id)
    faits: dict[str, Fait] = {}
    compte = Counter()

    def ajouter(r: dict, eid: str, gtin: str | None = None, references=None):
        fid = f"{SOURCE_ID}:{r['numero_fiche']}:{eid}"
        if fid not in faits:
            faits[fid] = Fait(id=fid, entite=eid, theme="sanitaire", nature=NATURE,
                              date=r["date_publication"][:10], texte=mettre_en_forme(r, gtin),
                              source=SOURCE_ID, url=r.get("lien_vers_la_fiche_rappel"),
                              references=references or [])

    for r in lu["rappels"]:
        compte["rappels"] += 1
        rattache = False
        for code in codes_barres(r):
            compte["codes_barres"] += 1
            for eid in par_ean.get(cle_ean(code), []):
                ajouter(r, eid, gtin=code)
                compte["faits_produits"] += 1
                rattache = True
        marque = nettoyer(r.get("marque_produit") or "")
        try:
            s = slug(marque)
        except ValueError:
            s = ""
        if not s or s in ignorees:
            compte["sans_marque"] += 1
        else:
            mid = f"marque:{s}"
            if mid in entites and entites[mid].genre == "marque":
                ajouter(r, mid)
                compte["faits_marques"] += 1
                rattache = True
            for eid in regles.get(marque.casefold(), []):
                if eid not in entites:
                    raise ValueError(f"config/rapprochements.yaml, rappelconso_marques : {marque!r} → "
                                     f"{eid} : entité inconnue")
                ajouter(r, eid, references=[{"libelle": marque, "entites": [eid]}])
                compte["faits_societes"] += 1
                rattache = True
        compte["rappels_rattaches"] += rattache
    return {"source": lu["source"], "faits": list(faits.values()), "compte": compte}
