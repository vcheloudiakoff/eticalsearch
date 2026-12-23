"""Import des sanctions de la CNIL (délibérations de la formation restreinte)
contre des sociétés, d'après le fonds CNIL de la DILA (Licence Ouverte 2.0).

Source : https://echanges.dila.gouv.fr/OPENDATA/CNIL/ — une archive complète
(« Freemium_cnil_global_<date>.tar.gz », 19 Mo) puis des archives
quotidiennes (« CNIL_<date>.tar.gz ») ; un fichier XML par délibération. On ne
garde que celles dont `NATURE_DELIB` vaut « Sanction ». Mesure préalable :
docs/mesure-reproches-officiels.md.

Règles, sans rien deviner :
1. le titre doit nommer une ou des sociétés (« concernant la société X »,
   « à l'encontre des sociétés X et Y ») ; les délibérations rendues anonymes
   (« société X », « […] ») et celles qui visent une personne, une commune ou
   un autre organisme sans le mot « société » sont écartées ;
2. chaque société nommée est rattachée par son nom exact : à la société de
   ce nom dont le SIREN est écrit dans la délibération, sinon à la seule
   société de la base qui porte ce nom (imports/rattachement.py) ;
3. la CNIL limite dans le temps la publication nominative (« qui ne permettra
   plus d'identifier nommément la société à l'issue d'une durée de deux ans ») :
   passé ce délai, compté depuis la date de la délibération, aucun fait n'est
   créé ; la date limite est écrite dans le texte du fait.
Le montant et les manquements sont repris tels qu'écrits dans le dispositif
(« PAR CES MOTIFS »), sans interprétation.
"""

from __future__ import annotations

import hashlib
import html
import re
import tarfile
import urllib.request
import xml.etree.ElementTree as ET
from collections import Counter
from datetime import date, datetime, timezone
from pathlib import Path

from ..modele import Fait, Source
from ..normalisation import nettoyer
from .rappelconso import date_fr
from .rattachement import Societes
from .telechargement import AGENT, telecharger

SOURCE_ID = "cnil"
NATURE = "sanction_cnil"
URL_TEXTE = "https://www.legifrance.gouv.fr/cnil/id/{id}"
EXTRAIT_MAX = 600

ANONYME = re.compile(r"^(?:x+|y+|z|a|b|m\.?|\[.*\]|.*\bx\b.*)$", re.I)
TITRE = re.compile(r"(?:concernant|à l[’']encontre)\s+(?:de\s+|des\s+)?(?:la société|les sociétés|sociétés)\s+(.+)$",
                   re.I | re.S)
SIREN = re.compile(r"(?:SIREN|RCS|R\.C\.S\.|immatricul\w*)[^.;]{0,80}?(\d{3}[\s.]?\d{3}[\s.]?\d{3})\b")
DUREE = re.compile(r"nommément[^.]{0,120}?(?:durée|délai)\s+d[e’']\s*(deux|2|trois|3|un|1)\s+ans?", re.I)
ANS = {"un": 1, "1": 1, "deux": 2, "2": 2, "trois": 3, "3": 3}
# premier nombre écrit en chiffres après « montant » (« d'un montant de cinq cent
# mille euros (500 000 €) », « de 27 000 000 (vingt-sept millions) d'euros »)
MONTANT = re.compile(r"montant\D{0,120}?(\d{1,3}(?:[\s.]\d{3})+|\d{4,})", re.I)


# --- téléchargement -----------------------------------------------------------

def archives(index_html: str) -> list[str]:
    """Noms des archives de la page d'index de la DILA : la dernière archive
    complète, puis les archives quotidiennes plus récentes, dans l'ordre."""
    noms = sorted(set(re.findall(r'href="((?:Freemium_cnil_global|CNIL)_\d{8}-\d{6}\.tar\.gz)"', index_html)))
    globales = [n for n in noms if n.startswith("Freemium")]
    if not globales:
        raise RuntimeError("CNIL : aucune archive complète dans l'index de la DILA")
    date_g = re.search(r"_(\d{8}-\d{6})", globales[-1]).group(1)
    return [globales[-1]] + [n for n in noms if n.startswith("CNIL_")
                             and re.search(r"_(\d{8}-\d{6})", n).group(1) > date_g]


