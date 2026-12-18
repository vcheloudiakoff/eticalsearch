"""Import des annonces du BODACC (DILA, Licence Ouverte) pour les sociétés connues.

Le BODACC publie les événements légaux d'une société : création,
modifications (capital, administration, nom…), ventes et apports, scissions,
procédures collectives, radiations. Jamais la liste des actionnaires.

On n'interroge que les SIREN déjà présents dans la base (Sirene), par lots,
via l'export de la plateforme bodacc-datadila. Les dépôts de comptes (plus
de la moitié des annonces, sans contenu) sont exclus.

Chaque lot téléchargé est gardé dans data/raw/bodacc/<date d'extraction>/ :
relancer l'import avec la même date rejoue exactement les mêmes annonces.

Chaque annonce devient un fait (thème « juridique ») rattaché à chacune des
sociétés connues qu'elle cite, avec son texte officiel mis en forme sans
interprétation et le lien vers l'annonce sur bodacc.fr.
"""

from __future__ import annotations

import gzip
import hashlib
import json
import re
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

from ..modele import Fait, Source
from ..normalisation import nettoyer

SOURCE_ID = "bodacc"
API = "https://bodacc-datadila.opendatasoft.com/api/explore/v2.1/catalog/datasets/annonces-commerciales/exports/jsonl"
AGENT = "Eticalsearch-import/0.1 (logiciel libre, AGPL-3.0)"
CHAMPS = ("id,dateparution,familleavis,familleavis_lib,typeavis_lib,registre,tribunal,"
          "listepersonnes,modificationsgenerales,acte,jugement,radiationaurcs,divers,"
          "listeprecedentproprietaire,listeprecedentexploitant,url_complete")
TAILLE_LOT = 250


# --- téléchargement -----------------------------------------------------------

def _url_lot(sirens: list[str]) -> str:
    where = 'familleavis != "dpc" and registre in (' + ",".join(f'"{s}"' for s in sirens) + ")"
    return API + "?" + urllib.parse.urlencode({"where": where, "select": CHAMPS})


def telecharger_source(config: dict, sirens: list[str], dossier_raw: Path) -> list[Path]:
    """Télécharge les annonces par lots ; un lot déjà présent n'est pas refait."""
    dossier = dossier_raw / SOURCE_ID / config["date_extraction"]
    dossier.mkdir(parents=True, exist_ok=True)
    sirens = sorted(set(sirens))
    chemins = []
    for i in range(0, len(sirens), TAILLE_LOT):
        lot = sirens[i:i + TAILLE_LOT]
        empreinte = hashlib.sha256(",".join(lot).encode()).hexdigest()[:16]
        chemin = dossier / f"lot-{empreinte}.jsonl.gz"
        if not chemin.exists():
            requete = urllib.request.Request(_url_lot(lot), headers={"User-Agent": AGENT})
            with urllib.request.urlopen(requete, timeout=300) as r:
                contenu = r.read()
            temporaire = chemin.with_suffix(".part")
            temporaire.write_bytes(gzip.compress(contenu))
            temporaire.rename(chemin)
        chemins.append(chemin)
    return chemins


def lire_lots(chemins: list[Path]):
    for chemin in chemins:
        with gzip.open(chemin, "rt", encoding="utf-8") as f:
            for ligne in f:
                if ligne.strip():
                    yield json.loads(ligne)


# --- mise en forme ----------------------------------------------------------------

# séquences UTF-8 lues à tort en Latin-1 : 2 octets (« Ã© ») ou 3 (« â\x80\x99 » = ’)
_DOUBLE_ENCODAGE = re.compile(r"[ÃÂ][\u0080-\u00bf]|â[\u0080-\u0082][\u0080-\u00bf]")


