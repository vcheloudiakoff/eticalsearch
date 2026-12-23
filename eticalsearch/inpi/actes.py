"""Lecture des actes déposés au greffe, par règles fixes (aucune IA).

Le PDF est lu en mémoire, jamais conservé ni recopié (la reconnaissance de
texte le pose un instant dans un dossier temporaire, effacé aussitôt) : seuls les
constats extraits sont gardés, avec le numéro de page. Les actes contiennent
des données personnelles mal masquées (dates de naissance, adresses) : rien
d'autre que les constats ne sort de ce module.

Règle appliquée (une seule pour l'instant) : **apport de titres**. Dans un
acte déposé par la société B, une phrase du type « apport … de trois mille
neuf cent quinze (3.915) actions de la société X (775 662 604 RCS Paris) »
signifie que B a reçu ces titres de X : B détient au moins ce nombre de
titres de X à la date de l'acte. La règle ne s'applique qu'aux actes dont le
type dit qu'il s'agit d'un apport ou d'une augmentation de capital, et
jamais quand X est B elle-même.

Les pages scannées (sans texte) sont lues par reconnaissance de texte
(ocr.py, Tesseract) quand les réglages le permettent ; le résultat porte
alors `ocr` (pages reconnues). Sans Tesseract, le document est signalé
« scanné », pas lu. Les SIREN retenus passent la clé de Luhn : une erreur de
lecture sur un chiffre ne donne pas un faux constat.
"""

from __future__ import annotations

import io
import logging
import re

from ..normalisation import normaliser
from . import ocr as reconnaissance
from .nombres import en_chiffres, entier, queue_en_lettres, siren_valide

journal = logging.getLogger("eticalsearch.inpi")

PAGES_MAX = 80
TAILLE_MAX = 25 * 1024 * 1024

# types d'actes lus, par ordre de priorité (comparaison sans accents)
TYPES_LUS = [
    ("commissaire aux apports", 0),
    ("traite d'apport", 1),
    ("apport", 2),
    ("augmentation du capital", 3),
    ("statuts", 4),
]

SIREN = r"(\d{3}[\s\u00a0.]?\d{3}[\s\u00a0.]?\d{3})"
FORMES = r"\b(sas|sasu|sa|sarl|eurl|sca|snc|se|societe anonyme|societe par actions simplifiee)\b"


def priorite(acte: dict) -> int | None:
    """Rang de lecture d'un acte (plus petit = plus utile) ; None : non lu."""
    textes = [normaliser(f"{t.get('type') or ''} {t.get('decision') or ''}") for t in acte["types"]]
    rangs = [r for motif, r in TYPES_LUS for t in textes if motif in t]
    return min(rangs) if rangs else None


def a_lire(actes: list[dict], nombre: int) -> list[dict]:
    """Les actes à télécharger : les plus utiles, puis les plus récents."""
    candidats = [(priorite(a), a) for a in actes]
    candidats = [(p, a) for p, a in candidats if p is not None]
    candidats.sort(key=lambda x: (x[0], [-int(c) for c in x[1]["date_depot"].replace("-", "")]))
    return [a for _, a in candidats[:nombre]]


def texte_des_pages(pdf: bytes, pages_max: int = PAGES_MAX) -> list[str]:
    from pypdf import PdfReader  # BSD-3-Clause

    if len(pdf) > TAILLE_MAX:
        raise ValueError("PDF trop volumineux")
    lecteur = PdfReader(io.BytesIO(pdf))
    pages = []
    for i, page in enumerate(lecteur.pages):
        if i >= pages_max:
            break
        try:
            pages.append(page.extract_text() or "")
        except Exception:  # page illisible : on continue
            pages.append("")
    return pages


def _plat(texte: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"-\s*\n\s*", "-", texte))


def _siren(s: str) -> str:
    return re.sub(r"\D", "", s)


def _cle_nom(nom: str) -> str:
    n = normaliser(nom)
    n = re.sub(FORMES, " ", n)
    n = re.sub(r"[^a-z0-9]+", " ", n)
    return n.strip()


def societes_nommees(texte: str) -> dict[str, str]:
    """Nom (forme de comparaison) → SIREN, d'après les mentions d'immatriculation."""
    trouve: dict[str, str] = {}
    motifs = [
        # « Groupe Eyrolles SA (775 662 604 RCS Paris) »
        rf"([A-Z][\w'’&.\- ]{{1,80}}?)\s*\(\s*{SIREN}\s*R\.?\s?C\.?\s?S",
        # « Groupe Eyrolles SA, société anonyme … immatriculée … sous le numéro 775 662 604 »
        rf"([A-Z][\w'’&.()\- ]{{1,80}}?),\s*soci[ée]t[ée](?:[^.]|\.(?=\d)){{0,300}}?sous le num[ée]ro\s*{SIREN}",
    ]
    for motif in motifs:
        for m in re.finditer(motif, texte):
            cle = _cle_nom(re.sub(r"\([^)]*\)", " ", m.group(1)))
            cle = re.sub(r"^(la |le |les |de |du |des )+", "", cle)
            if cle:
                trouve.setdefault(cle, _siren(m.group(2)))
    return trouve


