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


# Formes juridiques retirées en tête ou en fin de nom pour comparer deux noms
# de société (« Laïta SAS », « org-laita-s-a-s » et « LAITA » → « laita »).
# Rien d'autre n'est retiré : pas de mot « groupe », « France »…
_FORMES = r"(s-a-s-u|s-a-s|s-a-r-l|s-n-c|s-a|sasu|sas|sarl|snc|eurl|sca|scs|sa|se|gie|scop)"
_FORME_DEBUT = re.compile(rf"^({_FORMES}-)+")
_FORME_FIN = re.compile(rf"(-{_FORMES})+$")


def cle_societe(nom: str) -> str:
    """Forme de comparaison d'un nom de société : identifiant (slug) sans la
    forme juridique en tête ou en fin (un nom fait d'une seule forme reste tel quel)."""
    try:
        s = slug(nom)
    except ValueError:
        return ""
    return _FORME_FIN.sub("", _FORME_DEBUT.sub("", s))


def cle_enseigne(nom: str) -> str:
    """Forme de comparaison d'une enseigne : sans accents, casse, espaces ni
    ponctuation (« E.Leclerc » = « E LECLERC » = « e-leclerc »). Deux noms ne
    sont rapprochés que si ces formes sont égales : jamais d'approximation."""
    return re.sub(r"\W|_", "", normaliser(nom))
