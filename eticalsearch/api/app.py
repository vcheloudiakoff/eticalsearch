"""API en lecture seule et interface statique.

    GET /api/recherche?q=…&genre=…   entités trouvées
    GET /api/entite/{id}             fiche complète
    GET /api/sources                 sources, licences, dates
    GET /api/repli?nom=…             liens de recherche web préparés (repli)
    GET /api/registre/{siren}        état de la consultation du registre (INPI)
    POST /api/registre/{siren}       demande la consultation (fiche ouverte)
    GET /                            interface (web/)

Lancement : uvicorn --factory eticalsearch.api.app:creer_app

Les liens, les noms des entités et les sources sont gardés en mémoire (la
base est petite) et rechargés quand un nouvel import a basculé les alias ou
quand une société vient d'être consultée au registre. Les données du
registre (index `registre`, hors imports) s'ajoutent à celles de l'import
sans les remplacer.
Aucune ressource tierce : la politique de sécurité du contenu l'interdit.
"""

from __future__ import annotations

import os
import threading
import time
from datetime import date
from pathlib import Path

import yaml
from elasticsearch import Elasticsearch, helpers
from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from .. import fiche, index
from ..graphe import Graphe
from ..inpi import registre as inpi_registre
from ..inpi.client import Client as ClientInpi
from ..inpi.service import Registre
from ..modele import GENRES
from ..recherche import REGLES, chercher
from ..repli import modeles as repli_modeles

RACINE = Path(os.environ.get("ETICALSEARCH_RACINE", Path(__file__).resolve().parents[2]))

CSP = ("default-src 'self'; img-src 'self'; style-src 'self'; script-src 'self'; "
       "connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'")


