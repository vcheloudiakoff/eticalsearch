"""Import Wikidata (CC0) : maisons d'édition françaises et leurs détenteurs.

Au moment de l'import seulement (le site n'interroge jamais Wikidata) :
1. graines : les éléments « maison d'édition » ou « maison d'édition de
   livres » dont le pays est la France ;
2. leurs détenteurs, en remontant : « organisation mère » (P749) et
   « propriétaire » (P127), meilleur rang seulement (déclaration préférée
   s'il y en a une, sinon les normales), sans les déclarations closes (date
   de fin passée) ; part (P1107) et date (P585) quand elles sont données ;
3. nom, SIREN (P1616), pays et nature (personne ou non) de chaque élément ;
4. les éléments portant les SIREN de la table mdiplo_sirene, pour confirmer
   les rapprochements douteux.

Par l'API classique (recherche, wbgetentities), requêtes espacées, refus
respectés ; l'extraction gardée dans data/raw/wikidata est réutilisée pendant
`reutiliser_jours`.

Identifiants : `organisation:siren-<SIREN>` si Wikidata donne un SIREN (même
forme que Sirene et le registre), sinon `personne:wikidata-<Q>` ou
`organisation:wikidata-<Q>`.
"""

from __future__ import annotations

import hashlib
import json
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from ..modele import Entite, Lien, Source
from ..normalisation import nettoyer

SOURCE_ID = "wikidata"
AGENT = "Eticalsearch/0.1 (logiciel libre, AGPL-3.0)"

# --- interrogation -----------------------------------------------------------------
# Par l'API classique de Wikidata (recherche et wbgetentities) : le service de
# requêtes SPARQL était saturé le 18/12/2026 (délai dépassé même sur deux
# éléments).

API = "https://www.wikidata.org/w/api.php"
PAR_LOT = 50  # maximum de wbgetentities


class Requeteur:
    """Appels à l'API espacés d'au moins `intervalle` secondes, refus (429,
    maxlag) respectés. Chaque réponse est gardée dans `cache` : une extraction
    interrompue reprend où elle s'est arrêtée."""

    def __init__(self, intervalle: float, dormir=time.sleep, horloge=time.monotonic,
                 cache: Path | None = None):
        self.intervalle, self._dormir, self._horloge = intervalle, dormir, horloge
        self._dernier = None
        self.cache = cache

    def __call__(self, **params) -> dict:
        cle = urllib.parse.urlencode(sorted(params.items()))
        fichier = None
        if self.cache is not None:
            fichier = self.cache / (hashlib.sha256(cle.encode()).hexdigest()[:20] + ".json")
            if fichier.exists():
                return json.loads(fichier.read_text(encoding="utf-8"))
        resultat = self._interroger(params)
        if fichier is not None:
            fichier.parent.mkdir(parents=True, exist_ok=True)
            fichier.write_text(json.dumps(resultat), encoding="utf-8")
        return resultat

    def _interroger(self, params: dict) -> dict:
        for essai in range(8):
            if self._dernier is not None:
                reste = self.intervalle - (self._horloge() - self._dernier)
                if reste > 0:
                    self._dormir(reste)
            self._dernier = self._horloge()
            # pas de maxlag : lecture seule, espacée ; sur Wikidata il suit aussi le
            # retard du service SPARQL, en panne le 18/12/2026, et bloquerait tout
            corps = urllib.parse.urlencode({**params, "format": "json"}).encode()
            r = urllib.request.Request(API, data=corps, method="POST", headers={
                "User-Agent": AGENT, "Content-Type": "application/x-www-form-urlencoded"})
            try:
                with urllib.request.urlopen(r, timeout=120) as rep:
                    d = json.load(rep)
            except urllib.error.HTTPError as e:
                if e.code not in (429, 500, 502, 503, 504):
                    raise
                attente = int(e.headers.get("Retry-After") or 30)
                print(f"  Wikidata : refus {e.code}, nouvel essai dans {attente} s", file=sys.stderr, flush=True)
                self._dormir(attente)
                self._dernier = None
                continue
            if (d.get("error") or {}).get("code") == "maxlag":
                print("  Wikidata : serveurs chargés, nouvel essai dans 10 s", file=sys.stderr, flush=True)
                self._dormir(10)
                continue
            if "error" in d:
                raise RuntimeError(f"Wikidata : {d['error'].get('code')}")
            return d
        raise RuntimeError("Wikidata refuse les requêtes ; réessayer plus tard")


