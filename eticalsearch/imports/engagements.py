"""Engagements et reconnaissances vérifiables des sociétés, d'après des
listes publiques sous Licence Ouverte 2.0 (mesure : docs/mesure-engagements.md).

- Agence Bio, « Professionnels engagés en BIO » : établissements (SIRET)
  notifiés auprès de l'Agence Bio, activités, organisme certificateur, date
  d'engagement → fait `certification_bio`.
- DGE, « Entreprises du patrimoine vivant (EPV) » : label d'État attribué
  pour cinq ans par les préfets de région → fait `entreprise_patrimoine_vivant`.
- ADEME, Écolabel européen : produits français certifiés (SIRET du
  fabricant), hébergements touristiques et services de nettoyage (SIRET de
  l'établissement) → fait `ecolabel_europeen`.

Rattachement par le SIREN seulement (9 premiers chiffres du SIRET), jamais
par le nom. Les faits sont rangés par SIREN ; la fusion ne garde que ceux
d'une société déjà connue de la base (identifiant `organisation:siren-…`).
Les entrepreneurs individuels n'y sont jamais : Sirene ne les importe pas,
donc aucun fait ne s'y rattache.

Date d'un fait : celle de la liste (mise à jour publiée par son producteur),
pas celle de l'engagement, qui est écrite dans le texte : l'ancienneté
affichée dit ainsi l'âge de la liste.
"""

from __future__ import annotations

import csv
import hashlib
import re
import time
from collections import Counter
from datetime import date, datetime, timezone
from pathlib import Path

from ..modele import Fait, Source
from ..normalisation import nettoyer
from .telechargement import lire_json, sha256, telecharger_recent

MOIS = ["janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août",
        "septembre", "octobre", "novembre", "décembre"]
LISTE_MAX = 6   # au-delà, « et N autres »


def date_fr(iso: str) -> str:
    d = date.fromisoformat(iso[:10])
    return f"{'1er' if d.day == 1 else d.day} {MOIS[d.month - 1]} {d.year}"


def _liste(valeurs: list[str], maximum: int = LISTE_MAX) -> str:
    valeurs = list(dict.fromkeys(v for v in valeurs if v))
    if len(valeurs) > maximum:
        return ", ".join(valeurs[:maximum]) + f" et {len(valeurs) - maximum} autres"
    return ", ".join(valeurs)


def _pluriel(n: int, mot: str, pluriel: str | None = None) -> str:
    return f"{n} {mot if n == 1 else (pluriel or mot + 's')}"


def siren_du_siret(siret: str) -> str | None:
    """Le SIREN d'un SIRET bien formé (14 chiffres), sinon None."""
    s = re.sub(r"\s", "", siret or "")
    return s[:9] if re.fullmatch(r"\d{14}", s) else None


def _date_iso(texte: str) -> str | None:
    try:
        return date.fromisoformat((texte or "")[:10]).isoformat()
    except ValueError:
        return None


def _valeur(d, chemin: str):
    for cle in chemin.split("."):
        d = d[cle]
    return d


def construire_source(cle: str, config: dict, date_donnees: str, version: str,
                      date_consultation: str | None = None) -> Source:
    return Source(
        id=cle, nom=config["nom"], producteur=config["producteur"], url=config["url"],
        licence=config["licence"], licence_url=config["licence_url"],
        attribution=config["attribution"], date_donnees=date_donnees,
        date_consultation=date_consultation or datetime.now(timezone.utc).isoformat(timespec="seconds"),
        version=version, url_telechargement=" ".join(config["fichiers"].values()),
        note=config.get("note"),
    )


def telecharger_source(cle: str, config: dict, dossier_raw: Path
                       ) -> tuple[dict[str, Path], str, str | None]:
    """Fichiers de la liste et date de sa dernière mise à jour, lue dans les
    métadonnées du producteur (`meta_url`, `meta_cle`) au téléchargement et
    gardée à côté des fichiers. Si elle est illisible : le jour du
    téléchargement, non gardé (relu au prochain import), et un avertissement."""
    chemins, jour = telecharger_recent(config["fichiers"], dossier_raw / cle,
                                       int(config.get("reutiliser_jours", 7)))
    garde = dossier_raw / cle / jour / "date_donnees.txt"
    if garde.exists():
        return chemins, garde.read_text("utf-8").strip(), None
    d = None
    for essai in range(2):
        try:
            d = _date_iso(str(_valeur(lire_json(config["meta_url"]), config["meta_cle"])))
            break
        except Exception:
            time.sleep(2)
    if d is None:
        return chemins, jour, (f"{cle} : date de mise à jour illisible ({config['meta_url']}), "
                               f"date du téléchargement retenue ({jour})")
    garde.write_text(d, "utf-8")
    return chemins, d, None


