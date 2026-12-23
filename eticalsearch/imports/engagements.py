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
- Ministère de l'Agriculture, annuaire des exploitations certifiées « Haute
  Valeur Environnementale » (SIRET du siège) → fait `certification_hve`.
- Médiateur des entreprises, label « Relations fournisseurs et achats
  responsables » (SIREN) → fait `label_achats_responsables`.
- Plateforme de l'inclusion, référentiel data·inclusion : structures
  d'insertion par l'activité économique et GEIQ (d'après les emplois de
  l'inclusion), ESAT (d'après FINESS), par SIRET → faits
  `insertion_activite_economique`, `geiq`, `travail_protege`.
  (mesure : docs/mesure-labels.md)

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
    """Date AAAA-MM-JJ en tête du texte, ou JJ/MM/AAAA n'importe où dedans
    (ex. « Annuaire des exploitations HVE au 01/07/2026 »)."""
    try:
        return date.fromisoformat((texte or "")[:10]).isoformat()
    except ValueError:
        pass
    m = re.search(r"\b(\d{2})/(\d{2})/(\d{4})\b", texte or "")
    try:
        return date(int(m[3]), int(m[2]), int(m[1])).isoformat() if m else None
    except ValueError:
        return None


def siren_valide(texte: str) -> str | None:
    """SIREN écrit avec des séparateurs quelconques (« 431?476?001 ») ; un
    numéro de 8 chiffres dont le zéro de tête a été perdu par un tableur
    (« 55?800?296 » pour 055 800 296) est complété seulement si la clé de
    Luhn du SIREN complété est juste."""
    c = re.sub(r"\D", "", texte or "")
    if len(c) == 9:
        return c
    if len(c) == 8 and _luhn("0" + c):
        return "0" + c
    return None


def _luhn(chiffres: str) -> bool:
    total = 0
    for i, ch in enumerate(reversed(chiffres)):
        d = int(ch) * (2 if i % 2 else 1)
        total += d - 9 if d > 9 else d
    return total % 10 == 0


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


# --- Haute Valeur Environnementale (ministère de l'Agriculture) ---------------------

def normaliser_hve(chemins: dict[str, Path], config: dict, date_donnees: str,
                   version: str | None = None, date_consultation: str | None = None) -> dict:
    """Un fait par SIREN. Ni le nom (souvent celui d'un exploitant), ni
    l'adresse, ni le site ne sont repris : seulement la date de début de
    certification, les activités principales et la vente directe."""
    cle = "hve"
    (chemin,) = chemins.values()
    par: dict[str, list[dict]] = {}
    lues = sans_siret = 0
    for l in _lignes(chemin, ";"):
        lues += 1
        siren = siren_du_siret(l.get("Siret"))
        if siren is None:
            sans_siret += 1
            continue
        par.setdefault(siren, []).append(l)
    faits = []
    for siren, ls in sorted(par.items()):
        n = len(ls)
        dates = sorted(d for l in ls if (d := _date_iso(l.get("Date début certification"))))
        activites = sorted({a.strip().lower() for l in ls
                            for a in (l.get("Activité végétale"), l.get("Activité animale")) if (a or "").strip()})
        texte = (("Exploitation agricole certifiée" if n == 1 else f"{n} exploitations agricoles certifiées")
                 + " « Haute Valeur Environnementale » (HVE), plus haut niveau de la certification "
                 "environnementale des exploitations")
        if dates:
            texte += (f", depuis le {date_fr(dates[0])}" if n == 1
                      else f", la première depuis le {date_fr(dates[0])}")
        texte += "."
        if activites:
            texte += f" {'Activité principale' if len(activites) == 1 else 'Activités principales'} : {_liste(activites)}."
        if any((l.get("Vente directe") or "").strip().lower() == "oui" for l in ls):
            texte += " Vente directe."
        texte += f" Annuaire au {date_fr(date_donnees)} (exploitations qui ont accepté d'y figurer)."
        faits.append(Fait(
            id=f"{cle}:{siren}", entite=f"organisation:siren-{siren}", theme="environnement",
            nature="certification_hve", date=date_donnees, texte=texte, source=cle, url=config["url"]))
    source = construire_source(cle, config, date_donnees, version or _version(chemins), date_consultation)
    return _resultat(source, faits, lues, sans_siret)


# --- Relations fournisseurs et achats responsables (Médiateur des entreprises) -------

def normaliser_achats_responsables(chemins: dict[str, Path], config: dict, date_donnees: str,
                                   version: str | None = None,
                                   date_consultation: str | None = None) -> dict:
    """Un fait par SIREN ; le périmètre labellisé est écrit tel que publié
    (un label peut ne couvrir qu'une partie des achats)."""
    cle = "achats_responsables"
    (chemin,) = chemins.values()
    par: dict[str, list[dict]] = {}
    lues = sans_siret = 0
    for l in _lignes(chemin, ";"):
        lues += 1
        siren = siren_valide(l.get("SIREN"))
        if siren is None:
            sans_siret += 1
            continue
        par.setdefault(siren, []).append(l)
    faits = []
    for siren, ls in sorted(par.items()):
        perimetres = sorted({nettoyer((l.get("PERIMETRE") or "").replace("–", "-")) for l in ls} - {""})
        texte = ("Label « Relations fournisseurs et achats responsables », porté par le Médiateur des "
                 "entreprises (ministère de l'Économie) et le Conseil national des achats : relations "
                 "durables et équilibrées avec les fournisseurs.")
        if perimetres:
            texte += f" {'Périmètre' if len(perimetres) == 1 else 'Périmètres'} : {_liste(perimetres)}."
        faits.append(Fait(
            id=f"{cle}:{siren}", entite=f"organisation:siren-{siren}", theme="social",
            nature="label_achats_responsables", date=date_donnees, texte=texte, source=cle,
            url=config["url"]))
    source = construire_source(cle, config, date_donnees, version or _version(chemins), date_consultation)
    return _resultat(source, faits, lues, sans_siret)


