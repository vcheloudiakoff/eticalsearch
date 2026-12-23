"""API et interface statique. Les visiteurs ne font que lire, et demander
une consultation du registre ; le reste est réservé à l'administrateur.

    GET /api/recherche?q=…&genre=…   entités trouvées
    GET /api/entite/{id}             fiche complète
    GET /api/sources                 sources, licences, dates
    GET /api/dossiers                dossiers en bref (accueil)
    GET /api/repli?nom=…             liens de recherche web préparés (repli)
    GET /api/isbn/{isbn}             livre → éditeur (préfixe ISBN, notice BnF)
    GET /api/registre/{siren}        état de la consultation du registre (INPI)
    POST /api/registre/{siren}       demande d'un visiteur : liste d'attente plafonnée
    GET /                            interface (web/)

Administration (session ouverte par mot de passe, voir eticalsearch/admin.py) :

    GET  /api/admin/session            administration ouverte ? session valide ?
    POST /api/admin/connexion          {"mot_de_passe": …} → cookie de session
    POST /api/admin/deconnexion
    GET  /api/admin/registre           en cours, liste d'attente et prévision, historique,
                                       sociétés à reconsulter, compteur, blocage
    POST /api/admin/registre/{siren}   consultation immédiate
    DELETE /api/admin/registre/{siren} retirer de la liste
    POST /api/admin/pause              {"suspendu": true|false}
    POST /api/admin/nuit               {"suspendue": true|false} : file de nuit seule
    POST /api/admin/nuit/remplir       remplit la file de nuit (aucune requête au registre)
    DELETE /api/admin/nuit             vide la file de nuit
    GET  /api/admin/mesure             échantillon, avancement, synthèse
    POST /api/admin/mesure             lance la mesure (config/mesure.yaml)
    GET  /api/admin/mesure/rapport.md  rapport en Markdown

Ouvrir une fiche n'appelle jamais le registre.

Lancement : uvicorn --factory eticalsearch.api.app:creer_app

Les liens et les sources sont gardés en mémoire, les entités lues à la
demande (la base compte des centaines de milliers de sociétés). Tout est
rechargé quand un nouvel import a basculé les alias ou quand une société
vient d'être consultée au registre. Les données du
registre (index `registre`, hors imports) s'ajoutent à celles de l'import
sans les remplacer.
Aucune ressource tierce : la politique de sécurité du contenu l'interdit.
"""

from __future__ import annotations

import os
import threading
import time
from collections import OrderedDict
from datetime import date
from pathlib import Path

import yaml
from elasticsearch import Elasticsearch, NotFoundError, helpers
from urllib.parse import urlsplit

from fastapi import FastAPI, HTTPException, Query, Request, Response
from fastapi.responses import JSONResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from .. import articles, banc as banc_mod, fiche, index, isbn as isbn_mod
from ..admin import Acces, TropDEssais
from ..dossiers import Dossiers
from ..graphe import Graphe
from ..inpi import comptes as inpi_comptes, mesure as inpi_mesure, registre as inpi_registre
from ..inpi.client import Client as ClientInpi
from ..inpi.service import MemoireCompteur, Registre, journal as journal_inpi
from ..modele import GENRES
from ..recherche import REGLES, chercher, enseigne as enseigne_de
from ..reseau import charger_reseaux, reseau as reseau_de
from ..repli import modeles as repli_modeles

RACINE = Path(os.environ.get("ETICALSEARCH_RACINE", Path(__file__).resolve().parents[2]))

COOKIE_ADMIN = "eticalsearch_admin"


class Connexion(BaseModel):
    mot_de_passe: str


class Pause(BaseModel):
    suspendu: bool


class PauseNuit(BaseModel):
    suspendue: bool


class NoteBanc(BaseModel):
    entite: str
    cellule: str
    reponse: str | None = None   # « oui », « non », ou rien pour effacer
    site: str = ""


CSP = ("default-src 'self'; img-src 'self'; style-src 'self'; script-src 'self'; "
       "connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'")