def _version(chemins: dict[str, Path]) -> str:
    if len(chemins) == 1:
        return sha256(next(iter(chemins.values())))
    h = hashlib.sha256()
    for nom in sorted(chemins):
        h.update(f"{nom}:{sha256(chemins[nom])}\n".encode())
    return h.hexdigest()


def _lignes(chemin: Path, separateur: str):
    with chemin.open(encoding="utf-8-sig", newline="") as f:
        yield from csv.DictReader(f, delimiter=separateur)


def _resultat(source: Source, faits: list[Fait], lues: int, sans_siret: int) -> dict:
    par_siren: dict[str, list[Fait]] = {}
    for x in faits:
        par_siren.setdefault(x.entite.removeprefix("organisation:siren-"), []).append(x)
    return {"source": source, "faits": faits, "par_siren": par_siren,
            "lues": lues, "sans_siret": sans_siret}


# --- Agence Bio ---------------------------------------------------------------

DISPENSE = "Dispense de certification"


def normaliser_agencebio(chemins: dict[str, Path], config: dict, date_donnees: str,
                         version: str | None = None, date_consultation: str | None = None) -> dict:
    """Un fait par SIREN, qui regroupe ses établissements notifiés."""
    cle = "agencebio"
    (chemin,) = chemins.values()
    par: dict[str, list[dict]] = {}
    lues = sans_siret = 0
    for l in _lignes(chemin, ";"):
        lues += 1
        siren = siren_du_siret(l.get("SIRET"))
        if siren is None:
            sans_siret += 1
            continue
        par.setdefault(siren, []).append(l)
    faits = []
    for siren, ls in sorted(par.items()):
        dates = sorted(d for l in ls if (d := _date_iso(l.get("DATEENGAGEMENT"))))
        activites = sorted({a.strip().lower() for l in ls for a in (l.get("ACTIVITES") or "").split(",")
                            if a.strip()})
        organismes = [nettoyer(l.get("ORGANISME CERTIFICATEUR") or "") for l in ls]
        certifies = [o for o in organismes if o and o != DISPENSE]
        dispenses = sum(1 for o in organismes if o == DISPENSE)
        n = len(ls)
        texte = (("Un établissement notifié" if n == 1 else f"{n} établissements notifiés")
                 + " auprès de l'Agence Bio comme engagé" + ("" if n == 1 else "s")
                 + " en agriculture biologique")
        if dates:
            texte += (f", depuis le {date_fr(dates[0])}" if n == 1
                      else f", le premier depuis le {date_fr(dates[0])}")
        texte += "."
        if activites:
            texte += f" Activités : {_liste(activites)}."
        if certifies:
            orgs = sorted(set(certifies))
            texte += (f" {'Organisme certificateur' if len(orgs) == 1 else 'Organismes certificateurs'}"
                      f" : {_liste(orgs)}.")
        if dispenses:
            texte += (" Dispensé de certification selon l'Agence Bio." if n == 1
                      else f" Dont {dispenses} dispensé{'s' if dispenses > 1 else ''} de certification "
                           "selon l'Agence Bio.")
        faits.append(Fait(
            id=f"{cle}:{siren}", entite=f"organisation:siren-{siren}", theme="environnement",
            nature="certification_bio", date=date_donnees, texte=texte, source=cle,
            url=config["url"]))
    source = construire_source(cle, config, date_donnees, version or _version(chemins), date_consultation)
    return _resultat(source, faits, lues, sans_siret)


# --- Entreprises du patrimoine vivant -------------------------------------------

