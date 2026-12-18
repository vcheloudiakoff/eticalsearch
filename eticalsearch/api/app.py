"""API en lecture seule et interface statique.

    GET /api/recherche?q=…&genre=…   entités trouvées
    GET /api/entite/{id}             fiche complète
    GET /api/sources                 sources, licences, dates
    GET /api/repli?nom=…             liens de recherche web préparés (repli)
    GET /                            interface (web/)

Lancement : uvicorn --factory eticalsearch.api.app:creer_app

Les liens, les noms des entités et les sources sont gardés en mémoire (la
base est petite) et rechargés quand un nouvel import a basculé les alias.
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
from ..modele import GENRES
from ..recherche import REGLES, chercher
from ..repli import modeles as repli_modeles

RACINE = Path(os.environ.get("ETICALSEARCH_RACINE", Path(__file__).resolve().parents[2]))

CSP = ("default-src 'self'; img-src 'self'; style-src 'self'; script-src 'self'; "
       "connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'")


class Donnees:
    """Liens, noms et sources en mémoire ; rechargés si l'import a changé."""

    VERIFIER_TOUTES_LES = 10.0  # secondes

    def __init__(self, es: Elasticsearch, prefixe: str):
        self.es, self.prefixe = es, prefixe
        self._verrou = threading.Lock()
        self._version: str | None = None
        self._verifie = 0.0
        self.graphe = Graphe([])
        self.entites: dict[str, dict] = {}
        self.sources: dict[str, dict] = {}

    def _version_courante(self) -> str:
        return ",".join(sorted(self.es.indices.get_alias(name=f"{self.prefixe}liens").keys()))

    def _tout(self, nom: str) -> list[dict]:
        return [h["_source"] for h in helpers.scan(
            self.es, index=f"{self.prefixe}{nom}", query={"query": {"match_all": {}}})]

    def a_jour(self) -> "Donnees":
        with self._verrou:
            if time.monotonic() - self._verifie < self.VERIFIER_TOUTES_LES and self._version:
                return self
            version = self._version_courante()
            if version != self._version:
                self.graphe = Graphe.depuis_dicts(self._tout("liens"))
                self.entites = {e["id"]: e for e in self._tout("entites")}
                self.sources = {s["id"]: s for s in self._tout("sources")}
                self._version = version
            self._verifie = time.monotonic()
        return self

    def faits(self, ids: list[str]) -> dict[str, list[dict]]:
        if not ids:
            return {}
        r = self.es.search(index=f"{self.prefixe}faits", size=1000,
                           query={"terms": {"entite": ids}}, sort=[{"date": "desc"}, {"id": "asc"}])
        sortie: dict[str, list[dict]] = {}
        for h in r["hits"]["hits"]:
            sortie.setdefault(h["_source"]["entite"], []).append(h["_source"])
        return sortie


def lire_peremption() -> dict:
    chemin = RACINE / "config" / "peremption.yaml"
    return yaml.safe_load(chemin.read_text("utf-8")) or {}


def creer_app(es: Elasticsearch | None = None, prefixe: str | None = None,
              aujourdhui=None, web: Path | None = None) -> FastAPI:
    """`aujourdhui` : fonction renvoyant la date du jour (remplaçable en test)."""
    es = es or index.client()
    prefixe = index.PREFIXE if prefixe is None else prefixe
    aujourdhui = aujourdhui or date.today
    donnees = Donnees(es, prefixe)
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
        return sortie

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

