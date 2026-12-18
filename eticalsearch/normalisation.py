"""Normalisation des noms : casse, accents, apostrophes, espaces.

Sert à construire les identifiants et à repérer les noms identiques d'une
source à l'autre. Ne sert jamais à décider seule d'un rapprochement : ceux-ci
sont listés dans config/rapprochements.yaml.
"""

import re
import unicodedata

_APOSTROPHES = re.compile(r"[’‘`´ʼ]")
_ESPACES = re.compile(r"\s+")


def nettoyer(texte: str) -> str:
    """Nom à afficher : espaces superflus retirés, rien d'autre ne change."""
    return _ESPACES.sub(" ", texte).strip()


def normaliser(texte: str) -> str:
    """Forme de comparaison : minuscules, sans accents, apostrophe droite."""
    texte = unicodedata.normalize("NFKD", texte.casefold())
    texte = "".join(c for c in texte if not unicodedata.combining(c))
    texte = _APOSTROPHES.sub("'", texte)
    return nettoyer(texte)


def slug(texte: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", normaliser(texte)).strip("-")
    if not s:
        raise ValueError(f"impossible de faire un identifiant avec {texte!r}")
    return s


def identifiant(genre: str, nom: str) -> str:
    return f"{genre}:{slug(nom)}"


def decouper_hors_parentheses(texte: str, separateur: str = "/") -> list[str]:
    """Découpe sur le séparateur sauf entre parenthèses.

    « A / B (C / D) » → ["A", "B (C / D)"].
    """
    morceaux, courant, profondeur = [], [], 0
    for c in texte:
        if c == "(":
            profondeur += 1
        elif c == ")":
            profondeur = max(0, profondeur - 1)
        if c == separateur and profondeur == 0:
            morceaux.append("".join(courant))
            courant = []
        else:
            courant.append(c)
    morceaux.append("".join(courant))
    return [nettoyer(m) for m in morceaux if nettoyer(m)]
