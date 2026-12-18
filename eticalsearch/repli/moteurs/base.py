"""Interface unique des moteurs de recherche web.

Un moteur sait au minimum fabriquer le lien d'une recherche (`lien`). Un
moteur qui dispose d'une API peut aussi renvoyer des résultats (`chercher`).
Un futur moteur maison s'ajoute comme une classe de plus, sans toucher au
reste (docs/BRIEF.md, « Plus tard : un moteur maison »).
"""

from __future__ import annotations

import urllib.parse
from dataclasses import dataclass


@dataclass
class Resultat:
    titre: str
    url: str
    extrait: str


class NonDisponible(Exception):
    """Le moteur ne sait pas renvoyer de résultats (pas d'API, pas de clé)."""


class Moteur:
    def __init__(self, id: str, nom: str, modele_lien: str, operateurs: str = "complets"):
        if operateurs not in ("complets", "simples"):
            raise ValueError(f"{id} : operateurs doit valoir « complets » ou « simples »")
        self.id, self.nom, self.modele_lien = id, nom, modele_lien
        # « simples » : guillemets et -site: seulement, pas de OR ni de parenthèses
        self.operateurs = operateurs

    def lien(self, requete: str) -> str:
        return self.modele_lien.format(requete=urllib.parse.quote_plus(requete))

    def chercher(self, requete: str, nombre: int = 5) -> list[Resultat]:
        raise NonDisponible(f"{self.nom} : mode « lien » seulement, aucune API configurée")
