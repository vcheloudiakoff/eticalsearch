"""Import des installations classées pour la protection de l'environnement
(ICPE) d'après Géorisques (API `installations_classees`, Licence Ouverte
2.0). Mesure préalable : docs/mesure-environnement.md.

Deux faits par société au plus, jamais un par installation :

1. `icpe_installations` (neutre, sans rubrique) : installations en activité
   soumises à autorisation ou à enregistrement, ou classées Seveso, que la
   société exploite (SIRET de l'exploitant → SIREN) ; exploiter une
   installation classée ou un site Seveso n'est pas un manquement ;
2. `icpe_mise_en_demeure` (reproche, preuve officielle) : arrêtés préfectoraux
   de mise en demeure publiés sur la fiche Géorisques de ses installations
   (type de document « AP mise en demeure » ou « Arrêté de mise en demeure »),
   comptés avec leurs dates ; les arrêtés de levée de mise en demeure sont
   donnés à côté ; un arrêté dont le titre mentionne une amende ou une
   astreinte administrative est compté à part (seule trace des sanctions
   dans les données ouvertes : il n'y a pas de champ « sanction »).

Réserve écrite dans le texte : les arrêtés sont rangés sur la fiche de
l'installation, dont l'exploitant est celui d'aujourd'hui ; un arrêté pris
avant un changement d'exploitant peut viser l'exploitant précédent.

Téléchargement : l'API est parcourue département par département, par pages
de 100 (≈ 136 000 installations le 23/12/2026, ≈ 1 400 requêtes), une requête
toutes les `intervalle_s` secondes. Chaque département est gardé, réduit aux
champs utiles (ni raison sociale, ni titres des rapports d'inspection, qui
peuvent nommer des personnes), dans data/raw/icpe/<date d'extraction>/ :
un département déjà présent n'est pas refait, la reprise est possible.
"""

from __future__ import annotations

import gzip
import json
import re
import sys
import time
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

from ..modele import Fait, Source
from .bilans_ges import date_fr

SOURCE_ID = "icpe"
AGENT = "Eticalsearch/0.1 (logiciel libre, AGPL-3.0)"
FICHE = "https://www.georisques.gouv.fr/risques/installations/donnees/details/{id}"
DEPARTEMENTS = ([f"{i:02d}" for i in range(1, 96) if i != 20]
                + ["2A", "2B", "971", "972", "973", "974", "976"])
TAILLE_PAGE = 100

MISE_EN_DEMEURE = ("AP mise en demeure", "Arrêté de mise en demeure")
LEVEE = ("AP levée de mise en demeure",)
SANCTION = re.compile(r"amende|astreinte", re.I)
REGIMES = ("Autorisation", "Enregistrement")
SEVESO = ("Seveso seuil haut", "Seveso seuil bas")
EN_ACTIVITE = ("En exploitation avec titre", "En exploitation sans titre")
ARRETES_CITES = 3
SITES_CITES = 5


# --- téléchargement -----------------------------------------------------------

def reduire(installation: dict) -> dict:
    """Champs gardés d'une installation. Le titre (nomFichier) n'est gardé que
    pour les arrêtés de mise en demeure, pour y lire « amende » ou « astreinte »."""
    docs = []
    for d in installation.get("documentsHorsInspection") or []:
        t = d.get("typeFichier") or ""
        if t in MISE_EN_DEMEURE or t in LEVEE:
            docs.append({"type": t, "date": d.get("dateFichier"), "url": d.get("urlFichier"),
                         "titre": d.get("nomFichier") if t in MISE_EN_DEMEURE else None})
    return {
        "aiot": installation.get("codeAIOT"), "siret": installation.get("siret"),
        "commune": installation.get("commune"), "code_insee": installation.get("codeInsee"),
        "regime": installation.get("regime"), "seveso": installation.get("statutSeveso"),
        "etat": installation.get("etatActivite"), "ied": installation.get("ied"),
        "priorite_nationale": installation.get("prioriteNationale"),
        "date_maj": installation.get("date_maj"),
        "inspections": len(installation.get("inspections") or []),
        "documents": docs,
    }


def _page(api: str, departement: str, page: int, essais: int = 5) -> dict:
    url = api + "?" + urllib.parse.urlencode(
        {"departement": departement, "page": page, "page_size": TAILLE_PAGE})
    for essai in range(essais):
        try:
            requete = urllib.request.Request(url, headers={"User-Agent": AGENT, "Accept-Encoding": "gzip"})
            with urllib.request.urlopen(requete, timeout=120) as r:
                contenu = r.read()
                if r.headers.get("Content-Encoding") == "gzip":
                    contenu = gzip.decompress(contenu)
                return json.loads(contenu)
        except (OSError, ValueError) as e:  # coupure, page tronquée
            if essai == essais - 1:
                raise
            print(f"Géorisques ICPE {departement} p.{page} : {e}, nouvel essai", file=sys.stderr)
            time.sleep(10 * (essai + 1))
    raise AssertionError