TITRES = r"(?P<titres>actions?|parts?\s+sociales?|parts?)"
TITRES_SIMPLE = r"(?:actions?|parts?\s+sociales?|parts?)"
APPORT = re.compile(
    r"apport[^.;]{0,250}?\bde\s+(?P<avant>[^()]{0,160}?)\(\s*(?P<chiffres>\d[\d\s.\u00a0\u202f]*)\s*\)\s*"
    + TITRES + r"\s+(?:ordinaires\s+)?(?:d[ée]tenues[^.;]{0,80}?\s+)?(?:de\s+la\s+soci[ée]t[ée]|de\s+la|de|du|émises\s+par(?:\s+la\s+soci[ée]t[ée])?)\s+"
    r"(?P<nom>[A-Z][\w'’&.\- ]{1,80}?)\s*(?:\(\s*(?P<siren>\d{3}[\s\u00a0.]?\d{3}[\s\u00a0.]?\d{3})[^)]*\)|[,;.]|\s+(?:SA|SAS|SARL)\b)",
    re.IGNORECASE)
TOTAL = re.compile(r"divis[ée]\s+en\s+(?:[a-zé\- ]{0,160}\()?(?P<n>\d[\d\s.\u00a0\u202f]*)\)?\s*" + TITRES_SIMPLE,
                   re.IGNORECASE)
POURCENT = re.compile(r"repr[ée]sente\s+(?P<p>\d{1,3}(?:[.,]\d+)?)\s*%\s+du\s+capital\s+de\s+(?P<nom>[A-Z][\w'’&.\- ]{1,80})",
                      re.IGNORECASE)


def _total_titres(texte: str, siren: str) -> int | None:
    """« divisé en 63.180 actions » juste après le SIREN de la société, sans
    qu'un autre SIREN s'intercale (sinon c'est le capital d'une autre)."""
    motif_siren = re.compile(SIREN)
    for m in TOTAL.finditer(texte):
        avant = texte[max(0, m.start() - 400):m.start()]
        cites = list(motif_siren.finditer(avant))
        # à moins de 150 caractères du SIREN : « 775 662 604 RCS Paris. Son
        # capital s'élève à 1.832.220 euros, divisé en 63.180 actions »
        if cites and _siren(cites[-1].group(1)) == siren and len(avant) - cites[-1].end() <= 150:
            n = entier(m.group("n"))
            if n:
                return n
    return None


DATE_OPERATION = re.compile(r"en date du (\d{1,2}(?:er)? [a-zéû]+ \d{4})", re.IGNORECASE)


def _meme_nom(cle: str, autre: str) -> bool:
    return bool(cle) and f" {cle} " in f" {autre} "


def apports(pages: list[str], siren_deposant: str) -> list[dict]:
    """Constats « la société déposante a reçu N titres de la société X »."""
    plats = [_plat(p) for p in pages]
    tout = " ".join(plats)
    nommees = societes_nommees(tout)
    constats: list[dict] = []
    for numero, texte in enumerate(plats, start=1):
        for m in APPORT.finditer(texte):
            nom = m.group("nom").strip(" .,")
            cle = _cle_nom(nom)
            siren = _siren(m.group("siren")) if m.group("siren") else nommees.get(cle)
            if not siren:  # « Groupe Eyrolles » nommée ailleurs « Paris. Groupe Eyrolles SA »
                siren = next((s for k, s in nommees.items() if _meme_nom(cle, k)), None)
            if not siren or siren == siren_deposant or not siren_valide(siren):
                continue
            chiffres = entier(m.group("chiffres"))
            lettres_txt = queue_en_lettres(m.group("avant"))
            lettres = en_chiffres(lettres_txt) if lettres_txt else None
            if not chiffres:
                continue
            total = _total_titres(tout, siren)
            pourcent = None
            for p in POURCENT.finditer(tout):
                if _meme_nom(cle, _cle_nom(p.group("nom"))):
                    pourcent = float(p.group("p").replace(",", "."))
                    break
            # la date peut être en bas de la page précédente
            precedente = plats[numero - 2][-1200:] if numero > 1 else ""
            fenetre = (precedente + " " + texte[:m.start()])[-1200:]
            dates = DATE_OPERATION.findall(fenetre)
            constats.append({
                "regle": "apport_titres", "page": numero, "siren": siren, "nom": nom,
                "titres": "parts" if m.group("titres").lower().startswith("part") else "actions",
                "date_operation": dates[-1] if dates else None,
                "nombre": chiffres, "nombre_lettres": lettres,
                "lettres": lettres_txt or None, "total": total, "pourcent_ecrit": pourcent,
            })
    # même apport cité plusieurs fois dans l'acte : un seul constat
    uniques: dict[tuple, dict] = {}
    for c in constats:
        uniques.setdefault((c["siren"], c["nombre"], c["nombre_lettres"]), c)
    return list(uniques.values())


def lire(pdf: bytes, siren_deposant: str, ocr: reconnaissance.Reglages | None = None) -> dict:
    """Constats d'un acte ; `scanne` si le PDF n'a pas de texte, `ocr` :
    nombre de pages lues par reconnaissance de texte (avec `ocr` réglé)."""
    pages = texte_des_pages(pdf)
    scanne = sum(len(p.strip()) for p in pages) < 200
    pages, lues_ocr, non_lues = reconnaissance.lire_document(pdf, pages, ocr)
    sortie = {"pages": len(pages), "scanne": scanne}
    if lues_ocr:
        sortie["ocr"] = lues_ocr
    if lues_ocr and non_lues:
        sortie["ocr_non_lues"] = non_lues
    if sum(len(p.strip()) for p in pages) < 200:
        return {**sortie, "constats": []}
    return {**sortie, "constats": apports(pages, siren_deposant)}