class Entites:
    """Entités lues à la demande dans l'index, avec un cache.

    La base compte des centaines de milliers de sociétés : seules celles
    qui figurent dans des liens sont chargées d'avance (`precharger`). Les
    entités issues du registre (`registre`) se superposent à celles de
    l'import sans les remplacer : l'entité de l'import garde son nom.
    """

    CACHE = 20000

    def __init__(self, es: Elasticsearch, index_entites: str, sujets: dict[str, dict] | None = None):
        self.es, self.index = es, index_entites
        self.sujets = sujets or {}  # sujets de dossiers, si l'index ne les connaît pas
        self.memoire: dict[str, dict] = {}
        self.registre: dict[str, dict] = {}
        self._cache: OrderedDict[str, dict | None] = OrderedDict()
        self._verrou = threading.Lock()

    def precharger(self, ids) -> None:
        manquants = sorted(set(ids) - self.memoire.keys())
        for i in range(0, len(manquants), 1000):
            r = self.es.mget(index=self.index, ids=manquants[i:i + 1000])
            for d in r["docs"]:
                if d.get("found"):
                    self.memoire[d["_id"]] = d["_source"]

    def _base(self, eid: str) -> dict | None:
        if eid in self.memoire:
            return self.memoire[eid]
        with self._verrou:
            if eid in self._cache:
                self._cache.move_to_end(eid)
                return self._cache[eid]
        try:
            e = self.es.get(index=self.index, id=eid)["_source"]
        except NotFoundError:
            e = None
        with self._verrou:
            self._cache[eid] = e
            if len(self._cache) > self.CACHE:
                self._cache.popitem(last=False)
        return e

    def get(self, eid: str, defaut=None):
        base, reg = self._base(eid), self.registre.get(eid)
        if base is None:
            return reg if reg is not None else self.sujets.get(eid, defaut)
        if reg is None:
            return base
        return {**base,
                "sources": base["sources"] + [s for s in reg["sources"] if s not in base["sources"]],
                "attributs": {**reg["attributs"], **base["attributs"]},
                "identifiants": {**reg["identifiants"], **base["identifiants"]}}

    def __getitem__(self, eid: str) -> dict:
        e = self.get(eid)
        if e is None:
            raise KeyError(eid)
        return e

    def __contains__(self, eid) -> bool:
        return self.get(eid) is not None