def telecharger_source(config: dict, dossier_raw: Path, page=_page, attendre=time.sleep) -> Path:
    """Dossier des départements téléchargés ; `recolte.json` dit quand la
    récolte a fini (c'est la date des données)."""
    dossier = dossier_raw / SOURCE_ID / config["date_extraction"]
    dossier.mkdir(parents=True, exist_ok=True)
    intervalle = float(config.get("intervalle_s", 1))
    comptes = {}
    for dep in config.get("departements") or DEPARTEMENTS:
        chemin = dossier / f"{dep}.json.gz"
        if chemin.exists():
            continue
        print(f"Géorisques ICPE : département {dep}…", file=sys.stderr, flush=True)
        installations, n, total = [], 1, 1
        while n <= total:
            d = page(config["api"], dep, n)
            installations += [reduire(x) for x in d.get("data") or []]
            total = int(d.get("total_pages") or 0)
            n += 1
            attendre(intervalle)
        temporaire = chemin.with_suffix(".part")
        temporaire.write_bytes(gzip.compress(json.dumps(installations, ensure_ascii=False).encode()))
        temporaire.rename(chemin)
        comptes[dep] = len(installations)
    manifeste = dossier / "recolte.json"
    if comptes or not manifeste.exists():
        manifeste.write_text(json.dumps({
            "fin": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "departements": sorted(p.name.split(".")[0] for p in dossier.glob("*.json.gz")),
        }, ensure_ascii=False, indent=1), "utf-8")
    return dossier


def lire(dossier: Path) -> list[dict]:
    tout = []
    for chemin in sorted(dossier.glob("*.json.gz")):
        with gzip.open(chemin, "rt", encoding="utf-8") as f:
            tout += json.load(f)
    return tout


def _siren(siret) -> str | None:
    s = re.sub(r"\s", "", siret or "")
    return s[:9] if len(s) == 14 and s.isdigit() else None


def suivie(i: dict) -> bool:
    """Installation en activité, à autorisation ou enregistrement, ou Seveso."""
    return i.get("etat") in EN_ACTIVITE and (i.get("regime") in REGIMES or i.get("seveso") in SEVESO)


def mises_en_demeure(i: dict) -> list[dict]:
    """Arrêtés de mise en demeure d'une installation. Les documents du même
    jour (arrêté et annexe, doublon) comptent pour un ; leurs titres sont mis
    bout à bout pour y lire « amende » ou « astreinte »."""
    par_date: dict = {}
    for d in i.get("documents") or []:
        if d["type"] in MISE_EN_DEMEURE:
            cle = d.get("date") or d.get("url")
            if cle in par_date:
                par_date[cle]["titre"] = " ".join(t for t in (par_date[cle].get("titre"), d.get("titre")) if t)
            else:
                par_date[cle] = dict(d)
    return list(par_date.values())


def sirens_cites(installations: list[dict]) -> set[str]:
    """Sociétés à ajouter depuis Sirene : celles qui ont un site Seveso ou un
    arrêté de mise en demeure publié (pas toutes les exploitantes : ≈ 60 000)."""
    return {s for i in installations if (s := _siren(i.get("siret")))
            and (mises_en_demeure(i) or (i.get("seveso") in SEVESO and i.get("etat") in EN_ACTIVITE))}


# --- mise en forme ------------------------------------------------------------------

def _commune(i: dict) -> str:
    return (i.get("commune") or "commune inconnue").strip()


def texte_installations(installs: list[dict], date_maj: str) -> str:
    n = len(installs)
    compte = lambda f: sum(1 for i in installs if f(i))
    detail = [(compte(lambda i: i.get("seveso") == "Seveso seuil haut"), "Seveso seuil haut"),
              (compte(lambda i: i.get("seveso") == "Seveso seuil bas"), "Seveso seuil bas"),
              (compte(lambda i: i.get("regime") == "Autorisation"), "soumise{s} à autorisation"),
              (compte(lambda i: i.get("regime") == "Enregistrement"), "soumise{s} à enregistrement")]
    texte = (f"Exploite {n} installation{'s' if n > 1 else ''} classée{'s' if n > 1 else ''} pour la "
             f"protection de l'environnement en activité, d'après Géorisques (au {date_fr(date_maj)}) : "
             + ", ".join(f"{k} {lib.format(s='s' if k > 1 else '')}" for k, lib in detail if k) + ".")
    seveso = sorted((i for i in installs if i.get("seveso") in SEVESO),
                    key=lambda i: (i["seveso"] != "Seveso seuil haut", _commune(i)))
    if seveso:
        sites = [f"{_commune(i)} ({i['seveso'].removeprefix('Seveso ')})" for i in seveso[:SITES_CITES]]
        texte += " Sites Seveso : " + ", ".join(sites) + (
            f" et {len(seveso) - SITES_CITES} autres" if len(seveso) > SITES_CITES else "") + "."
    texte += " Une installation classée est une activité encadrée par l'État ; ce n'est pas un manquement."
    return texte