def reparer(texte: str) -> str:
    """Corrige le double encodage de certaines annonces anciennes (« ThÃ©nard »).

    Seules les séquences typiques (« Ã© », « Ã¨ »…) sont réparées, une à une,
    pour ne pas abîmer un texte qui mélange les deux encodages.
    """
    def un(m: re.Match) -> str:
        try:
            return m.group(0).encode("latin-1").decode("utf-8")
        except (UnicodeEncodeError, UnicodeDecodeError):
            return m.group(0)
    return _DOUBLE_ENCODAGE.sub(un, texte)


def _json(valeur):
    if not valeur:
        return None
    if isinstance(valeur, (dict, list)):
        return valeur
    try:
        return json.loads(valeur)
    except (TypeError, ValueError):
        return None


def _personnes(valeur) -> list[dict]:
    v = _json(valeur)
    if not v:
        return []
    p = v.get("personne") if isinstance(v, dict) else v
    if isinstance(p, dict):
        return [p]
    return [x for x in (p or []) if isinstance(x, dict)]


def _siren(personne: dict) -> str | None:
    n = personne.get("numeroImmatriculation")
    n = n.get("numeroIdentification") if isinstance(n, dict) else None
    return _texte(n).replace(" ", "") or None


def _montant(m: str) -> str:
    try:
        x = float(m)
    except ValueError:
        return m
    entier = f"{x:,.2f}".replace(",", " ").replace(".00", "").replace(".", ",")
    return entier


def _texte(v) -> str:
    """Texte d'une valeur qui peut être une chaîne, une liste ou un dictionnaire."""
    if v is None:
        return ""
    if isinstance(v, str):
        return reparer(v)  # avant tout nettoyage des espaces (« Ã\xa0 » = « à »)
    if isinstance(v, list):
        return " ".join(_texte(x) for x in v if x)
    if isinstance(v, dict):
        return " ".join(_texte(x) for x in v.values() if x)
    return str(v)


def _nom(p: dict) -> str:
    if p.get("denomination"):
        return nettoyer(_texte(p["denomination"]))
    morceaux = [_texte(p.get("prenom")), _texte(p.get("nom"))]
    return nettoyer(" ".join(m for m in morceaux if m)) or "?"


def mettre_en_forme(a: dict, siren_concerne: str) -> str:
    """Texte factuel d'une annonce, pour la société `siren_concerne`."""
    lignes: list[str] = []
    titre = a.get("familleavis_lib") or "Annonce"
    if a.get("typeavis_lib") and a["typeavis_lib"] != "Avis initial":
        titre += f" ({_texte(a['typeavis_lib']).lower()})"
    lignes.append(titre + ".")

    personnes = _personnes(a.get("listepersonnes"))
    principale = next((p for p in personnes if _siren(p) == siren_concerne), None)
    if principale is None and personnes:
        autre = personnes[0]
        siren_autre = _siren(autre)
        lignes.append(f"Concerne {_nom(autre)}" + (f" (SIREN {siren_autre})" if siren_autre else "") + ".")

    modif = _json(a.get("modificationsgenerales")) or {}
    if isinstance(modif, dict) and modif.get("descriptif"):
        d = _texte(modif["descriptif"])
        lignes.append(d[:1].upper() + d[1:] + ("" if d.endswith(".") else "."))

    p = principale or {}
    if isinstance(p.get("capital"), dict) and p["capital"].get("montantCapital"):
        c = p["capital"]
        lignes.append(f"Capital : {_montant(_texte(c['montantCapital']))} {_texte(c.get('devise'))}".strip() + ".")
    if p.get("administration"):
        lignes.append(f"Administration : {_texte(p['administration']).strip().rstrip('.')}.")
    if p.get("nomCommercial") and "nom commercial" in (modif.get("descriptif", "") if isinstance(modif, dict) else ""):
        lignes.append(f"Nom commercial : {_texte(p['nomCommercial'])}.")

    acte = _json(a.get("acte")) or {}
    if isinstance(acte, dict):
        if isinstance(acte.get("creation"), dict) and acte["creation"].get("categorieCreation"):
            lignes.append(_texte(acte["creation"]["categorieCreation"]).rstrip(".") + ".")
        if isinstance(acte.get("vente"), dict) and acte["vente"].get("categorieVente"):
            lignes.append(_texte(acte["vente"]["categorieVente"]).rstrip(".") + ".")
        if acte.get("descriptif"):
            lignes.append(nettoyer(_texte(acte["descriptif"])))

    jugement = _json(a.get("jugement")) or {}
    if isinstance(jugement, dict) and jugement.get("nature"):
        j = f"Jugement : {_texte(jugement['nature'])}"
        if jugement.get("date"):
            j += f" du {_texte(jugement['date'])}"
        lignes.append(j + ".")
        if jugement.get("complementJugement"):
            lignes.append(nettoyer(_texte(jugement["complementJugement"])))

    radiation = _json(a.get("radiationaurcs")) or {}
    if isinstance(radiation, dict) and radiation:
        if _texte(radiation.get("radiationPM")).upper() == "O":
            lignes.append("Radiation de la société du registre du commerce et des sociétés.")
        if radiation.get("commentaire"):
            lignes.append(nettoyer(_texte(radiation["commentaire"])))

    for precedent in _personnes(a.get("listeprecedentproprietaire")):
        s = _siren(precedent)
        lignes.append(f"Précédent propriétaire : {_nom(precedent)}" + (f" (SIREN {s})" if s else "") + ".")

    divers = _json(a.get("divers"))
    if isinstance(divers, dict) and divers.get("texte"):
        lignes.append(nettoyer(_texte(divers["texte"])))

    return " ".join(lignes)


