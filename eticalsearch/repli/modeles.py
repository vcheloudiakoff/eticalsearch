"""Modèles de requête du repli web (config/requetes/*.yaml) et liens.

Règles lisibles, sans IA : un modèle par intention, des termes, des sites
exclus (dont celui de l'entité) et des sites à privilégier. Pour chaque
intention on propose deux requêtes :
  - « générale » : termes, moins les sites exclus ;
  - « sources choisies » : termes, limitée aux sites privilégiés.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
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
    sites_par_secteur: dict[str, list[str]] = field(default_factory=dict)


@dataclass
class Reglages:
    modeles: list[Modele]
    moteurs: list[Moteur]
    formes_juridiques: list[str]
    mots_generiques: list[str] = field(default_factory=list)
    annuaires: list[str] = field(default_factory=list)


def charger(config: Path) -> Reglages:
    modeles = []
    for chemin in sorted((config / "requetes").glob("*.yaml")):
        d = yaml.safe_load(chemin.read_text("utf-8"))
        modeles.append(Modele(
            intention=d["intention"], ordre=int(d["ordre"]), titre=d["titre"],
            termes=list(d["termes"]), exclure_sites=list(d.get("exclure_sites") or []),
            privilegier_sites=list(d.get("privilegier_sites") or []),
            sites_par_secteur={str(k): list(v) for k, v in (d.get("sites_par_secteur") or {}).items()},
        ))
    modeles.sort(key=lambda m: m.ordre)
    m = yaml.safe_load((config / "moteurs.yaml").read_text("utf-8"))
    moteurs = [Moteur(i, m["moteurs"][i]["nom"], m["moteurs"][i]["lien"]) for i in m["ordre"]]
    return Reglages(modeles, moteurs, [normaliser(f) for f in m.get("formes_juridiques", [])],
                    [normaliser(f) for f in m.get("mots_generiques", [])],
                    list(m.get("annuaires", [])))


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


def nom_court(nom: str, mots_generiques: list[str]) -> str | None:
    """« GROUPE EYROLLES » → « EYROLLES » ; None si rien à retirer ou s'il ne resterait rien."""
    n = normaliser(nom)
    for mot in sorted(mots_generiques, key=len, reverse=True):
        if n.startswith(mot + " "):
            # même nombre de mots retirés dans le nom d'origine
            reste = nom.split()[len(mot.split()):]
            # « EDITIONS DE L'OLIVIER » → « L'OLIVIER », « SOCIETE DU FIGARO » déjà traité
            while reste and normaliser(reste[0]) in ("de", "du", "des", "d"):
                reste = reste[1:]
            court = nettoyer(" ".join(reste))
            court = re.sub(r"^[dD]['’]\s*", "", court)  # « EDITIONS D'ART » → « ART »
            return court if len(normaliser(court)) >= 3 else None
    return None


def expression(nom: str, court: str | None) -> str:
    return f'("{nom}" OR "{court}")' if court else f'"{nom}"'


def _site(s: str) -> str:
    return re.sub(r"^https?://(www\.)?", "", s).strip("/")


def sites_du_secteur(modele: Modele, secteurs: list[str]) -> list[str]:
    """Sites des secteurs dont la clé est un préfixe d'un des secteurs de l'entité."""
    sortie = []
    for cle, sites in modele.sites_par_secteur.items():
        if any(s.startswith(cle) for s in secteurs):
            sortie += [x for x in sites if x not in sortie]
    return sortie


def requetes(modele: Modele, nom: str, site_entite: str | None = None, *,
             court: str | None = None, annuaires: list[str] = (),
             secteurs: list[str] = ()) -> dict[str, str]:
    termes = " ".join(t.format(nom=expression(nom, court)) for t in modele.termes)
    exclus = []
    for s in modele.exclure_sites:
        if s == "{annuaires}":
            exclus += list(annuaires)
        else:
            exclus.append(s.format(site_entite=site_entite or ""))
    exclus = [x for x in dict.fromkeys(_site(s) for s in exclus) if x]
    generale = " ".join([termes] + [f"-site:{s}" for s in exclus])
    sortie = {"generale": generale}
    choisis = list(dict.fromkeys(sites_du_secteur(modele, secteurs) + modele.privilegier_sites))
    if choisis:
        sites = " OR ".join(f"site:{_site(s)}" for s in choisis)
        sortie["sources_choisies"] = f"{termes} ({sites})"
    return sortie


def secteurs_de(entite: dict) -> list[str]:
    """Clés de secteur d'une entité : code NAF Sirene, et « media » pour un média."""
    sortie = []
    naf = ((entite.get("attributs") or {}).get("sirene") or {}).get("activite")
    if naf:
        sortie.append(naf)
    if entite.get("genre") == "media":
        sortie.append("media")
    return sortie


def repli(reglages: Reglages, nom: str, site_entite: str | None = None,
          secteurs: list[str] = ()) -> dict:
    """Intentions dans l'ordre, chacune avec ses requêtes et un lien par moteur."""
    nom_r = nom_de_recherche(nom, reglages.formes_juridiques)
    court = nom_court(nom_r, reglages.mots_generiques)
    intentions = []
    for m in reglages.modeles:
        intentions.append({
            "intention": m.intention,
            "titre": m.titre.format(nom=nom_r),
            "requetes": [
                {"type": type_, "texte": texte,
                 "liens": [{"moteur": mo.id, "nom": mo.nom, "url": mo.lien(texte)}
                           for mo in reglages.moteurs]}
                for type_, texte in requetes(m, nom_r, site_entite, court=court,
                                             annuaires=reglages.annuaires,
                                             secteurs=list(secteurs)).items()
            ],
        })
    return {"nom": nom_r, "nom_court": court, "site_entite": site_entite,
            "secteurs": list(secteurs), "intentions": intentions}