def texte_mises_en_demeure(installs: list[dict]) -> tuple[str, dict]:
    arretes = sorted(((d, i) for i in installs for d in mises_en_demeure(i)),
                     key=lambda x: x[0].get("date") or "", reverse=True)
    levees = sum(1 for i in installs for d in i.get("documents") or [] if d["type"] in LEVEE)
    sanctions = sum(1 for d, _ in arretes if SANCTION.search(d.get("titre") or ""))
    dates = [d["date"] for d, _ in arretes if d.get("date")]
    n, k = len(arretes), len({i["aiot"] for _, i in arretes})
    texte = (f"{n} arrêté{'s' if n > 1 else ''} préfectora{'ux' if n > 1 else 'l'} de mise en demeure "
             f"publié{'s' if n > 1 else ''} sur Géorisques pour {k} installation{'s' if k > 1 else ''} "
             "classée" + ("s" if k > 1 else "") + " dont la société est l'exploitante")
    if dates:
        texte += (f", du {date_fr(min(dates))} au {date_fr(max(dates))}" if len(set(dates)) > 1
                  else f", le {date_fr(dates[0])}")
    texte += (". Dernier : " if n == 1 else ". Derniers : ") + " ; ".join(
        f"{date_fr(d.get('date'))}, {_commune(i)}" for d, i in arretes[:ARRETES_CITES]) + "."
    if sanctions:
        texte += (f" Le titre de {sanctions} de ces documents mentionne une amende ou une astreinte "
                  "administrative.")
    if levees:
        texte += f" {levees} arrêté{'s' if levees > 1 else ''} de levée de mise en demeure publié{'s' if levees > 1 else ''}."
    texte += (" Une mise en demeure ordonne de respecter, dans un délai fixé, les prescriptions "
              "applicables à l'installation. Un arrêté pris avant un changement d'exploitant peut "
              "viser l'exploitant précédent.")
    return texte, {"dernier": arretes[0], "nombre": n, "sanctions": sanctions}


# --- normalisation ------------------------------------------------------------------

def date_recolte(dossier: Path, config: dict) -> str:
    m = dossier / "recolte.json"
    if m.exists():
        return json.loads(m.read_text("utf-8"))["fin"][:10]
    return config["date_extraction"]


def construire_source(config: dict, date_donnees: str, date_consultation: str, version: str) -> Source:
    return Source(
        id=SOURCE_ID, nom=config["nom"], producteur=config["producteur"], url=config["url"],
        licence=config["licence"], licence_url=config["licence_url"],
        attribution=config["attribution"], date_donnees=date_donnees,
        date_consultation=date_consultation, version=version,
        url_telechargement=config["api"], note=config.get("note"),
    )


def normaliser_source(dossier: Path, connus: dict[str, str], config: dict,
                      donnees: list[dict] | None = None,
                      date_consultation: str | None = None) -> dict:
    """`donnees` : installations déjà lues (`lire`) ; `connus` : SIREN → entité."""
    date_consultation = date_consultation or datetime.now(timezone.utc).isoformat(timespec="seconds")
    installations = donnees if donnees is not None else lire(dossier)
    date_donnees = date_recolte(dossier, config)
    par_siren: dict[str, list[dict]] = {}
    for i in installations:
        s = _siren(i.get("siret"))
        if s:
            par_siren.setdefault(s, []).append(i)
    faits = []
    compte = {"installations": len(installations), "avec_siret": sum(len(v) for v in par_siren.values()),
              "societes": len(par_siren), "rattachees": 0, "faits_installations": 0,
              "faits_mises_en_demeure": 0, "arretes": 0, "sanctions": 0}
    for s, installs in sorted(par_siren.items()):
        if s not in connus:
            continue
        compte["rattachees"] += 1
        actives = [i for i in installs if suivie(i)]
        if actives:
            principale = sorted(actives, key=lambda i: (i.get("seveso") != "Seveso seuil haut",
                                                        i.get("seveso") != "Seveso seuil bas",
                                                        i.get("regime") != "Autorisation", i["aiot"]))[0]
            faits.append(Fait(
                id=f"{SOURCE_ID}:installations:{s}", entite=connus[s], theme="environnement",
                nature="icpe_installations", date=date_donnees,
                texte=texte_installations(actives, date_donnees), source=SOURCE_ID,
                url=FICHE.format(id=principale["aiot"])))
            compte["faits_installations"] += 1
        if any(mises_en_demeure(i) for i in installs):
            texte, r = texte_mises_en_demeure(installs)
            doc, inst = r["dernier"]
            faits.append(Fait(
                id=f"{SOURCE_ID}:mises_en_demeure:{s}", entite=connus[s], theme="environnement",
                nature="icpe_mise_en_demeure", date=doc.get("date") or date_donnees,
                texte=texte, source=SOURCE_ID, url=FICHE.format(id=inst["aiot"])))
            compte["faits_mises_en_demeure"] += 1
            compte["arretes"] += r["nombre"]
            compte["sanctions"] += r["sanctions"]
    return {
        "source": construire_source(config, date_donnees, date_consultation, date_donnees),
        "faits": faits,
        "compte": compte,
        "avertissements": [],
    }
