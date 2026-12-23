"""Rattacher un fait d'une institution publique à une société de la base.

Deux règles, sans rien deviner :
- par SIREN, quand la source le donne : l'entité `organisation:siren-<SIREN>` ;
- par nom exact : la forme de comparaison du nom (`cle_societe` : casse,
  accents, ponctuation et forme juridique retirés) doit être celle d'une
  seule société de la base (sociétés identifiées par un SIREN). Plusieurs
  sociétés du même nom : aucun rattachement. Pour un fait daté, les sociétés
  créées après cette date (date de création Sirene) ne comptent pas : une
  décision de 2013 ne vise pas une société homonyme créée en 2019.

Les personnes physiques ne sont jamais rattachées : la base ne retient de
Sirene que des personnes morales (entrepreneurs individuels exclus), et
seules les entités `organisation:siren-…` sont candidates.
"""

from __future__ import annotations

import re

from ..normalisation import cle_societe

PREFIXE = "organisation:siren-"


class Societes:
    """Index des sociétés de la base par SIREN et par nom exact normalisé."""

    def __init__(self, entites):
        self.par_siren: dict[str, str] = {}
        self.par_nom: dict[str, set[str]] = {}
        self.creation: dict[str, str] = {}
        for e in entites:
            if e.genre != "organisation" or not e.id.startswith(PREFIXE):
                continue
            self.par_siren[e.id.removeprefix(PREFIXE)] = e.id
            creation = (e.attributs.get("sirene") or {}).get("date_creation")
            if creation:
                self.creation[e.id] = str(creation)[:10]
            cle = cle_societe(e.nom)
            if cle:
                self.par_nom.setdefault(cle, set()).add(e.id)

    def siren(self, siren: str) -> str | None:
        return self.par_siren.get(re.sub(r"\D", "", siren or ""))

    def homonymes(self, nom: str, le: str | None = None) -> set[str]:
        """Sociétés de ce nom ; si `le` (date ISO) est donné, sauf celles créées après."""
        ids = self.par_nom.get(cle_societe(nom or "")) or set()
        if le:
            ids = {i for i in ids if self.creation.get(i, "") <= le[:10]}
        return ids

    def nom(self, nom: str, le: str | None = None) -> tuple[str | None, int]:
        """(entité, nombre de sociétés de ce nom) ; entité None si 0 ou plusieurs."""
        ids = self.homonymes(nom, le)
        return (next(iter(ids)) if len(ids) == 1 else None), len(ids)