class Donnees:
    """Liens et sources en mémoire, entités à la demande ; rechargés si un
    import a basculé les alias (vérifié toutes les 10 s) ou dès qu'une
    société a été consultée au registre."""

    VERIFIER_TOUTES_LES = 10.0  # secondes

    def __init__(self, es: Elasticsearch, prefixe: str, registre: Registre | None = None,
                 reglages_inpi: dict | None = None, sujets: dict[str, dict] | None = None):
        self.es, self.prefixe = es, prefixe
        self.sujets = sujets or {}
        self.registre, self.reglages_inpi = registre, reglages_inpi or {}
        self.faits_registre: dict[str, list[dict]] = {}
        self._verrou = threading.Lock()
        self._import: str | None = None
        self._generation: int | None = None
        self._verifie = 0.0
        self._liens_import: list[dict] = []
        self._sources_import: dict[str, dict] = {}
        self.graphe = Graphe([])
        self.entites = Entites(es, f"{prefixe}entites", self.sujets)
        self.sources: dict[str, dict] = {}
        self.etrangeres: dict[str, str] = {}  # nom de société étrangère → élément Wikidata importé

    def _version_import(self) -> str:
        return ",".join(sorted(self.es.indices.get_alias(name=f"{self.prefixe}liens").keys()))

    def _tout(self, nom: str) -> list[dict]:
        return [h["_source"] for h in helpers.scan(
            self.es, index=f"{self.prefixe}{nom}", query={"query": {"match_all": {}}})]

    def a_jour(self) -> "Donnees":
        with self._verrou:
            generation = self.registre.generation if self.registre else 0
            change = False
            if time.monotonic() - self._verifie >= self.VERIFIER_TOUTES_LES or not self._import:
                version = self._version_import()
                self._verifie = time.monotonic()
                if version != self._import:
                    self._liens_import = self._tout("liens")
                    self._sources_import = {s["id"]: s for s in self._tout("sources")}
                    self.entites = Entites(self.es, f"{self.prefixe}entites", self.sujets)
                    self.etrangeres = self._lire_etrangeres()
                    self._import, change = version, True
            # une consultation du registre se voit tout de suite
            if change or generation != self._generation:
                liens = self._liens_import + self._ajouter_registre()
                self.graphe = Graphe.depuis_dicts(liens)
                self.entites.precharger({l["de"] for l in liens} | {l["vers"] for l in liens})
                self._generation = generation
        return self

    def _lire_etrangeres(self) -> dict[str, str]:
        """Éléments Wikidata importés pour des sociétés sans SIREN nommées au
        registre (mères de droit étranger, dirigeantes) : forme du nom →
        identifiant. Un nom porté par deux éléments n'est pas gardé (doute)."""
        vus: dict[str, set[str]] = {}
        try:
            for h in helpers.scan(self.es, index=f"{self.prefixe}entites",
                                  _source=["id", "attributs.wikidata.mere_etrangere_de"],
                                  query={"query": {"exists": {"field": "attributs.wikidata.mere_etrangere_de"}}}):
                cles = (((h["_source"].get("attributs") or {}).get("wikidata") or {})
                        .get("mere_etrangere_de") or [])
                for cle in [cles] if isinstance(cles, str) else cles:
                    vus.setdefault(cle, set()).add(h["_source"]["id"])
        except Exception as e:  # sans index : la chaîne s'arrête au registre, comme avant
            journal_inpi.warning("éléments Wikidata des sociétés étrangères non lus : %s", type(e).__name__)
            return {}
        return {cle: ids.pop() for cle, ids in vus.items() if len(ids) == 1}

    def _ajouter_registre(self) -> list[dict]:
        """Sociétés consultées au registre : entités en superposition, faits,
        source ; renvoie leurs liens."""
        self.faits_registre = {}
        self.sources = dict(self._sources_import)
        superposition: dict[str, dict] = {}
        if not self.registre:
            self.entites.registre = superposition
            return []
        resumes = self.registre.tout()
        liens: list[dict] = []
        for resume in resumes:
            m = inpi_registre.vers_modele(resume, self.reglages_inpi, self.etrangeres)
            for e in m["entites"]:
                e = e.vers_dict()
                deja = superposition.get(e["id"])
                if deja is None:
                    superposition[e["id"]] = e
                else:  # même entité vue depuis deux sociétés : on complète
                    deja["attributs"] = {**e["attributs"], **deja["attributs"]}
                    deja["identifiants"] = {**e["identifiants"], **deja["identifiants"]}
            liens += [l.vers_dict() for l in m["liens"]]
            for f in m["faits"]:
                self.faits_registre.setdefault(f.entite, []).append(f.vers_dict())
        self.entites.registre = superposition
        if resumes:
            self.sources[inpi_registre.SOURCE_ID] = inpi_registre.construire_source(
                self.reglages_inpi,
                max(r.get("mis_a_jour") or r["consulte_le"][:10] for r in resumes),
                max(r["consulte_le"] for r in resumes)).vers_dict()
        return liens

    def faits(self, ids: list[str]) -> dict[str, list[dict]]:
        if not ids:
            return {}
        r = self.es.search(index=f"{self.prefixe}faits", size=5000,
                           query={"terms": {"entite": ids}}, sort=[{"date": "desc"}, {"id": "asc"}])
        sortie: dict[str, list[dict]] = {}
        for h in r["hits"]["hits"]:
            sortie.setdefault(h["_source"]["entite"], []).append(h["_source"])
        for eid in ids:
            if eid in self.faits_registre:
                tous = sortie.get(eid, []) + self.faits_registre[eid]
                tous.sort(key=lambda f: f["id"])
                tous.sort(key=lambda f: f["date"], reverse=True)
                sortie[eid] = tous
        return sortie


def lire_peremption() -> dict:
    chemin = RACINE / "config" / "peremption.yaml"
    return yaml.safe_load(chemin.read_text("utf-8")) or {}


def lire_reglages_inpi() -> dict:
    return yaml.safe_load((RACINE / "config" / "inpi.yaml").read_text("utf-8")) or {}