def chercher_tous(requeter, expression: str) -> list[str]:
    """Tous les éléments d'une recherche (au plus 10 000)."""
    sortie, offset = [], 0
    while offset is not None and offset < 10000:
        d = requeter(action="query", list="search", srsearch=expression, srlimit=500,
                     sroffset=offset, srnamespace=0, srprop="")
        sortie += [x["title"] for x in d["query"]["search"]]
        offset = (d.get("continue") or {}).get("sroffset")
    return sortie


def lire_elements(requeter, qids: list[str]) -> dict:
    sortie = {}
    for i in range(0, len(qids), PAR_LOT):
        d = requeter(action="wbgetentities", ids="|".join(qids[i:i + PAR_LOT]),
                     props="labels|descriptions|claims", languages="fr|en")
        sortie.update({q: e for q, e in d.get("entities", {}).items() if "missing" not in e})
    return sortie


def _valeur(snak: dict):
    v = (snak.get("datavalue") or {}).get("value")
    if isinstance(v, dict):
        return v.get("id") or v.get("time") or v.get("amount")
    return v


def meilleures(element: dict, prop: str) -> list[dict]:
    """Déclarations du meilleur rang : les préférées s'il y en a, sinon les normales."""
    decl = [c for c in element.get("claims", {}).get(prop, []) if c.get("rank") != "deprecated"]
    preferees = [c for c in decl if c.get("rank") == "preferred"]
    return preferees or decl


def _qualif(c: dict, p: str):
    vals = [_valeur(x) for x in c.get("qualifiers", {}).get(p, [])]
    return vals[0] if vals else None


def _date_wd(v: str | None) -> str | None:
    """« +2024-12-18T00:00:00Z » → « 2024-12-18 » ; mois ou jour inconnus (00) → 01."""
    if not v or v.startswith("-"):
        return None
    j = v.lstrip("+")[:10]
    an, mois, jour = j.split("-")
    return f"{an}-{mois if mois != '00' else '01'}-{jour if jour != '00' else '01'}"


def _infos(e: dict) -> dict:
    lab, desc = e.get("labels", {}), e.get("descriptions", {})
    sirens = [_valeur(c["mainsnak"]) for c in meilleures(e, "P1616")]
    return {"nomfr": (lab.get("fr") or {}).get("value"), "nomen": (lab.get("en") or {}).get("value"),
            "siren": sirens[0] if sirens else None,
            "humain": "oui" if "Q5" in [_valeur(c["mainsnak"]) for c in meilleures(e, "P31")] else None,
            "pays_qid": [_valeur(c["mainsnak"]) for c in meilleures(e, "P17")],
            # préfixes ISBN d'éditeur (P3035), sans tirets : « 978-2-246 » → « 9782246 »
            "prefixes_isbn": sorted({str(_valeur(c["mainsnak"])).replace("-", "").replace(" ", "")
                                     for c in meilleures(e, "P3035") if _valeur(c["mainsnak"])}),
            "description": (desc.get("fr") or {}).get("value")}