# --- normalisation -------------------------------------------------------------------

def construire_source(config: dict, date_consultation: str, version: str) -> Source:
    return Source(
        id=SOURCE_ID, nom=config["nom"], producteur=config["producteur"], url=config["url"],
        licence=config["licence"], licence_url=config["licence_url"],
        attribution=config["attribution"], date_donnees=config["date_extraction"],
        date_consultation=date_consultation, version=version,
        url_telechargement=API, note=config.get("note"),
    )


def normaliser_source(chemins: list[Path], sirens_connus: dict[str, str], config: dict,
                      date_consultation: str | None = None) -> dict:
    """`sirens_connus` : SIREN → identifiant d'entité."""
    date_consultation = date_consultation or datetime.now(timezone.utc).isoformat(timespec="seconds")
    faits: dict[str, Fait] = {}
    lues = 0
    empreinte = hashlib.sha256()
    for a in lire_lots(chemins):
        lues += 1
        empreinte.update(a["id"].encode())
        registre = {s.replace(" ", "") for s in (a.get("registre") or [])}
        for siren in sorted(registre & sirens_connus.keys()):
            fid = f"{SOURCE_ID}:{a['id']}:{siren}"
            if fid in faits:
                continue
            # autres sociétés connues citées par l'annonce : liens de navigation
            citees = []
            for p in _personnes(a.get("listepersonnes")) + _personnes(a.get("listeprecedentproprietaire")):
                s = _siren(p)
                if s and s != siren and s in sirens_connus and sirens_connus[s] not in [
                        e for c in citees for e in c["entites"]]:
                    citees.append({"libelle": _nom(p), "entites": [sirens_connus[s]]})
            faits[fid] = Fait(
                id=fid, entite=sirens_connus[siren], theme="juridique",
                nature=f"bodacc_{a.get('familleavis') or 'annonce'}",
                date=a["dateparution"], texte=mettre_en_forme(a, siren),
                source=SOURCE_ID, url=a.get("url_complete"), references=citees,
            )
    return {
        "source": construire_source(config, date_consultation, empreinte.hexdigest()[:16]),
        "faits": list(faits.values()),
        "lues": lues,
        "avertissements": [],
    }
