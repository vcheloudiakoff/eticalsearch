"""Brave Search par son API officielle (clé BRAVE_API_CLE).

Seul moteur de la liste qui offre une API de résultats web ; la recherche
par programme sur les pages des autres moteurs est interdite par leurs
conditions. Offre gratuite : 1 requête par seconde (vérifié le 18/12/2026 :
petit crédit mensuel, carte bancaire demandée à l'inscription).
"""

from __future__ import annotations

import json
import os
import time
import urllib.parse
import urllib.request

from .base import Moteur, NonDisponible, Resultat

API = "https://api.search.brave.com/res/v1/web/search"


class BraveApi(Moteur):
    def __init__(self, cle: str | None = None, intervalle_s: float = 1.1, ouvrir=urllib.request.urlopen):
        super().__init__("brave", "Brave Search", "https://search.brave.com/search?q={requete}&summary=0")
        self.cle = cle if cle is not None else os.environ.get("BRAVE_API_CLE", "")
        self.intervalle_s, self.ouvrir, self._dernier = intervalle_s, ouvrir, 0.0

    @property
    def disponible(self) -> bool:
        return bool(self.cle)

    def chercher(self, requete: str, nombre: int = 5) -> list[Resultat]:
        if not self.cle:
            raise NonDisponible("Brave : aucune clé d'API (BRAVE_API_CLE)")
        attente = self._dernier + self.intervalle_s - time.monotonic()
        if attente > 0:
            time.sleep(attente)
        params = urllib.parse.urlencode({"q": requete, "count": nombre, "country": "fr",
                                         "search_lang": "fr", "ui_lang": "fr-FR", "safesearch": "moderate"})
        r = urllib.request.Request(f"{API}?{params}", headers={
            "Accept": "application/json", "X-Subscription-Token": self.cle})
        try:
            with self.ouvrir(r, timeout=20) as rep:
                d = json.loads(rep.read().decode("utf-8"))
        finally:
            self._dernier = time.monotonic()
        return [Resultat(x.get("title", ""), x.get("url", ""),
                         " ".join([x.get("description", "")] + list(x.get("extra_snippets") or [])))
                for x in ((d.get("web") or {}).get("results") or [])][:nombre]