def extraire(config: dict, sirens_a_verifier: list[str], requeter) -> dict:
    """Interroge Wikidata ; renvoie l'extraction brute (JSON sérialisable)."""
    print("Wikidata : maisons d'édition françaises…", file=sys.stderr, flush=True)
    graines = sorted({q for c in config["classes"]
                      for q in chercher_tous(requeter, f"haswbstatement:P31={c} haswbstatement:P17=Q142")}
                     # éditeurs français qui ont un préfixe ISBN, quelle que soit leur classe
                     | set(chercher_tous(requeter, "haswbstatement:P3035 haswbstatement:P17=Q142")))
    declarations, elements, a_voir = [], {}, list(graines)
    for niveau in range(config.get("profondeur_max", 6)):
        a_voir = sorted(q for q in set(a_voir) if q not in elements)
        if not a_voir:
            break
        print(f"Wikidata : niveau {niveau + 1}, {len(a_voir)} éléments…", file=sys.stderr, flush=True)
        lus = lire_elements(requeter, a_voir)
        elements.update(lus)
        suivants = []
        for q, e in lus.items():
            for prop in ("P749", "P127"):
                for c in meilleures(e, prop):
                    cible = _valeur(c["mainsnak"])
                    if not (isinstance(cible, str) and cible.startswith("Q")):
                        continue
                    refs = [_valeur(s) for r in c.get("references", []) for s in r.get("snaks", {}).get("P854", [])]
                    declarations.append({
                        "e": q, "prop": prop, "cible": cible, "part": _qualif(c, "P1107"),
                        "date": _date_wd(_qualif(c, "P585")), "debut": _date_wd(_qualif(c, "P580")),
                        "fin": _date_wd(_qualif(c, "P582")), "ref": refs[0] if refs else None})
                    suivants.append(cible)
        a_voir = suivants
    # éléments cités mais pas encore lus (au-delà de la profondeur) : nom seulement
    manquants = sorted({d["cible"] for d in declarations} - set(elements))
    elements.update(lire_elements(requeter, manquants))
    infos = {q: _infos(e) for q, e in elements.items()}
    pays = sorted({p for i in infos.values() for p in i["pays_qid"] if p})
    noms_pays = {q: ((e.get("labels", {}).get("fr") or {}).get("value"))
                 for q, e in lire_elements(requeter, pays).items()}
    for i in infos.values():
        i["pays"] = "|".join(n for p in i.pop("pays_qid") if (n := noms_pays.get(p))) or None
    sirens = {}
    for i in range(0, len(sirens_a_verifier), 20):
        lot = sirens_a_verifier[i:i + 20]
        trouves = chercher_tous(requeter, "haswbstatement:" + "|".join(f"P1616={s}" for s in lot))
        for q, e in lire_elements(requeter, trouves).items():
            inf = _infos(e)
            if inf["siren"]:
                sirens.setdefault(inf["siren"], []).append({"qid": q, "nom": inf["nomfr"] or inf["nomen"]})
    return {"extrait_le": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "graines": graines, "declarations": declarations, "infos": infos, "sirens": sirens}


def telecharger_source(config: dict, dossier_raw: Path, sirens_a_verifier: list[str],
                       requeter=None) -> Path:
    """Dernière extraction si elle a moins de `reutiliser_jours`, sinon une nouvelle."""
    dossier = dossier_raw / SOURCE_ID
    recentes = sorted(dossier.glob("*/extraction.json"))
    if recentes:
        jour = recentes[-1].parent.name
        if date.fromisoformat(jour) >= date.today() - timedelta(days=config.get("reutiliser_jours", 7)):
            return recentes[-1]
    chemin = dossier / date.today().isoformat() / "extraction.json"
    extraction = extraire(config, sirens_a_verifier, requeter or Requeteur(
        config.get("intervalle_s", 2), cache=chemin.parent / "reponses"))
    chemin.parent.mkdir(parents=True, exist_ok=True)
    chemin.write_text(json.dumps(extraction, ensure_ascii=False), encoding="utf-8")
    return chemin


# --- modèle -------------------------------------------------------------------------

def nom_element(q: str, infos: dict) -> str:
    i = infos.get(q) or {}
    return nettoyer(i.get("nomfr") or i.get("nomen") or q)


def id_element(q: str, infos: dict) -> str:
    i = infos.get(q) or {}
    siren = (i.get("siren") or "").replace(" ", "")
    if len(siren) == 9 and siren.isdigit():
        return f"organisation:siren-{siren}"
    return f"{'personne' if i.get('humain') else 'organisation'}:wikidata-{q}"