def telecharger_source(config: dict, dossier_raw: Path, aujourd_hui: date | None = None) -> tuple[list[Path], dict]:
    """Archives à lire, gardées dans data/raw/cnil/<date>/ (une date = une
    liste d'archives figée)."""
    dossier = dossier_raw / SOURCE_ID
    jour = str(config.get("date_extraction") or "")
    if not jour:
        aujourd_hui = aujourd_hui or date.today()
        garder = int(config.get("reutiliser_jours", 7))
        deja = sorted((p.parent.name for p in dossier.glob("*/liste.txt")), reverse=True)
        recents = [j for j in deja if (aujourd_hui - date.fromisoformat(j)).days < garder]
        jour = recents[0] if recents else aujourd_hui.isoformat()
    liste = dossier / jour / "liste.txt"
    if not liste.exists():
        requete = urllib.request.Request(config["url_telechargement"], headers={"User-Agent": AGENT})
        with urllib.request.urlopen(requete, timeout=60) as r:
            noms = archives(r.read().decode("utf-8", "replace"))
        for n in noms:
            telecharger(config["url_telechargement"] + n, dossier / jour / n)
        liste.write_text("\n".join(noms) + "\n", "utf-8")
    noms = [n for n in liste.read_text("utf-8").split() if n]
    return [dossier / jour / n for n in noms], {**config, "date_extraction": jour}


# --- lecture ----------------------------------------------------------------------

def _texte(el) -> str:
    return nettoyer(html.unescape("".join(el.itertext()))) if el is not None else ""


def lire_xml(contenu: bytes) -> dict | None:
    """Délibération de sanction (dict) ou None pour toute autre délibération."""
    racine = ET.fromstring(contenu)
    if _texte(racine.find(".//NATURE_DELIB")) != "Sanction":
        return None
    corps = racine.find(".//CONTENU")
    texte = ""
    if corps is not None:
        # sauts de ligne gardés pour découper le dispositif
        texte = html.unescape(" ".join(t for t in corps.itertext()))
    return {
        "id": _texte(racine.find(".//META_COMMUN/ID")),
        "numero": _texte(racine.find(".//NUMERO")),
        "titre": _texte(racine.find(".//TITREFULL")) or _texte(racine.find(".//TITRE")),
        "date": _texte(racine.find(".//DATE_TEXTE")),
        "date_publi": _texte(racine.find(".//DATE_PUBLI")),
        "texte": nettoyer(texte),
    }


def lire_archives(chemins: list[Path]) -> dict[str, dict]:
    """Sanctions par identifiant ; une archive plus récente remplace une
    délibération déjà lue (même identifiant) ; les listes de suppression
    (« liste_suppression ») retirent les délibérations nommées."""
    sanctions: dict[str, dict] = {}
    for chemin in chemins:
        with tarfile.open(chemin, "r:gz") as tar:
            for m in tar:
                if not m.isfile():
                    continue
                f = tar.extractfile(m)
                if f is None:
                    continue
                if "suppression" in m.name:
                    for i in re.findall(r"CNILTEXT\d+", f.read().decode("utf-8", "replace")):
                        sanctions.pop(i, None)
                    continue
                if not m.name.endswith(".xml"):
                    continue
                s = lire_xml(f.read())
                if s and s["id"]:
                    sanctions[s["id"]] = s
    return sanctions


# --- analyse d'une délibération -------------------------------------------------------

def societes_du_titre(titre: str) -> list[str] | None:
    """Sociétés nommées par le titre ; None si le titre n'en nomme pas (personne,
    commune, organisme) ou si la délibération est anonyme."""
    m = TITRE.search(nettoyer(titre))
    if not m:
        return None
    reste = re.split(r"\s+par la délibération\b", m.group(1))[0].strip(" .")
    noms = [reste]
    if re.search(r"\s+et\s+", reste):  # « les sociétés A et B » (« ET » en capitales reste dans le nom)
        noms = [n.strip(" ,.") for n in re.split(r"\s+et\s+", reste)]
    if not noms or any(not n or ANONYME.match(n) for n in noms):
        return None
    return noms


def dispositif(texte: str) -> str:
    i = texte.upper().rfind("PAR CES MOTIFS")
    return texte[i:] if i >= 0 else ""


def extrait_pour(dispo: str, nom: str) -> str | None:
    """Le point du dispositif qui prononce une amende contre `nom`, tel qu'écrit."""
    for point in re.split(r"\s*(?:;|•|\s-\s)\s*", dispo):
        if nom.casefold() in point.casefold() and re.search(r"amende|sanction pécuniaire", point, re.I):
            return nettoyer(point)
    return None


def montant(extrait: str) -> int | None:
    m = MONTANT.search(extrait or "")
    return int(re.sub(r"\D", "", m.group(1))) if m else None