def creer_app(es: Elasticsearch | None = None, prefixe: str | None = None,
              aujourdhui=None, web: Path | None = None, client_inpi=None,
              dossiers: Dossiers | None = None, admin_empreinte: str | None = None) -> FastAPI:
    """`aujourdhui` : fonction renvoyant la date du jour (remplaçable en test).
    `client_inpi` : client du registre ; par défaut, construit d'après
    l'environnement (absent si INPI_UTILISATEUR n'est pas défini).
    `admin_empreinte` : empreinte du mot de passe administrateur ; par défaut
    ADMIN_EMPREINTE (absente : administration fermée)."""
    es = es or index.client()
    prefixe = index.PREFIXE if prefixe is None else prefixe
    aujourdhui = aujourdhui or date.today
    reglages_inpi = lire_reglages_inpi()
    if client_inpi is None:
        client_inpi = ClientInpi.depuis_environnement(
            reglages_inpi["api"], reglages_inpi.get("requetes_par_minute", 10))
    registre = Registre(es, prefixe, client_inpi, reglages_inpi)
    if client_inpi and hasattr(client_inpi, "limiteur"):  # le compteur survit aux redémarrages
        client_inpi.limiteur.brancher(MemoireCompteur(es, prefixe))
    try:  # comptes lus par société mesurée, même après un redémarrage
        c_mesure = inpi_mesure.charger(RACINE / "config")
        registre.comptes_mesure = int(c_mesure.get("comptes_lus_max", 2))
        registre.actes_mesure = bool(c_mesure.get("actes", True))
    except (OSError, ValueError):
        pass
    try:  # la liste d'attente gardée reprend où elle en était
        registre.reprendre()
    except Exception as e:  # Elasticsearch indisponible : reprise à la première demande
        journal_inpi.warning("liste d'attente non reprise : %s", type(e).__name__)
    acces = Acces(admin_empreinte if admin_empreinte is not None else os.environ.get("ADMIN_EMPREINTE"))
    if dossiers is None:
        dossiers = Dossiers.charger(RACINE / "config")
    donnees = Donnees(es, prefixe, registre, reglages_inpi, dossiers.sujets)
    peremption = lire_peremption()
    natures = fiche.charger_natures(RACINE / "config")
    reseaux = charger_reseaux(RACINE / "config")
    reglages_repli = repli_modeles.charger(RACINE / "config")
    reglages_articles = articles.charger(RACINE / "config")

    app = FastAPI(title="Eticalsearch", docs_url="/api/docs", redoc_url=None,
                  openapi_url="/api/openapi.json")

    @app.middleware("http")
    async def entetes(request, call_next):
        reponse = await call_next(request)
        reponse.headers["Content-Security-Policy"] = CSP
        reponse.headers["Referrer-Policy"] = "no-referrer"
        reponse.headers["X-Content-Type-Options"] = "nosniff"
        return reponse

    @app.get("/api/recherche")
    def recherche(q: str = Query("", max_length=200),
                  genre: list[str] = Query(default=[]), taille: int = Query(10, ge=1, le=50),
                  enseigne: bool = False):
        """`enseigne` : seulement les sociétés trouvées par leur enseigne
        (nom d'usage), qui sont sinon regroupées en une ligne."""
        inconnus = set(genre) - set(GENRES)
        if inconnus:
            raise HTTPException(400, f"genre inconnu : {', '.join(sorted(inconnus))}")
        groupe = enseigne_de(es, q, prefixe)
        if enseigne:
            filtre = groupe["filtre"] if groupe else None
            resultats = chercher(es, q, genre or None, taille, prefixe, seulement=filtre) if filtre else []
            return {"q": q, "enseigne": None, "resultats": [{
                "id": r.id, "nom": r.nom, "genre": r.genre, "detail": r.detail} for r in resultats]}
        resultats = chercher(es, q, genre or None, taille, prefixe, secondaires=20,
                             exclure=groupe["filtre"] if groupe else None)
        lignes = [{
            "id": r.id, "nom": r.nom, "genre": r.genre, "alias": r.alias,
            "sources": r.sources, "approximatif": r.approximatif,
            "par": [REGLES[p] for p in r.par],
            "detail": r.detail,
            "secondaire": r.secondaire,
            "dossier": r.id in dossiers.par_sujet,
        } for r in resultats]
        # une entité qui a un dossier passe devant, même si la base ne la
        # connaît pas ou la range parmi les holdings (cas de Carrefour)
        sujets = [e for e in dossiers.trouver(q) if not genre or e["genre"] in genre]
        connus = {l["id"]: l for l in lignes}
        devant = [{**connus.get(e["id"], {
            "id": e["id"], "nom": e["nom"], "genre": e["genre"], "alias": e["alias"], "sources": [],
            "approximatif": False, "par": ["nom d'un dossier"], "detail": None,
            "dossier": True,
        }), "secondaire": False} for e in sujets]
        ids = {l["id"] for l in devant}
        lignes = devant + [l for l in lignes if l["id"] not in ids]
        return {
            "q": q,
            "resultats": lignes,
            # tête du réseau selon Wikidata : éléments de même nom exactement, sinon rien
            "enseigne": {"nom": groupe["nom"], "formes": groupe["formes"], "societes": groupe["societes"],
                         "reseau": reseau_de(es, groupe["formes"], prefixe, reseaux)}
                        if groupe else None,
            "message": None if lignes or groupe else (
                "Aucune entité trouvée. Cela ne veut pas dire qu'elle n'a pas de propriétaire, "
                "seulement que nos sources ne la connaissent pas."),
        }

    bnf = isbn_mod.Bnf()
    prefixes = {"quand": 0.0, "table": {}}

    def table_prefixes() -> dict[str, list[str]]:
        """Préfixe ISBN d'éditeur → entités (plusieurs quand des éditeurs d'un
        même groupe le partagent) ; relu toutes les 10 minutes."""
        if time.monotonic() - prefixes["quand"] > 600:
            table = {}
            for h in helpers.scan(es, index=f"{prefixe}entites", _source=["attributs.wikidata.prefixes_isbn"],
                                  query={"query": {"exists": {"field": "attributs.wikidata.prefixes_isbn"}}}):
                p = (h["_source"].get("attributs") or {}).get("wikidata", {}).get("prefixes_isbn") or []
                for x in [p] if isinstance(p, str) else p:
                    table.setdefault(x, []).append(h["_id"])
            prefixes.update(quand=time.monotonic(), table=table)
        return prefixes["table"]

    @app.get("/api/isbn/{texte}")
    def livre(texte: str):
        """Aucun ISBN n'est gardé ni journalisé ; la BnF est interrogée par le serveur."""
        numero = isbn_mod.normaliser(texte)
        if not numero:
            raise HTTPException(400, "ISBN invalide : 13 chiffres commençant par 978 ou 979 (ou 10 caractères)")
        table = table_prefixes()
        pref = isbn_mod.plus_long_prefixe(numero, set(table))
        notice = bnf.notice(numero)
        d = donnees.a_jour()
        editeur, candidats = None, []
        def nom_de(eid):
            return d.entites[eid]["nom"] if eid in d.entites else (
                es.get(index=f"{prefixe}entites", id=eid, source_includes=["nom"])["_source"]["nom"])

        if pref:
            ids = table[pref]
            eid, par = isbn_mod.departager(
                ids, nom_de, (notice or {}).get("editeur_nom"),
                lambda e: {x for t in d.graphe.detention(e).tetes for c in t.chemins for x in c.entites})
            if eid:
                editeur = {"id": eid, "nom": nom_de(eid), "prefixe": isbn_mod.avec_tirets(numero, pref).rsplit("-", 2)[0],
                           "par": par}
            else:
                candidats = [{"id": x, "nom": nom_de(x), "detail": "même préfixe ISBN, d'après Wikidata"} for x in ids]
        if not editeur and not candidats and notice and notice.get("editeur_nom"):
            candidats = [{"id": r.id, "nom": r.nom, "detail": r.detail}
                         for r in chercher(es, notice["editeur_nom"], ["organisation"], 3, prefixe)]
        return {"isbn": numero, "isbn_affiche": isbn_mod.avec_tirets(numero, pref),
                "livre": notice, "consulte_le": aujourdhui().isoformat(),
                "editeur": editeur, "candidats": candidats}

    @app.get("/api/entite/{eid:path}")
    def entite(eid: str):
        d = donnees.a_jour()
        if eid not in d.entites:
            raise HTTPException(404, "entité inconnue")
        ctx = fiche.Contexte(d.graphe, d.entites, d.sources, aujourdhui(), peremption, natures)
        detention = d.graphe.detention(eid)
        au_dessus = {eid} | {e for t in detention.tetes for c in t.chemins for e in c.entites} \
            | {e for c in detention.boucles for e in c.entites}
        dessous = fiche.marques_et_produits(d.graphe, eid)
        sortie = fiche.construire(eid, ctx, d.faits(sorted(au_dessus | set(dessous))))
        e = d.entites[eid]
        sortie["dossiers"] = dossiers.pour(eid, sorted(au_dessus))
        sortie["repli"] = repli_modeles.repli(reglages_repli, e["nom"],
                                              secteurs=repli_modeles.secteurs_de(e))
        # une marque peu connue ne donne rien : on cherche aussi chez ses
        # détenteurs, du plus proche au plus lointain (sociétés, jamais personnes)
        proches = dict.fromkeys(x for t in detention.tetes for c in t.chemins for x in c.entites[1:])
        detenteurs = [d.entites[x] for x in proches if x != eid and x in d.entites
                      and d.entites[x]["genre"] in ("organisation", "media")][:3]
        sortie["repli_detenteurs"] = [
            repli_modeles.repli(reglages_repli, n, seulement={"controverses"})
            for n in (x["nom"] for x in detenteurs)]
        sortie["articles"] = [
            {"entite": {k: x[k] for k in ("id", "nom", "genre")}, "articles": trouves}
            for x in ([e] if e["genre"] != "personne" else []) + detenteurs
            if (trouves := articles.chercher(es, prefixe, reglages_articles, noms_a_chercher(x)))]
        siren = (e.get("identifiants") or {}).get("siren")
        sortie["registre"] = registre.etat(siren) if siren else None
        return sortie

    def noms_a_chercher(x: dict) -> list[str]:
        """Nom et alias, sans forme juridique (« GROUPE EYROLLES SA » → « GROUPE EYROLLES »)."""
        noms = [repli_modeles.nom_de_recherche(n, reglages_repli.formes_juridiques)
                for n in [x["nom"], *x.get("alias", [])]]
        courts = [repli_modeles.nom_court(n, reglages_repli.mots_generiques) for n in noms]
        return noms + [n for n in courts if n]

    def siren_connu(siren: str) -> str:
        if not (len(siren) == 9 and siren.isdigit()):
            raise HTTPException(400, "SIREN invalide : 9 chiffres attendus")
        # seulement les sociétés de la base : pas de consultation arbitraire
        if inpi_registre.id_societe(siren) not in donnees.a_jour().entites:
            raise HTTPException(404, "société inconnue de la base")
        return siren

    @app.get("/api/registre/{siren}")
    def registre_etat(siren: str):
        return registre.etat(siren_connu(siren))

    @app.post("/api/registre/{siren}")
    def registre_demander(siren: str):
        return registre.demander(siren_connu(siren))

    # --- administration ---

    def admin_requis(request: Request) -> None:
        if not acces.ouvert:
            raise HTTPException(404, "administration fermée sur ce serveur")
        # le cookie n'est jamais envoyé par un autre site (SameSite=Strict) ;
        # l'origine est vérifiée en plus pour les requêtes qui modifient
        origine = request.headers.get("origin")
        if request.method != "GET" and origine and urlsplit(origine).netloc != request.headers.get("host"):
            raise HTTPException(403, "origine refusée")
        if not acces.valide(request.cookies.get(COOKIE_ADMIN)):
            raise HTTPException(401, "connexion administrateur requise")

    @app.get("/api/admin/session")
    def admin_session(request: Request):
        return {"ouverte": acces.ouvert, "connecte": acces.valide(request.cookies.get(COOKIE_ADMIN))}

    @app.post("/api/admin/connexion")
    def admin_connexion(c: Connexion, request: Request, response: Response):
        if not acces.ouvert:
            raise HTTPException(404, "administration fermée sur ce serveur")
        origine = request.headers.get("origin")
        if origine and urlsplit(origine).netloc != request.headers.get("host"):
            raise HTTPException(403, "origine refusée")
        try:
            jeton = acces.connecter(c.mot_de_passe)
        except TropDEssais as e:
            raise HTTPException(429, f"Trop d'essais. Réessayez dans {e.attendre_s // 60 + 1} min.")
        if not jeton:
            raise HTTPException(401, "mot de passe incorrect")
        # Secure : le navigateur l'accepte aussi sur http://localhost
        response.set_cookie(COOKIE_ADMIN, jeton, max_age=Acces.DUREE_S, path="/api",
                            httponly=True, secure=True, samesite="strict")
        return {"connecte": True}

    @app.post("/api/admin/deconnexion")
    def admin_deconnexion(request: Request, response: Response):
        acces.deconnecter(request.cookies.get(COOKIE_ADMIN))
        response.delete_cookie(COOKIE_ADMIN, path="/api", httponly=True, secure=True, samesite="strict")
        return {"connecte": False}

    @app.get("/api/admin/registre")
    def admin_registre(request: Request):
        admin_requis(request)
        return {"actif": registre.actif, **registre.tableau(), "suspendu": registre.suspendu,
                "compteur": registre._compteur(),
                "historique": registre.historique.dernieres(100),
                "echeances": registre.echeances(),
                "nuit": registre.nuit_etat(),
                "reglages": {k: reglages_inpi.get(k) for k in
                             ("requetes_par_minute", "requetes_par_jour", "liste_max", "actes_lus_max",
                              "redemander_apres_jours", "bientot_jours", "remontee")}}

    @app.post("/api/admin/registre/{siren}")
    def admin_consulter(siren: str, request: Request):
        admin_requis(request)
        # l'administrateur peut consulter une société absente de la base (ex.
        # Hyteck, derrière Aroma-Zone, classée hors des secteurs importés) :
        # elle aura sa fiche, comme les sociétés trouvées par la remontée
        if not inpi_comptes.siren_valide(siren):
            siren = siren_connu(siren)  # clé invalide : seulement une société de la base
        if not registre.actif:
            raise HTTPException(503, "registre non configuré sur ce serveur (identifiants INPI absents)")
        return registre.consulter_maintenant(siren)

    @app.delete("/api/admin/registre/{siren}")
    def admin_retirer(siren: str, request: Request):
        admin_requis(request)
        if not registre.retirer(siren):
            raise HTTPException(404, "société absente de la liste")
        return {"retiree": siren}

    def echantillon_mesure() -> dict:
        try:
            return inpi_mesure.charger(RACINE / "config")
        except (OSError, ValueError) as e:
            raise HTTPException(500, f"config/mesure.yaml illisible : {e}")

    @app.get("/api/admin/mesure")
    def admin_mesure(request: Request):
        admin_requis(request)
        c = echantillon_mesure()
        mesures = registre.mesures.toutes()
        attente = {l["siren"]: l for l in registre.tableau()["liste"]}
        en_cours = registre._en_cours
        lignes = []
        for e in c["echantillon"]:
            m = mesures.get(e["siren"])
            etat = ("en_cours" if e["siren"] == en_cours else "en_attente" if e["siren"] in attente
                    else (m or {}).get("etat") or "a_faire")
            lignes.append({**e, "etat": etat, "mesure": m})
        actes = bool(c.get("actes", True))
        par = 2 + (reglages_inpi.get("actes_lus_max", 0) if actes else 0) + c.get("comptes_lus_max", 2)
        return {"lignes": lignes, "synthese": inpi_mesure.synthese(c["echantillon"], mesures),
                "cout_max": par * len(c["echantillon"]),
                "duree_max_min": round(par * len(c["echantillon"]) / reglages_inpi.get("requetes_par_minute", 10)),
                "remontee": bool(c.get("remontee")), "actes": actes}

    @app.post("/api/admin/mesure")
    def admin_mesure_lancer(request: Request):
        admin_requis(request)
        if not registre.actif:
            raise HTTPException(503, "registre non configuré sur ce serveur (identifiants INPI absents)")
        c = echantillon_mesure()
        registre.comptes_mesure = int(c.get("comptes_lus_max", 2))
        registre.actes_mesure = bool(c.get("actes", True))
        # les sociétés pas encore mesurées, ou en erreur ; toutes si aucune ne reste
        faites = {s for s, m in registre.mesures.toutes().items() if m.get("etat") in ("fait", "inconnu")}
        restantes = [e for e in c["echantillon"] if e["siren"] not in faites]
        return registre.lancer_mesure(restantes or c["echantillon"], remontee=bool(c.get("remontee")))

    @app.get("/api/admin/mesure/rapport.md")
    def admin_mesure_rapport(request: Request):
        admin_requis(request)
        c = echantillon_mesure()
        texte = inpi_mesure.rapport(c["echantillon"], registre.mesures.toutes(), aujourdhui().isoformat())
        return PlainTextResponse(texte, media_type="text/markdown; charset=utf-8", headers={
            "Content-Disposition": f'attachment; filename="mesure-{aujourdhui().isoformat()}.md"'})

    @app.post("/api/admin/pause")
    def admin_pause(p: Pause, request: Request):
        admin_requis(request)
        registre.suspendre(p.suspendu)
        return {"suspendu": registre.suspendu}

    @app.post("/api/admin/nuit")
    def admin_nuit(p: PauseNuit, request: Request):
        admin_requis(request)
        registre.suspendre_nuit(p.suspendue)
        return registre.nuit_etat()

    @app.post("/api/admin/nuit/remplir")
    def admin_nuit_remplir(request: Request):
        admin_requis(request)
        r = registre.remplir_nuit()
        if registre.actif:
            registre._demarrer()
        return r

    @app.delete("/api/admin/nuit")
    def admin_nuit_vider(request: Request):
        admin_requis(request)
        return {"retirees": registre.vider_nuit()}

    # --- banc d'essai du repli web (eticalsearch/banc.py) ---

    memoire_banc = banc_mod.MemoireBanc(es, prefixe)
    mesure_auto: dict = {"actif": False}

    def brave_api():
        from ..repli.moteurs.brave import BraveApi
        return BraveApi()

    def banc_config() -> dict:
        try:
            return banc_mod.charger(RACINE / "config")
        except (OSError, ValueError, KeyError) as e:
            raise HTTPException(500, f"config/banc.yaml illisible : {e}")

    @app.get("/api/admin/banc")
    def admin_banc(request: Request):
        admin_requis(request)
        return {**banc_mod.grille(reglages_repli, banc_config(), memoire_banc.toutes()),
                "auto": {**mesure_auto, "brave_disponible": brave_api().disponible}}

    @app.post("/api/admin/banc/auto")
    def admin_banc_auto(request: Request):
        """Mesure les cases Brave par l'API, en tâche de fond (≈ 1 requête par seconde)."""
        admin_requis(request)
        moteur = brave_api()
        if not moteur.disponible:
            raise HTTPException(503, "aucune clé d'API Brave (BRAVE_API_CLE) sur ce serveur")
        if mesure_auto.get("actif"):
            return mesure_auto
        b = banc_config()
        mesure_auto.clear()
        mesure_auto.update({"actif": True, "faites": 0, "erreurs": 0, "debut": time.time()})

        def tourner():
            try:
                mesure_auto.update(banc_mod.executer(reglages_repli, b, moteur, memoire_banc,
                                                     journal=journal_inpi.warning, etat=mesure_auto))
            except Exception as e:
                mesure_auto["derniere_erreur"] = f"{type(e).__name__} : {e}"
            finally:
                mesure_auto["actif"] = False
        threading.Thread(target=tourner, daemon=True).start()
        return mesure_auto

    @app.post("/api/admin/banc")
    def admin_banc_noter(n: NoteBanc, request: Request):
        admin_requis(request)
        b = banc_config()
        e = next((x for x in b["entites"] if x["id"] == n.entite), None)
        if e is None or n.cellule not in {c["id"] for c in banc_mod.cellules(reglages_repli, b, e)}:
            raise HTTPException(404, "entité ou case inconnue")
        try:
            doc = banc_mod.noter(memoire_banc.toutes(), n.entite, n.cellule, n.reponse, n.site[:200])
        except ValueError as ex:
            raise HTTPException(422, str(ex))
        memoire_banc.ecrire(n.entite, doc)
        return {"cellule": doc["cellules"].get(n.cellule),
                "synthese": banc_mod.synthese(reglages_repli, b, memoire_banc.toutes())}

    @app.get("/api/admin/banc/resultats.md")
    def admin_banc_rapport(request: Request):
        admin_requis(request)
        b = banc_config()
        return PlainTextResponse(banc_mod.rapport(banc_mod.synthese(reglages_repli, b, memoire_banc.toutes()), b),
                                 media_type="text/markdown; charset=utf-8")

    @app.get("/api/repli")
    def repli(nom: str = Query(..., min_length=1, max_length=200)):
        return repli_modeles.repli(reglages_repli, nom)

    @app.get("/api/dossiers")
    def liste_dossiers():
        return dossiers.resumes()

    @app.get("/api/sources")
    def sources():
        return list(donnees.a_jour().sources.values())

    @app.exception_handler(HTTPException)
    async def erreur(request, exc: HTTPException):
        return JSONResponse({"erreur": exc.detail}, status_code=exc.status_code)

    web = web or RACINE / "web"
    if web.is_dir():
        app.mount("/", StaticFiles(directory=web, html=True), name="web")
    return app

