"""Lecture des comptes annuels déposés au greffe, par règles fixes (aucune IA).

Sert d'abord à la mesure (décidée le 22/12/2026, docs/PLAN.md) : savoir ce
que les comptes permettraient d'ajouter à la remontée de la chaîne de
détention, avant d'en faire une règle.

Ce qu'on cherche, par formules fixes, dans le texte du PDF :

- **société consolidante** : l'annexe d'une filiale nomme souvent la société
  qui consolide ses comptes (tête du groupe ou sous-groupe) ;
- **filiales et participations** : le tableau de la société qui détient ;
- **dispense de consolidation** : la société dit ne pas établir de comptes
  consolidés (souvent parce qu'une mère les établit) ;
- **confidentialité** : la société a demandé que tout ou partie des comptes
  ne soit pas rendue publique ;
- **SIREN cités** (clé de contrôle vérifiée), près de ces passages ou
  ailleurs dans le document.

Le PDF est lu en mémoire, jamais écrit sur le disque. Seuls ces constats
sortent du module : ni extrait, ni nom de personne. Un PDF sans texte est
signalé « scanné », pas lu.
"""

from __future__ import annotations

import re

from ..normalisation import normaliser
from .actes import texte_des_pages

PAGES_MAX = 200          # des comptes consolidés dépassent souvent 80 pages
PROCHE = 400             # caractères autour d'un passage pour y chercher des SIREN

TYPES = {"C": "comptes sociaux", "S": "comptes simplifiés", "K": "comptes consolidés"}

# formules cherchées dans le texte sans accents ni majuscules
MOTIFS = {
    "consolidante": [
        r"societe consolidante", r"entreprise consolidante", r"societe mere consolidante",
        r"comptes consolides (?:de|du groupe) ", r"consolidee? (?:selon la methode|par (?:la methode de )?l.integration)",
        r"integree? globalement", r"perimetre de consolidation", r"tete (?:du |de )?groupe",
        r"societe mere",
    ],
    "filiales": [
        r"filiales et participations", r"tableau des filiales", r"liste des filiales",
        r"inventaire des titres de participation",
    ],
    "dispense": [
        r"dispensee? d.etablir des comptes consolides", r"exemptee? de l.obligation d.etablir des comptes consolides",
        r"n.etablit pas de comptes consolides", r"exemption de consolidation",
    ],
    "confidentialite": [
        r"ne (?:soit|sera|seront|soient) pas rendus? publics?", r"declaration de confidentialite",
        r"option (?:pour la|de) confidentialite",
    ],
}
_MOTIFS = {k: re.compile("|".join(v)) for k, v in MOTIFS.items()}
_SIREN = re.compile(r"(?<!\d)(\d{3})[ .\u00a0]?(\d{3})[ .\u00a0]?(\d{3})(?!\d)")


def siren_valide(s: str) -> bool:
    """Clé de Luhn du SIREN : écarte la plupart des nombres qui n'en sont pas."""
    if len(s) != 9 or not s.isdigit() or s == "000000000":
        return False
    total = 0
    for i, c in enumerate(reversed(s)):
        d = int(c) * (2 if i % 2 else 1)
        total += d - 9 if d > 9 else d
    return total % 10 == 0


def a_lire(bilans: list[dict], nombre: int) -> list[dict]:
    """Les comptes à télécharger : les derniers comptes sociaux (ou simplifiés),
    puis les derniers comptes consolidés s'il y en a. `bilans` : publics, du
    plus récent au plus ancien (comme le résumé du registre)."""
    choisis = []
    sociaux = next((b for b in bilans if b.get("type") in ("C", "S", None)), None)
    consolides = next((b for b in bilans if b.get("type") == "K"), None)
    for b in (sociaux, consolides):
        if b and len(choisis) < nombre:
            choisis.append(b)
    return choisis


def lire(pdf: bytes, siren: str) -> dict:
    """Constats d'un PDF de comptes ; `scanne` s'il n'a pas de texte."""
    pages = texte_des_pages(pdf, PAGES_MAX)
    if sum(len(p.strip()) for p in pages) < 200:
        return {"pages": len(pages), "scanne": True}
    texte = normaliser(" ".join(pages))
    trouve, pres = {}, {}
    for cle, motif in _MOTIFS.items():
        positions = [m.start() for m in motif.finditer(texte)]
        trouve[cle] = len(positions)
        voisins = set()
        for p in positions:
            for m in _SIREN.finditer(texte[max(0, p - PROCHE): p + PROCHE]):
                s = "".join(m.groups())
                if s != siren and siren_valide(s):
                    voisins.add(s)
        pres[cle] = sorted(voisins)
    tous = {"".join(m.groups()) for m in _SIREN.finditer(texte)}
    tous = {s for s in tous if s != siren and siren_valide(s)}
    return {"pages": len(pages), "scanne": False, "trouve": trouve,
            "siren_consolidante": pres["consolidante"], "siren_filiales": pres["filiales"],
            "siren_ailleurs": len(tous - set(pres["consolidante"]) - set(pres["filiales"]))}