def normaliser_epv(chemins: dict[str, Path], config: dict, date_donnees: str,
                   version: str | None = None, date_consultation: str | None = None) -> dict:
    cle = "epv"
    (chemin,) = chemins.values()
    par: dict[str, list[dict]] = {}
    lues = sans_siret = 0
    for l in _lignes(chemin, ";"):
        lues += 1
        siren = siren_du_siret(l.get("SIRET"))
        if siren is None:
            sans_siret += 1
            continue
        par.setdefault(siren, []).append(l)
    faits = []
    for siren, ls in sorted(par.items()):
        morceaux = []
        ls = sorted(ls, key=lambda l: l.get("Date de labellisation") or "")
        for i, l in enumerate(ls):
            debut = _date_iso(l.get("Date de labellisation"))
            fin = _date_iso(l.get("Date de fin de labellisation"))
            if fin and fin < date_donnees and i < len(ls) - 1:
                continue  # échu et renouvelé : seul le label suivant est donné
            m = "Label de l'État « Entreprise du patrimoine vivant »"
            if debut:
                m += f" attribué le {date_fr(debut)}"
            if fin:
                m += f", jusqu'au {date_fr(fin)}"
                if fin < date_donnees:
                    m += f" (date dépassée à la mise à jour de la liste, le {date_fr(date_donnees)})"
            univers = nettoyer(l.get("Univers") or "")
            if univers:
                m += f" ; univers : {univers}"
            morceaux.append(m + ".")
        faits.append(Fait(
            id=f"{cle}:{siren}", entite=f"organisation:siren-{siren}", theme="origine",
            nature="entreprise_patrimoine_vivant", date=date_donnees, texte=" ".join(morceaux),
            source=cle, url=config["url"]))
    source = construire_source(cle, config, date_donnees, version or _version(chemins), date_consultation)
    return _resultat(source, faits, lues, sans_siret)


# --- Écolabel européen (ADEME) -------------------------------------------------------

def _champ_siret(l: dict) -> str:
    return l.get("siret_fabricant") or l.get("siret_etablissement") or ""


def normaliser_ecolabel(chemins: dict[str, Path], config: dict, date_donnees: str,
                        version: str | None = None, date_consultation: str | None = None) -> dict:
    """Un fait par SIREN et par liste (produits, hébergements, nettoyage)."""
    cle = "ecolabel"
    faits = []
    lues = sans_siret = 0
    pages = config.get("pages") or {}
    for nom, chemin in sorted(chemins.items()):
        jeu = nom.removesuffix(".csv")
        par: dict[str, list[dict]] = {}
        for l in _lignes(chemin, ","):
            lues += 1
            siren = siren_du_siret(_champ_siret(l))
            if siren is None:
                sans_siret += 1
                continue
            par.setdefault(siren, []).append(l)
        for siren, ls in sorted(par.items()):
            licences = sorted({nettoyer(l.get("numero_licence") or "") for l in ls} - {""})
            organismes = sorted({nettoyer(l.get("organisme_certificateur") or "") for l in ls} - {""})
            if jeu == "produits":
                types = [t for t, _ in Counter(nettoyer(l.get("type_produit") or "") for l in ls).most_common()]
                marques = [m for m, _ in Counter(nettoyer(l.get("marque_produit") or "") for l in ls).most_common()]
                texte = (f"Fabricant de {_pluriel(len(ls), 'produit')} portant l'Écolabel européen"
                         f" ({_liste(types)})")
                if marques:
                    texte += f", marques : {_liste(marques)}"
                texte += "."
            elif jeu == "hebergements":
                types = sorted({nettoyer(l.get("type_hebergement") or "") for l in ls} - {""})
                noms = [nettoyer(l.get("raison_sociale_etablissement") or "") for l in ls]
                texte = (f"Écolabel européen pour {_pluriel(len(ls), 'hébergement touristique', 'hébergements touristiques')}"
                         + (f" ({_liste(types)})" if types else "")
                         + (f" : {_liste(noms)}" if any(noms) else "") + ".")
            else:
                texte = f"Écolabel européen pour {_pluriel(len(ls), 'service de nettoyage', 'services de nettoyage')}."
            if licences:
                texte += f" {'Licence' if len(licences) == 1 else 'Licences'} : {_liste(licences)}."
            if organismes:
                texte += f" Certifié par : {_liste(organismes)}."
            faits.append(Fait(
                id=f"{cle}:{jeu}:{siren}", entite=f"organisation:siren-{siren}", theme="environnement",
                nature="ecolabel_europeen", date=date_donnees, texte=texte, source=cle,
                url=pages.get(jeu) or config["url"]))
    source = construire_source(cle, config, date_donnees, version or _version(chemins), date_consultation)
    return _resultat(source, faits, lues, sans_siret)


NORMALISER = {"agencebio": normaliser_agencebio, "epv": normaliser_epv, "ecolabel": normaliser_ecolabel}


def charger(cle: str, config: dict, dossier_raw: Path) -> dict:
    chemins, date_donnees, avertissement = telecharger_source(cle, config, dossier_raw)
    r = NORMALISER[cle](chemins, config, date_donnees)
    r["avertissements"] = [avertissement] if avertissement else []
    return r
