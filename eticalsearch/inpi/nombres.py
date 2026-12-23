"""Nombres écrits en lettres (« trois mille neuf cent quinze » → 3915).

Sert à vérifier les actes, qui écrivent les nombres en lettres puis en
chiffres : quand les deux ne concordent pas, les deux sont affichés.
"""

from __future__ import annotations

import re

from ..normalisation import normaliser

UNITES = {
    "zero": 0, "un": 1, "une": 1, "deux": 2, "trois": 3, "quatre": 4, "cinq": 5, "six": 6,
    "sept": 7, "huit": 8, "neuf": 9, "dix": 10, "onze": 11, "douze": 12, "treize": 13,
    "quatorze": 14, "quinze": 15, "seize": 16, "vingt": 20, "vingts": 20, "trente": 30,
    "quarante": 40, "cinquante": 50, "soixante": 60,
}
MOTS = set(UNITES) | {"et", "cent", "cents", "mille", "milles", "million", "millions",
                      "milliard", "milliards"}


def mots(texte: str) -> list[str]:
    t = normaliser(texte)
    t = re.sub(r"-\s+", "-", t)  # « soixante- dix » (coupure de ligne)
    return [m for m in re.split(r"[\s\-]+", t) if m]


def en_chiffres(texte: str) -> int | None:
    """Valeur d'un nombre en lettres ; None si un mot n'est pas un nombre."""
    total, courant, precedent = 0, 0, None
    liste = mots(texte)
    if not liste:
        return None
    for m in liste:
        if m not in MOTS:
            return None
        if m == "et":
            pass
        elif m in ("vingt", "vingts") and precedent == "quatre":
            courant = courant - 4 + 80  # quatre-vingt(s)
        elif m in UNITES:
            courant += UNITES[m]
        elif m in ("cent", "cents"):
            courant = (courant or 1) * 100
        elif m in ("mille", "milles"):
            total += (courant or 1) * 1000
            courant = 0
        elif m in ("million", "millions"):
            total += (courant or 1) * 1_000_000
            courant = 0
        elif m in ("milliard", "milliards"):
            total += (courant or 1) * 1_000_000_000
            courant = 0
        precedent = m
    return total + courant


def queue_en_lettres(texte: str) -> str:
    """Les derniers mots de `texte` qui forment un nombre en lettres."""
    liste = re.split(r"(\s+)", re.sub(r"-\s+", "-", texte.strip()))
    garde: list[str] = []
    for morceau in reversed(liste):
        if not morceau.strip():
            garde.append(morceau)
            continue
        if all(m in MOTS for m in mots(morceau)) and mots(morceau):
            garde.append(morceau)
        else:
            break
    resultat = "".join(reversed(garde)).strip()
    # « et » seul en tête n'est pas un nombre
    return re.sub(r"^(et\s+)+", "", resultat, flags=re.I)


def entier(chiffres: str) -> int | None:
    """« 3.915 », « 63 180 », « 4.876.719 » → entier ; None si décimal ambigu."""
    c = re.sub(r"[\s\u00a0\u202f]", "", chiffres)
    if re.fullmatch(r"\d{1,3}([.,]\d{3})+", c):
        c = re.sub(r"[.,]", "", c)
    return int(c) if c.isdigit() else None


def siren_valide(s: str) -> bool:
    """Clé de Luhn du SIREN : écarte la plupart des nombres qui n'en sont pas."""
    if len(s) != 9 or not s.isdigit() or s == "000000000":
        return False
    total = 0
    for i, c in enumerate(reversed(s)):
        d = int(c) * (2 if i % 2 else 1)
        total += d - 9 if d > 9 else d
    return total % 10 == 0