# --- Inclusion : SIAE, GEIQ, ESAT (data·inclusion) -----------------------------------

# Types repris de la liste `reseaux_porteurs` du schéma data·inclusion, et
# seulement pour les structures publiées par une source qui les tient d'un
# registre public : les emplois de l'inclusion (SIAE conventionnées par
# l'État, GEIQ) et FINESS (ESAT autorisés). Les structures que décrivent
# elles-mêmes d'autres sources (ex. Dora) ne sont pas reprises.
INCLUSION_TYPES = {
    "aci": ("insertion_activite_economique", "atelier et chantier d'insertion", "ateliers et chantiers d'insertion"),
    "ai": ("insertion_activite_economique", "association intermédiaire", "associations intermédiaires"),
    "ei": ("insertion_activite_economique", "entreprise d'insertion", "entreprises d'insertion"),
    "etti": ("insertion_activite_economique", "entreprise de travail temporaire d'insertion",
             "entreprises de travail temporaire d'insertion"),
    "eiti": ("insertion_activite_economique", "entreprise d'insertion par le travail indépendant",
             "entreprises d'insertion par le travail indépendant"),
    "geiq": ("geiq", "groupement d'employeurs pour l'insertion et la qualification (GEIQ)",
             "groupements d'employeurs pour l'insertion et la qualification (GEIQ)"),
    "esat": ("travail_protege", "établissement et service d'accompagnement par le travail (ESAT)",
             "établissements et services d'accompagnement par le travail (ESAT)"),
    "ea": ("travail_protege", "entreprise adaptée", "entreprises adaptées"),
    "eatt": ("travail_protege", "entreprise adaptée de travail temporaire",
             "entreprises adaptées de travail temporaire"),
}
INCLUSION_SOURCES = {"emplois-de-linclusion": "les emplois de l'inclusion", "finess": "FINESS"}
INCLUSION_ENTETE = {
    "insertion_activite_economique": "Structure d'insertion par l'activité économique, conventionnée par l'État",
    "geiq": "Groupement d'employeurs pour l'insertion et la qualification",
    "travail_protege": "Emploi de travailleurs handicapés",
}


def _lignes_tableau(chemin: Path):
    if chemin.suffix == ".xlsx":
        from .xlsx import dictionnaires
        yield from dictionnaires(chemin)
    else:
        yield from _lignes(chemin, ",")


def normaliser_inclusion(chemins: dict[str, Path], config: dict, date_donnees: str,
                         version: str | None = None, date_consultation: str | None = None) -> dict:
    """Un fait par SIREN et par nature ; le nom des structures n'est pas
    repris, le lien mène à la fiche de la structure quand la source en donne
    une (emplois de l'inclusion), sinon à la page du jeu de données."""
    cle = "inclusion"
    (chemin,) = chemins.values()
    par: dict[tuple[str, str], list[tuple[str, dict]]] = {}
    lues = sans_siret = 0   # lues : structures des types retenus, des sources retenues
    for l in _lignes_tableau(chemin):
        if l.get("source") not in INCLUSION_SOURCES:
            continue
        types = [t for t in re.findall(r"[a-z0-9-]+", l.get("reseaux_porteurs") or "") if t in INCLUSION_TYPES]
        if not types:
            continue
        lues += 1
        siren = siren_du_siret(l.get("siret"))
        if siren is None:
            sans_siret += 1
            continue
        for t in dict.fromkeys(types):
            par.setdefault((siren, INCLUSION_TYPES[t][0]), []).append((t, l))
    faits = []
    for (siren, nature), ls in sorted(par.items()):
        compte = Counter(t for t, _ in ls)
        morceaux = [_pluriel(n, *INCLUSION_TYPES[t][1:]) if n > 1 else INCLUSION_TYPES[t][1]
                    for t, n in sorted(compte.items(), key=lambda x: (-x[1], x[0]))]
        sources = sorted({INCLUSION_SOURCES[l["source"]] for _, l in ls})
        texte = f"{INCLUSION_ENTETE[nature]} : {_liste(morceaux)}"
        texte += f", d'après {' et '.join(sources)} (référentiel data·inclusion)."
        liens = sorted(l.get("lien_source") or "" for _, l in ls if (l.get("lien_source") or "").startswith("https://"))
        faits.append(Fait(
            id=f"{cle}:{nature}:{siren}", entite=f"organisation:siren-{siren}", theme="social",
            nature=nature, date=date_donnees, texte=texte, source=cle,
            url=liens[0] if liens else config["url"]))
    source = construire_source(cle, config, date_donnees, version or _version(chemins), date_consultation)
    return _resultat(source, faits, lues, sans_siret)


NORMALISER = {"agencebio": normaliser_agencebio, "epv": normaliser_epv, "ecolabel": normaliser_ecolabel,
              "hve": normaliser_hve, "achats_responsables": normaliser_achats_responsables,
              "inclusion": normaliser_inclusion}


def charger(cle: str, config: dict, dossier_raw: Path) -> dict:
    chemins, date_donnees, avertissement = telecharger_source(cle, config, dossier_raw)
    r = NORMALISER[cle](chemins, config, date_donnees)
    r["avertissements"] = [avertissement] if avertissement else []
    return r
