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
   les rapprochements douteux ;
5. (23/12/2026) les enseignes : pour chaque nom d'usage porté par au moins
   `enseignes.seuil` sociétés Sirene (« INTERMARCHE », 808 magasins), les
   éléments dont un libellé ou un alias est exactement ce nom (sans accents,
   casse, espaces ni ponctuation), puis leurs détenteurs comme en 2, avec en
   plus l'« exploitant » (P137) de l'enseigne. Un élément n'est retenu que
   s'il est français (P17) ou une chaîne de magasins (classes de la config),
   et s'il dit quelque chose de sa détention (P749, P127, P137) ou a un SIREN.
   Plusieurs éléments pour un même nom : le seul français s'il n'y en a qu'un,
   sinon aucun (doute, noté dans l'extraction).
6. (23/12/2026) les sociétés de droit étranger où s'arrête la chaîne du
   registre : l'import lit l'index `registre` (sociétés déjà consultées, que
   l'import n'écrit jamais) et en tire les noms des mères de forme étrangère
   nommées dans les comptes sans SIREN, et des sociétés dirigeantes sans
   SIREN (`meres_etrangeres`). Chaque nom est cherché tel quel, forme
   juridique ôtée (`comptes.cle_societe` : « Action Holding B.V. » =
   « ACTION HOLDING BV »), parmi les libellés et alias ; jamais approché. Un
   seul élément (non humain) doit porter ce nom, et dire qui le détient (P749,
   P127) ; plusieurs : aucun (doute noté). Puis ses détenteurs comme en 2.
   L'élément est marqué `mere_etrangere_de` ; le site relie la société
   française à lui (lien prouvé par ses comptes ou son registre) sans jamais
   interroger Wikidata.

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
from ..normalisation import cle_enseigne, nettoyer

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


def lire_elements(requeter, qids: list[str], props: str = "labels|descriptions|claims") -> dict:
    sortie = {}
    for i in range(0, len(qids), PAR_LOT):
        d = requeter(action="wbgetentities", ids="|".join(qids[i:i + PAR_LOT]),
                     props=props, languages="fr|en")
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


def _declarations(q: str, e: dict, props: tuple[str, ...]) -> list[dict]:
    sortie = []
    for prop in props:
        for c in meilleures(e, prop):
            cible = _valeur(c["mainsnak"])
            if not (isinstance(cible, str) and cible.startswith("Q")):
                continue
            refs = [_valeur(s) for r in c.get("references", []) for s in r.get("snaks", {}).get("P854", [])]
            sortie.append({
                "e": q, "prop": prop, "cible": cible, "part": _qualif(c, "P1107"),
                "date": _date_wd(_qualif(c, "P585")), "debut": _date_wd(_qualif(c, "P580")),
                "fin": _date_wd(_qualif(c, "P582")), "ref": refs[0] if refs else None})
    return sortie


def remonter(requeter, graines: list[str], profondeur: int, deja: dict | None = None,
             props_graines: tuple[str, ...] = ("P749", "P127")) -> tuple[list[dict], dict]:
    """Déclarations de détention des graines et de leurs détenteurs, niveau par
    niveau ; infos (nom, SIREN, pays…) de chaque élément rencontré. `deja` :
    éléments déjà lus (wbgetentities), pour ne pas les relire."""
    declarations, elements, a_voir = [], dict(deja or {}), list(graines)
    vus: set[str] = set()
    for niveau in range(profondeur):
        a_voir = sorted(q for q in set(a_voir) if q not in vus)
        if not a_voir:
            break
        print(f"Wikidata : niveau {niveau + 1}, {len(a_voir)} éléments…", file=sys.stderr, flush=True)
        elements.update(lire_elements(requeter, [q for q in a_voir if q not in elements]))
        suivants = []
        for q in a_voir:
            vus.add(q)
            e = elements.get(q)
            if e is None:
                continue
            # l'« exploitant » (P137) ne vaut que pour une enseigne, pas pour ses détenteurs
            decl = _declarations(q, e, props_graines if niveau == 0 else ("P749", "P127"))
            declarations += decl
            suivants += [d["cible"] for d in decl]
        a_voir = suivants
    # éléments cités mais pas encore lus (au-delà de la profondeur) : nom seulement
    manquants = sorted({d["cible"] for d in declarations} - set(elements))
    elements.update(lire_elements(requeter, manquants))
    utiles = set(graines) | {d["cible"] for d in declarations}
    infos = {q: _infos(e) for q, e in elements.items() if q in utiles}
    pays = sorted({p for i in infos.values() for p in i["pays_qid"] if p})
    noms_pays = {q: ((e.get("labels", {}).get("fr") or {}).get("value"))
                 for q, e in lire_elements(requeter, pays).items()}
    for i in infos.values():
        i["pays"] = "|".join(n for p in i.pop("pays_qid") if (n := noms_pays.get(p))) or None
    return declarations, infos


def extraire(config: dict, sirens_a_verifier: list[str], requeter) -> dict:
    """Interroge Wikidata ; renvoie l'extraction brute (JSON sérialisable)."""
    print("Wikidata : maisons d'édition françaises…", file=sys.stderr, flush=True)
    graines = sorted({q for c in config["classes"]
                      for q in chercher_tous(requeter, f"haswbstatement:P31={c} haswbstatement:P17=Q142")}
                     # éditeurs français qui ont un préfixe ISBN, quelle que soit leur classe
                     | set(chercher_tous(requeter, "haswbstatement:P3035 haswbstatement:P17=Q142")))
    declarations, infos = remonter(requeter, graines, config.get("profondeur_max", 6))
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


# --- enseignes ----------------------------------------------------------------------
# Une enseigne (nom d'usage de centaines de magasins indépendants) n'est pas le
# nom de sa tête de réseau ; Sirene ne dit rien des propriétaires, Wikidata
# souvent : « Intermarché » → propriétaire « Groupement Mousquetaires ».

# noms d'usage qui ne sont pas des enseignes (formes juridiques) ; les noms de
# moins de 4 caractères (sigles : « CDM », « ADP », « APC ») sont écartés aussi :
# à l'essai, ils désignaient dans Wikidata des laboratoires ou des sociétés
# sans rapport avec les magasins
_PAS_ENSEIGNE = {"sarl", "sas", "sasu", "sa", "eurl", "sc", "sci", "scp", "scm", "snc", "selarl",
                 "ste", "ets", "etablissements", "association", "ass", "gmbh", "bv", "ltd",
                 "earl", "gaec", "gie", "cabinet", "pharmacie"}


def enseignes_sirene(entites, seuil: int) -> dict[str, str]:
    """Noms d'usage portés par au moins `seuil` sociétés (autres que leur nom
    légal) : forme de comparaison → forme écrite la plus fréquente."""
    comptes: dict[str, int] = {}
    ecrites: dict[str, dict[str, int]] = {}
    for e in entites:
        propre = cle_enseigne(e.nom)
        vues = set()
        for a in e.alias:
            k = cle_enseigne(a)
            if len(k) < 4 or k == propre or k in vues or k in _PAS_ENSEIGNE:
                continue
            vues.add(k)
            comptes[k] = comptes.get(k, 0) + 1
            ecrites.setdefault(k, {})[a] = ecrites.get(k, {}).get(a, 0) + 1
    return {k: max(ecrites[k].items(), key=lambda x: (x[1], x[0]))[0]
            for k, n in sorted(comptes.items()) if n >= seuil}


def _noms(e: dict) -> set[str]:
    return ({cle_enseigne(v["value"]) for v in e.get("labels", {}).values()}
            | {cle_enseigne(a["value"]) for l in e.get("aliases", {}).values() for a in l})


def eligible(e: dict, chaines: set[str], societes: set[str]) -> bool:
    """Élément qui peut être une enseigne présente en France et qui dit
    quelque chose de sa détention : une chaîne de magasins (de tout pays :
    Lidl, Spar), ou une société ou marque française (P17) ; pas un
    laboratoire, un musée, un navire ou une personne qui porterait le même
    nom (essai du 23/12/2026 : « CDM », « Centre Leclerc », « Utile »)."""
    p31 = {_valeur(c["mainsnak"]) for c in meilleures(e, "P31")}
    if "Q5" in p31:
        return False
    francais = "Q142" in {_valeur(c["mainsnak"]) for c in meilleures(e, "P17")}
    if not (p31 & chaines or (francais and p31 & societes)):
        return False
    return any(meilleures(e, p) for p in ("P749", "P127", "P137", "P1616"))


def choisir(candidats: dict[str, dict]) -> tuple[list[str], str | None]:
    """Un nom, plusieurs éléments éligibles. Celui qui est déclaré détenteur ou
    exploitant d'un autre est écarté : on le retrouve en remontant (la marque
    « Yves Rocher » a pour exploitant la société Yves Rocher). Restent-ils
    plusieurs : le seul français s'il n'y en a qu'un, sinon aucun.
    Renvoie (retenus, raison du doute)."""
    cibles = {_valeur(c["mainsnak"]) for e in candidats.values()
              for p in ("P749", "P127", "P137") for c in meilleures(e, p)}
    restants = {q: e for q, e in candidats.items() if q not in cibles} or candidats
    if len(restants) <= 1:
        return sorted(restants), None
    francais = [q for q, e in restants.items()
                if "Q142" in {_valeur(c["mainsnak"]) for c in meilleures(e, "P17")}]
    if len(francais) == 1:
        return francais, None
    return [], f"{len(restants)} éléments portent ce nom ({', '.join(sorted(restants))})"


def extraire_enseignes(config: dict, noms: dict[str, str], requeter) -> dict:
    """Pour chaque enseigne (forme de comparaison → forme écrite), les éléments
    Wikidata de même nom exactement, puis leurs détenteurs."""
    print(f"Wikidata : {len(noms)} enseignes…", file=sys.stderr, flush=True)
    candidats: dict[str, set[str]] = {}
    for cle, ecrite in sorted(noms.items()):
        d = requeter(action="wbsearchentities", search=ecrite, language="fr", uselang="fr",
                     limit=10, type="item")
        for x in d.get("search", []):
            candidats.setdefault(x["id"], set()).add(cle)
    props = "labels|aliases|descriptions|claims"
    lus = lire_elements(requeter, sorted(candidats), props=props)
    chaines, societes = set(config.get("chaines") or []), set(config.get("societes") or [])
    par_nom: dict[str, dict[str, dict]] = {}
    for q, e in lus.items():
        for cle in candidats[q] & _noms(e):  # vérifié sur les libellés et alias, pas sur la recherche
            if eligible(e, chaines, societes):
                par_nom.setdefault(cle, {})[q] = e
    enseignes, doutes = {}, {}
    for cle, cands in sorted(par_nom.items()):
        retenus, doute = choisir(cands)
        if retenus:
            enseignes[cle] = retenus
        else:
            doutes[cle] = doute
    graines = sorted({q for qs in enseignes.values() for q in qs})
    declarations, infos = remonter(requeter, graines, config.get("profondeur_max", 6),
                                   deja={q: lus[q] for q in graines},
                                   props_graines=("P749", "P127", "P137"))
    return {"extrait_le": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "noms_cherches": sorted(noms), "enseignes": enseignes, "doutes": doutes,
            "graines": graines, "declarations": declarations, "infos": infos}


def telecharger_enseignes(config: dict, dossier_raw: Path, noms: dict[str, str],
                          requeter=None) -> Path | None:
    """Dernière extraction des enseignes si elle a moins de `reutiliser_jours`
    et couvre tous les noms demandés, sinon une nouvelle. Aucun nom (import
    sans Sirene) : la dernière extraction, quelle que soit sa date, ou rien."""
    c = config.get("enseignes") or {}
    dossier = dossier_raw / SOURCE_ID
    recentes = sorted(dossier.glob("*/enseignes.json"))
    if not noms:
        return recentes[-1] if recentes else None
    if recentes:
        jour = recentes[-1].parent.name
        cherches = set(json.loads(recentes[-1].read_text(encoding="utf-8")).get("noms_cherches") or [])
        if (date.fromisoformat(jour) >= date.today() - timedelta(days=config.get("reutiliser_jours", 7))
                and set(noms) <= cherches):
            return recentes[-1]
    chemin = dossier / date.today().isoformat() / "enseignes.json"
    extraction = extraire_enseignes({**c, "profondeur_max": config.get("profondeur_max", 6)}, noms,
                                    requeter or Requeteur(config.get("intervalle_s", 2),
                                                          cache=chemin.parent / "reponses"))
    chemin.parent.mkdir(parents=True, exist_ok=True)
    chemin.write_text(json.dumps(extraction, ensure_ascii=False), encoding="utf-8")
    return chemin


# --- sociétés de droit étranger nommées au registre ------------------------------------
# La chaîne du registre s'arrête sur une société sans SIREN (mère de droit
# étranger nommée dans les comptes, dirigeante non immatriculée en France).
# Wikidata la connaît souvent (« Action Holding B.V. » → 3i Group).

def meres_etrangeres(resumes, roles: dict | None = None) -> dict[str, str]:
    """Noms des sociétés sans SIREN où s'arrête la chaîne, d'après les résumés
    du registre (index `registre`) : forme de comparaison → forme écrite.
    Mères nommées dans les comptes : seulement de forme étrangère (BV, GmbH,
    Ltd…) et sans SIREN, ni écrit ni retrouvé par le nom. Dirigeantes : sans
    SIREN, hors commissaires aux comptes."""
    from ..inpi import comptes, pistes
    roles = roles or {}
    noms: dict[str, str] = {}

    def ajouter(nom: str) -> None:
        cle = comptes.cle_societe(nom)
        if len(cle) >= 3:
            noms.setdefault(cle, nettoyer(nom))

    for r in resumes:
        for m in pistes.meres_lues(r):
            if not (m.get("siren") or m.get("siren_nom")) and comptes.etrangere(m["nom"]):
                ajouter(m["nom"])
        for d in r.get("dirigeants") or []:
            if (d.get("type") == "societe" and not d.get("siren") and d.get("nom")
                    and not (roles.get(d.get("role") or "") or {}).get("controle")):
                ajouter(d["nom"])
    return dict(sorted(noms.items()))


def _noms_societe(e: dict) -> set[str]:
    from ..inpi.comptes import cle_societe
    return ({cle_societe(v["value"]) for v in e.get("labels", {}).values()}
            | {cle_societe(a["value"]) for l in e.get("aliases", {}).values() for a in l})


def extraire_meres(config: dict, noms: dict[str, str], requeter) -> dict:
    """Pour chaque nom (forme de comparaison → forme écrite), l'élément
    Wikidata qui porte exactement ce nom, puis ses détenteurs (P749, P127)."""
    from ..inpi.comptes import sans_forme
    from ..normalisation import normaliser
    print(f"Wikidata : {len(noms)} sociétés étrangères nommées au registre…", file=sys.stderr, flush=True)
    candidats: dict[str, set[str]] = {}
    for cle, ecrite in sorted(noms.items()):
        # recherche par début de libellé : sans la forme, « action holding »
        # trouve aussi « Action Holding B.V. » ; en français puis en anglais
        texte = sans_forme(normaliser(ecrite)) or ecrite
        for langue in ("fr", "en"):
            d = requeter(action="wbsearchentities", search=texte, language=langue, uselang=langue,
                         limit=10, type="item")
            for x in d.get("search", []):
                candidats.setdefault(x["id"], set()).add(cle)
    lus = lire_elements(requeter, sorted(candidats), props="labels|aliases|descriptions|claims")
    par_nom: dict[str, dict[str, dict]] = {}
    for q, e in lus.items():
        if "Q5" in {_valeur(c["mainsnak"]) for c in meilleures(e, "P31")}:
            continue  # une personne qui porterait le même nom
        for cle in candidats[q] & _noms_societe(e):  # vérifié sur les libellés et alias
            par_nom.setdefault(cle, {})[q] = e
    meres, doutes, sans_detenteur = {}, {}, []
    for cle in sorted(noms):
        cands = par_nom.get(cle) or {}
        # celui qui est déclaré détenteur de l'autre se retrouve en remontant
        cibles = {_valeur(c["mainsnak"]) for e in cands.values() for p in ("P749", "P127") for c in meilleures(e, p)}
        restants = {q: e for q, e in cands.items() if q not in cibles} or cands
        if len(restants) > 1:
            doutes[cle] = f"{len(restants)} éléments portent ce nom ({', '.join(sorted(restants))})"
        elif restants:
            (q, e), = restants.items()
            if any(meilleures(e, p) for p in ("P749", "P127")):
                meres[cle] = [q]
            else:
                sans_detenteur.append(cle)
    graines = sorted({q for qs in meres.values() for q in qs})
    declarations, infos = remonter(requeter, graines, config.get("profondeur_max", 6),
                                   deja={q: lus[q] for q in graines})
    return {"extrait_le": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "noms_cherches": sorted(noms), "meres": meres, "doutes": doutes,
            "sans_detenteur": sans_detenteur, "graines": graines,
            "declarations": declarations, "infos": infos}


def telecharger_meres(config: dict, dossier_raw: Path, noms: dict[str, str],
                      requeter=None) -> Path | None:
    """Dernière extraction des sociétés étrangères si elle a moins de
    `reutiliser_jours` et couvre tous les noms, sinon une nouvelle. Aucun nom
    (registre vide ou injoignable) : la dernière extraction, ou rien."""
    dossier = dossier_raw / SOURCE_ID
    recentes = sorted(dossier.glob("*/meres_etrangeres.json"))
    if not noms:
        return recentes[-1] if recentes else None
    if recentes:
        jour = recentes[-1].parent.name
        cherches = set(json.loads(recentes[-1].read_text(encoding="utf-8")).get("noms_cherches") or [])
        if (date.fromisoformat(jour) >= date.today() - timedelta(days=config.get("reutiliser_jours", 7))
                and set(noms) <= cherches):
            return recentes[-1]
    chemin = dossier / date.today().isoformat() / "meres_etrangeres.json"
    extraction = extraire_meres({"profondeur_max": config.get("profondeur_max", 6)}, noms,
                                requeter or Requeteur(config.get("intervalle_s", 2),
                                                      cache=chemin.parent / "reponses"))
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


def normaliser_source(chemin: Path, config: dict, chemin_enseignes: Path | None = None,
                      chemin_meres: Path | None = None) -> dict:
    """`chemin_enseignes` : extraction des enseignes (telecharger_enseignes) ;
    `chemin_meres` : celle des sociétés étrangères nommées au registre
    (telecharger_meres) ; ajoutées à celle des maisons d'édition."""
    x = json.loads(chemin.read_text(encoding="utf-8"))
    editeurs = set(x["graines"])
    ens = json.loads(chemin_enseignes.read_text(encoding="utf-8")) if chemin_enseignes else {}
    mer = json.loads(chemin_meres.read_text(encoding="utf-8")) if chemin_meres else {}
    for autre in (ens, mer):
        if autre:
            deja = {json.dumps(d, sort_keys=True) for d in x["declarations"]}
            x = {**x, "graines": sorted(set(x["graines"]) | set(autre["graines"])),
                 "declarations": x["declarations"] + [d for d in autre["declarations"]
                                                      if json.dumps(d, sort_keys=True) not in deja],
                 "infos": {**autre["infos"], **x["infos"]}}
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
                "maison_edition": q in editeurs or None,
                "prefixes_isbn": i.get("prefixes_isbn") or None}.items() if v}},
            sources=[SOURCE_ID])

    # enseignes : forme de comparaison du nom d'usage des magasins, cherchée
    # telle quelle par la recherche (recherche.py, reseau) ; jamais approchée
    for cle, qids in sorted((ens.get("enseignes") or {}).items()):
        for q in qids:
            attr = entites[qid_vers_id[q]].attributs[SOURCE_ID]
            if cle not in attr.setdefault("enseigne_de", []):
                attr["enseigne_de"].append(cle)

    # sociétés étrangères : forme de comparaison du nom écrit au registre,
    # cherchée telle quelle par le site (api/app.py, registre.vers_modele)
    for cle, qids in sorted((mer.get("meres") or {}).items()):
        for q in qids:
            attr = entites[qid_vers_id[q]].attributs[SOURCE_ID]
            if cle not in attr.setdefault("mere_etrangere_de", []):
                attr["mere_etrangere_de"].append(cle)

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
            qualif = {"P749": "société mère", "P137": "exploitant"}.get(d["prop"], "propriétaire")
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
    avertissements += [f"enseigne « {cle} » : aucun élément retenu, {raison}"
                       for cle, raison in sorted((ens.get("doutes") or {}).items())]
    avertissements += [f"société étrangère « {cle} » : aucun élément retenu, {raison}"
                       for cle, raison in sorted((mer.get("doutes") or {}).items())]
    return {"source": source, "entites": list(entites.values()), "liens": liens,
            "qid_vers_id": qid_vers_id, "sirens": x.get("sirens") or {},
            "enseignes": {cle: [qid_vers_id[q] for q in qs]
                          for cle, qs in (ens.get("enseignes") or {}).items()},
            "meres_etrangeres": {cle: [qid_vers_id[q] for q in qs]
                                 for cle, qs in (mer.get("meres") or {}).items()},
            "meres_cherchees": len(mer.get("noms_cherches") or []),
            "avertissements": avertissements}