class Donnees:
    """Liens, noms et sources en mémoire ; rechargés si l'import a changé."""

    VERIFIER_TOUTES_LES = 10.0  # secondes

    def __init__(self, es: Elasticsearch, prefixe: str, registre: Registre | None = None,
                 reglages_inpi: dict | None = None):
        self.es, self.prefixe = es, prefixe
        self.registre, self.reglages_inpi = registre, reglages_inpi or {}
        self.faits_registre: dict[str, list[dict]] = {}
        self._verrou = threading.Lock()
        self._version: str | None = None
        self._verifie = 0.0
        self.graphe = Graphe([])
        self.entites: dict[str, dict] = {}
        self.sources: dict[str, dict] = {}

    def _version_courante(self) -> str:
        version = ",".join(sorted(self.es.indices.get_alias(name=f"{self.prefixe}liens").keys()))
        return f"{version}|{self.registre.generation if self.registre else 0}"

    def _tout(self, nom: str) -> list[dict]:
        return [h["_source"] for h in helpers.scan(
            self.es, index=f"{self.prefixe}{nom}", query={"query": {"match_all": {}}})]

    def a_jour(self) -> "Donnees":
        with self._verrou:
            generation = f"|{self.registre.generation if self.registre else 0}"
            # une consultation du registre se voit tout de suite ; un import, en 10 s
            if (time.monotonic() - self._verifie < self.VERIFIER_TOUTES_LES and self._version
                    and self._version.endswith(generation)):
                return self
            version = self._version_courante()
            if version != self._version:
                liens = self._tout("liens")
                self.entites = {e["id"]: e for e in self._tout("entites")}
                self.sources = {s["id"]: s for s in self._tout("sources")}
                liens += self._ajouter_registre()
                self.graphe = Graphe.depuis_dicts(liens)
                self._version = version
            self._verifie = time.monotonic()
        return self

    def _ajouter_registre(self) -> list[dict]:
        """Fusionne les sociétés consultées au registre ; renvoie leurs liens."""
        self.faits_registre = {}
        if not self.registre:
            return []
        resumes = self.registre.tout()
        liens: list[dict] = []
        for resume in resumes:
            m = inpi_registre.vers_modele(resume, self.reglages_inpi)
            for e in m["entites"]:
                e = e.vers_dict()
                base = self.entites.get(e["id"])
                if base is None:
                    self.entites[e["id"]] = e
                    continue
                # l'entité de l'import garde son nom ; le registre s'ajoute
                if inpi_registre.SOURCE_ID not in base["sources"]:
                    base["sources"] = base["sources"] + [inpi_registre.SOURCE_ID]
                base["attributs"] = {**e["attributs"], **base["attributs"]}
                base["identifiants"] = {**e["identifiants"], **base["identifiants"]}
            liens += [l.vers_dict() for l in m["liens"]]
            for f in m["faits"]:
                self.faits_registre.setdefault(f.entite, []).append(f.vers_dict())
        if resumes:
            self.sources[inpi_registre.SOURCE_ID] = inpi_registre.construire_source(
                self.reglages_inpi,
                max(r.get("mis_a_jour") or r["consulte_le"][:10] for r in resumes),
                max(r["consulte_le"] for r in resumes)).vers_dict()
        return liens

    def faits(self, ids: list[str]) -> dict[str, list[dict]]:
        if not ids:
            return {}
        r = self.es.search(index=f"{self.prefixe}faits", size=1000,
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
              aujourdhui=None, web: Path | None = None, client_inpi=None) -> FastAPI:
    """`aujourdhui` : fonction renvoyant la date du jour (remplaçable en test).
    `client_inpi` : client du registre ; par défaut, construit d'après
    l'environnement (absent si INPI_UTILISATEUR n'est pas défini)."""
    es = es or index.client()
    prefixe = index.PREFIXE if prefixe is None else prefixe
    aujourdhui = aujourdhui or date.today
    reglages_inpi = lire_reglages_inpi()
    if client_inpi is None:
        client_inpi = ClientInpi.depuis_environnement(
            reglages_inpi["api"], reglages_inpi.get("requetes_par_minute", 10))
    registre = Registre(es, prefixe, client_inpi, reglages_inpi)
    donnees = Donnees(es, prefixe, registre, reglages_inpi)
    peremption = lire_peremption()
    reglages_repli = repli_modeles.charger(RACINE / "config")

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
                  genre: list[str] = Query(default=[]), taille: int = Query(10, ge=1, le=50)):
        inconnus = set(genre) - set(GENRES)
        if inconnus:
            raise HTTPException(400, f"genre inconnu : {', '.join(sorted(inconnus))}")
        resultats = chercher(es, q, genre or None, taille, prefixe)
        return {
            "q": q,
            "resultats": [{
                "id": r.id, "nom": r.nom, "genre": r.genre, "alias": r.alias,
                "sources": r.sources, "approximatif": r.approximatif,
                "par": [REGLES[p] for p in r.par],
            } for r in resultats],
            "message": None if resultats else (
                "Aucune entité trouvée. Cela ne veut pas dire qu'elle n'a pas de propriétaire, "
                "seulement que nos sources ne la connaissent pas."),
        }

    @app.get("/api/entite/{eid:path}")
    def entite(eid: str):
        d = donnees.a_jour()
        if eid not in d.entites:
            raise HTTPException(404, "entité inconnue")
        ctx = fiche.Contexte(d.graphe, d.entites, d.sources, aujourdhui(), peremption)
        detention = d.graphe.detention(eid)
        au_dessus = {eid} | {e for t in detention.tetes for c in t.chemins for e in c.entites} \
            | {e for c in detention.boucles for e in c.entites}
        sortie = fiche.construire(eid, ctx, d.faits(sorted(au_dessus)))
        e = d.entites[eid]
        sortie["repli"] = repli_modeles.repli(reglages_repli, e["nom"],
                                              secteurs=repli_modeles.secteurs_de(e))
        siren = (e.get("identifiants") or {}).get("siren")
        sortie["registre"] = registre.etat(siren) if siren else None
        return sortie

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

    @app.get("/api/repli")
    def repli(nom: str = Query(..., min_length=1, max_length=200)):
        return repli_modeles.repli(reglages_repli, nom)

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

