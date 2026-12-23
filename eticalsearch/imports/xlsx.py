"""Lecture minimale d'un classeur XLSX, sans dépendance (zipfile + XML).

Seule la première feuille est lue, ligne par ligne (le fichier de l'index
de l'égalité professionnelle fait 190 Mo une fois décompressé). Cellules
reconnues : texte en ligne (inlineStr), texte partagé (s), nombre (n),
booléen (b) et formule texte (str). Une cellule vide vaut "".
"""

from __future__ import annotations

import re
import zipfile
from pathlib import Path
from xml.etree.ElementTree import iterparse

NS = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
_COLONNE = re.compile(r"([A-Z]+)")


def _indice(ref: str) -> int:
    lettres = _COLONNE.match(ref).group(1)
    n = 0
    for c in lettres:
        n = n * 26 + ord(c) - 64
    return n - 1


def _textes_partages(z: zipfile.ZipFile) -> list[str]:
    if "xl/sharedStrings.xml" not in z.namelist():
        return []
    textes = []
    with z.open("xl/sharedStrings.xml") as f:
        for _, el in iterparse(f):
            if el.tag == NS + "si":
                textes.append("".join(t.text or "" for t in el.iter(NS + "t")))
                el.clear()
    return textes


def _valeur(c, partages: list[str]) -> str:
    t = c.get("t")
    if t == "inlineStr":
        return "".join(x.text or "" for x in c.iter(NS + "t"))
    v = c.find(NS + "v")
    if v is None or v.text is None:
        return ""
    if t == "s":
        return partages[int(v.text)]
    if t == "b":
        return "VRAI" if v.text == "1" else "FAUX"
    texte = v.text
    if t in (None, "n") and texte.endswith(".0"):
        texte = texte[:-2]
    return texte


def lignes(chemin: Path, feuille: str = "xl/worksheets/sheet1.xml"):
    """Lignes de la feuille, en listes de textes (la première : l'en-tête)."""
    with zipfile.ZipFile(chemin) as z:
        partages = _textes_partages(z)
        with z.open(feuille) as f:
            for _, el in iterparse(f):
                if el.tag != NS + "row":
                    continue
                valeurs: list[str] = []
                for c in el.iter(NS + "c"):
                    i = _indice(c.get("r")) if c.get("r") else len(valeurs)
                    while len(valeurs) < i:
                        valeurs.append("")
                    valeurs.append(_valeur(c, partages).strip())
                el.clear()
                yield valeurs


def dictionnaires(chemin: Path):
    """Lignes de la feuille en dictionnaires, clés = en-tête."""
    it = lignes(chemin)
    entete = next(it)
    for v in it:
        yield {k: (v[i] if i < len(v) else "") for i, k in enumerate(entete)}