def fin_publication(s: dict) -> date | None:
    """Date après laquelle la CNIL ne nomme plus la société, si elle en fixe une."""
    m = DUREE.search(dispositif(s["texte"]))
    if not m:
        return None
    d = date.fromisoformat(s["date"][:10])
    try:
        return d.replace(year=d.year + ANS[m.group(1).lower()])
    except ValueError:  # 29 février
        return d.replace(year=d.year + ANS[m.group(1).lower()], day=28)


def euros(n: int) -> str:
    return f"{n:,}".replace(",", " ") + " €"


def mettre_en_forme(s: dict, nom: str, extrait: str | None, fin: date | None) -> str:
    morceaux = [f"Sanction de la CNIL (formation restreinte), délibération n° {s['numero']} "
                f"du {date_fr(s['date'])}, à l'encontre de la société {nom}."]
    n = montant(extrait) if extrait else None
    if n:
        morceaux.append(f"Amende administrative : {euros(n)}.")
    if extrait:
        e = extrait if len(extrait) <= EXTRAIT_MAX else extrait[:EXTRAIT_MAX].rsplit(" ", 1)[0] + "…"
        morceaux.append(f"Dispositif : « {e.rstrip(' .')} ».")
    else:
        morceaux.append("Le détail de la sanction est donné par la délibération.")
    if fin:
        morceaux.append(f"La CNIL a décidé de ne plus nommer la société après le {date_fr(fin.isoformat())}.")
    return " ".join(morceaux)


# --- normalisation -------------------------------------------------------------------

def construire_source(config: dict, date_consultation: str, version: str) -> Source:
    return Source(
        id=SOURCE_ID, nom=config["nom"], producteur=config["producteur"], url=config["url"],
        licence=config["licence"], licence_url=config["licence_url"],
        attribution=config["attribution"], date_donnees=config["date_extraction"],
        date_consultation=date_consultation, version=version,
        url_telechargement=config["url_telechargement"], note=config.get("note"),
    )


def normaliser_source(chemins: list[Path], config: dict, date_consultation: str | None = None) -> dict:
    date_consultation = date_consultation or datetime.now(timezone.utc).isoformat(timespec="seconds")
    sanctions = lire_archives(chemins)
    empreinte = hashlib.sha256("\n".join(p.name for p in chemins).encode()).hexdigest()[:16]
    return {"source": construire_source(config, date_consultation, empreinte),
            "sanctions": sorted(sanctions.values(), key=lambda s: (s["date"], s["id"]))}


def relier(lu: dict, societes: Societes, aujourd_hui: date | None = None) -> dict:
    aujourd_hui = aujourd_hui or date.today()
    faits, compte, non_rattachees = [], Counter(), []
    # une même délibération peut figurer sous deux identifiants : la dernière
    par_numero = {re.sub(r"\s", "", s["numero"]) or s["id"]: s for s in lu["sanctions"]}
    for s in sorted(par_numero.values(), key=lambda s: (s["date"], s["id"])):
        compte["sanctions"] += 1
        noms = societes_du_titre(s["titre"])
        if noms is None:
            compte["anonymes_ou_hors_societes"] += 1
            continue
        fin = fin_publication(s)
        if fin and fin <= aujourd_hui:
            compte["publication_nominative_expiree"] += 1
            continue
        compte["nommees"] += 1
        sirens = {re.sub(r"\D", "", x) for x in SIREN.findall(s["texte"])}
        par_siren = {sid for x in sirens if (sid := societes.siren(x))}
        dispo = dispositif(s["texte"])
        for nom in noms:
            # d'abord un SIREN cité par la délibération dont la société porte ce
            # nom (départage des homonymes), sinon le nom porté par une seule société
            meme_nom = par_siren & societes.homonymes(nom, s["date"])
            eid, n = societes.nom(nom, s["date"])
            if len(meme_nom) == 1:
                eid = next(iter(meme_nom))
            if eid is None:
                compte["societes_non_rattachees"] += 1
                non_rattachees.append(f"{s['numero']} : {nom}" + (f" ({n} sociétés de ce nom)" if n > 1 else ""))
                continue
            compte["faits"] += 1
            faits.append(Fait(
                id=f"{SOURCE_ID}:{s['id']}:{eid.rsplit('-', 1)[1]}", entite=eid, theme="juridique",
                nature=NATURE, date=s["date"][:10], texte=mettre_en_forme(s, nom, extrait_pour(dispo, nom), fin),
                source=SOURCE_ID, url=URL_TEXTE.format(id=s["id"]),
                references=[{"libelle": nom, "entites": [eid]}]))
    return {"source": lu["source"], "faits": faits, "compte": compte, "non_rattachees": non_rattachees}