def _part(valeur: str | None) -> float | None:
    if valeur is None:
        return None
    try:
        p = float(valeur)
    except ValueError:
        return None
    p = p * 100 if p <= 1 else p
    return round(p, 2) if 0 < p <= 100 else None


def _pct(p: float) -> str:
    return f"{p:g}".replace(".", ",") + " %"


def _jour(valeur: str | None) -> str | None:
    return valeur[:10] if valeur and len(valeur) >= 10 and not valeur.startswith("-") else None


def normaliser_source(chemin: Path, config: dict) -> dict:
    x = json.loads(chemin.read_text(encoding="utf-8"))
    infos, extrait = x["infos"], x["extrait_le"][:10]
    aujourdhui = date.fromisoformat(extrait)
    source = Source(
        id=SOURCE_ID, nom=config["nom"], producteur=config["producteur"], url=config["url"],
        licence=config["licence"], licence_url=config["licence_url"], attribution=config["attribution"],
        date_donnees=extrait, date_consultation=x["extrait_le"], version=extrait,
        url_telechargement=API, note=config.get("note"))

    utiles = set(x["graines"]) | {d["e"] for d in x["declarations"]} | {d["cible"] for d in x["declarations"]}
    entites: dict[str, Entite] = {}
    qid_vers_id: dict[str, str] = {}
    for q in sorted(utiles):
        eid = id_element(q, infos)
        qid_vers_id[q] = eid
        i = infos.get(q) or {}
        if eid in entites:  # deux éléments Wikidata pour un même SIREN
            if q != entites[eid].identifiants.get("qid"):
                entites[eid].attributs[SOURCE_ID].setdefault("autres_qid", []).append(q)
            continue
        siren = eid.rsplit("-", 1)[1] if eid.startswith("organisation:siren-") else None
        entites[eid] = Entite(
            id=eid, nom=nom_element(q, infos), genre=eid.split(":")[0],
            identifiants={"qid": q, **({"siren": siren} if siren else {})},
            attributs={SOURCE_ID: {k: v for k, v in {
                "qid": q, "pays": i.get("pays") or None, "description": i.get("description"),
                "maison_edition": q in x["graines"] or None,
                "prefixes_isbn": i.get("prefixes_isbn") or None}.items() if v}},
            sources=[SOURCE_ID])

    liens, avertissements, vus = [], [], set()
    for d in x["declarations"]:
        fin = _jour(d.get("fin"))
        if fin and date.fromisoformat(fin) <= aujourdhui:
            continue  # déclaration close
        de, vers = qid_vers_id[d["cible"]], qid_vers_id[d["e"]]
        if de == vers:
            continue
        cle = (de, vers)
        if cle in vus:  # société mère et propriétaire à la fois : un seul lien
            continue
        vus.add(cle)
        part = _part(d.get("part"))
        quand = _jour(d.get("date"))
        debut = _jour(d.get("debut"))
        if part is not None:
            nature, qualif, brute = "capital", "égal à", _pct(part)
        else:
            nature = "controle"
            qualif = "société mère" if d["prop"] == "P749" else "propriétaire"
            brute = qualif
        if quand:
            brute += f", au {'/'.join(reversed(quand.split('-')))}"
        elif debut:
            brute += f", depuis {debut[:4]}"
        liens.append(Lien(
            id=f"{SOURCE_ID}:{d['e']}:{d['prop']}:{d['cible']}", de=de, vers=vers, nature=nature,
            part_min=part, part_max=part, qualificatif=qualif,
            valeur_brute=brute + " (Wikidata)", date=quand or extrait, source=SOURCE_ID,
            ids_source=[d["e"], d["cible"]] + ([d["ref"]] if d.get("ref") else [])))
    return {"source": source, "entites": list(entites.values()), "liens": liens,
            "qid_vers_id": qid_vers_id, "sirens": x.get("sirens") or {},
            "avertissements": avertissements}
