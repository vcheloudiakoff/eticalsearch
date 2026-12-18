"""Modèles de requête du repli web (config/requetes/*.yaml) et liens.

Règles lisibles, sans IA : un modèle par intention, des termes, des sites
exclus (dont celui de l'entité) et des sites à privilégier. Pour chaque
intention on propose deux requêtes :
  - « générale » : termes, moins les sites exclus ;
  - « sources choisies » : termes, limitée aux sites privilégiés.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

import yaml

from ..normalisation import nettoyer, normaliser
from .moteurs.base import Moteur


@dataclass
class Modele:
    intention: str
    ordre: int
    titre: str
    termes: list[str]
    exclure_sites: list[str]
    privilegier_sites: list[str]


@dataclass
class Reglages:
    modeles: list[Modele]
    moteurs: list[Moteur]
    formes_juridiques: list[str]


def charger(config: Path) -> Reglages:
    modeles = []
    for chemin in sorted((config / "requetes").glob("*.yaml")):
        d = yaml.safe_load(chemin.read_text("utf-8"))
        modeles.append(Modele(
            intention=d["intention"], ordre=int(d["ordre"]), titre=d["titre"],
            termes=list(d["termes"]), exclure_sites=list(d.get("exclure_sites") or []),
            privilegier_sites=list(d.get("privilegier_sites") or []),
        ))
    modeles.sort(key=lambda m: m.ordre)
    m = yaml.safe_load((config / "moteurs.yaml").read_text("utf-8"))
    moteurs = [Moteur(i, m["moteurs"][i]["nom"], m["moteurs"][i]["lien"]) for i in m["ordre"]]
    return Reglages(modeles, moteurs, [normaliser(f) for f in m.get("formes_juridiques", [])])


def nom_de_recherche(nom: str, formes_juridiques: list[str]) -> str:
    """Nom sans forme juridique en tête ou en fin : « GROUPE EYROLLES SA » → « GROUPE EYROLLES »."""
    nom = nettoyer(re.sub(r"\(.*?\)", " ", nom))  # « Famille Eyrolles Holding (F.E.H) »
    for _ in range(2):
        for forme in sorted(formes_juridiques, key=len, reverse=True):
            n = normaliser(nom)
            if n.endswith(" " + forme):
                nom = nettoyer(nom[: len(nom) - len(forme)])
            elif n.startswith(forme + " "):
                nom = nettoyer(nom[len(forme):])
    return nom


def _site(s: str) -> str:
    return re.sub(r"^https?://(www\.)?", "", s).strip("/")


def requetes(modele: Modele, nom: str, site_entite: str | None = None) -> dict[str, str]:
    termes = " ".join(t.format(nom=nom) for t in modele.termes)
    exclus = [_site(s.format(site_entite=site_entite or "")) for s in modele.exclure_sites]
    exclus = [s for s in exclus if s]
    generale = " ".join([termes] + [f"-site:{s}" for s in exclus])
    sortie = {"generale": generale}
    if modele.privilegier_sites:
        sites = " OR ".join(f"site:{_site(s)}" for s in modele.privilegier_sites)
        sortie["sources_choisies"] = f"{termes} ({sites})"
    return sortie


def repli(reglages: Reglages, nom: str, site_entite: str | None = None) -> dict:
    """Intentions dans l'ordre, chacune avec ses requêtes et un lien par moteur."""
    nom_r = nom_de_recherche(nom, reglages.formes_juridiques)
    intentions = []
    for m in reglages.modeles:
        intentions.append({
            "intention": m.intention,
            "titre": m.titre.format(nom=nom_r),
            "requetes": [
                {"type": type_, "texte": texte,
                 "liens": [{"moteur": mo.id, "nom": mo.nom, "url": mo.lien(texte)}
                           for mo in reglages.moteurs]}
                for type_, texte in requetes(m, nom_r, site_entite).items()
            ],
        })
    return {"nom": nom_r, "site_entite": site_entite, "intentions": intentions}
