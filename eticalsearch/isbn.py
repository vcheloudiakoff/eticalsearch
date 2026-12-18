"""ISBN d'un livre → éditeur (préfixe d'éditeur de Wikidata) et notice de la BnF.

Le code-barres d'un livre est son ISBN-13 (EAN commençant par 978 ou 979).
Les premiers chiffres après le préfixe EAN et le groupe de langue désignent
l'éditeur : 978-2-246 pour Grasset. Wikidata donne ce préfixe pour de nombreux
éditeurs (P3035) ; on prend le plus long préfixe connu qui commence l'ISBN.

La notice de la BnF (Licence Ouverte) sert à afficher le titre du livre et,
quand le préfixe est inconnu, le nom de l'éditeur. Le serveur interroge la
BnF au moment de la demande et ne garde rien : ni cache, ni journal des ISBN.
"""

from __future__ import annotations

import html
import re
import threading
import time
import urllib.parse
import urllib.request

from .inpi.pistes import mots_distinctifs

AGENT = "Eticalsearch/0.1 (logiciel libre, AGPL-3.0)"
SRU = "https://catalogue.bnf.fr/api/SRU"


def normaliser(texte: str) -> str | None:
    """ISBN-13 valide (chiffres seuls), ou None. Accepte ISBN-10 et tirets."""
    t = re.sub(r"[\s\-]", "", texte or "").upper()
    if re.fullmatch(r"\d{9}[\dX]", t):
        somme = sum((10 - i) * (10 if c == "X" else int(c)) for i, c in enumerate(t))
        if somme % 11:
            return None
        t = "978" + t[:9]
        return t + str((10 - sum((3 if i % 2 else 1) * int(c) for i, c in enumerate(t)) % 10) % 10)
    if re.fullmatch(r"97[89]\d{10}", t):
        if sum((3 if i % 2 else 1) * int(c) for i, c in enumerate(t)) % 10:
            return None
        return t
    return None


def ressemble(texte: str) -> bool:
    """Ce qu'on a tapé a la forme d'un ISBN (même invalide)."""
    t = re.sub(r"[\s\-]", "", texte or "")
    return bool(re.fullmatch(r"97[89]\d{10}|\d{9}[\dXx]", t))


# groupes de langue francophones (pour l'affichage seulement) : 978-2, 979-10
GROUPES = {"978": ("2",), "979": ("10", "11", "12")}


def avec_tirets(isbn: str, prefixe: str | None) -> str:
    if not (prefixe and isbn.startswith(prefixe)):
        return isbn
    reste = prefixe[3:]
    groupe = next((g for g in GROUPES.get(isbn[:3], ()) if reste.startswith(g) and len(reste) > len(g)), None)
    milieu = f"{groupe}-{reste[len(groupe):]}" if groupe else reste
    return f"{isbn[:3]}-{milieu}-{isbn[len(prefixe):-1]}-{isbn[-1]}"


def candidats(isbn: str) -> list[str]:
    """Préfixes possibles, du plus long au plus court (groupe compris)."""
    return [isbn[:n] for n in range(12, 4, -1)]


def plus_long_prefixe(isbn: str, connus: set[str]) -> str | None:
    return next((p for p in candidats(isbn) if p in connus), None)


class Bnf:
    """Notice d'un ISBN au catalogue général de la BnF (SRU, Dublin Core)."""

    def __init__(self, par_seconde: float = 1.0, delai: float = 8.0, ouvrir=None):
        self.intervalle, self.delai = 1.0 / par_seconde, delai
        self._verrou, self._prochain = threading.Lock(), 0.0
        self._ouvrir = ouvrir or (lambda r, t: urllib.request.urlopen(r, timeout=t).read())

    def notice(self, isbn: str) -> dict | None:
        with self._verrou:
            attente = self._prochain - time.monotonic()
            if attente > 0:
                time.sleep(attente)
            self._prochain = time.monotonic() + self.intervalle
        url = SRU + "?" + urllib.parse.urlencode({
            "version": "1.2", "operation": "searchRetrieve", "query": f'bib.isbn all "{isbn}"',
            "recordSchema": "dublincore", "maximumRecords": 1})
        try:
            xml = self._ouvrir(urllib.request.Request(url, headers={"User-Agent": AGENT}), self.delai).decode()
        except Exception:
            return None
        return lire_notice(xml)


def lire_notice(xml: str) -> dict | None:
    m = re.search(r"<oai_dc:dc.*?</oai_dc:dc>", xml, flags=re.S)
    if not m:
        return None
    champs: dict[str, list[str]] = {}
    for k, v in re.findall(r"<dc:(title|publisher|identifier|date|creator)>(.*?)</dc:\1>", m.group(0), flags=re.S):
        champs.setdefault(k, []).append(html.unescape(v).strip())
    ark = next((i for i in champs.get("identifier", []) if "ark:/" in i), None)
    titre = (champs.get("title") or [None])[0]
    editeurs = champs.get("publisher") or []
    return {
        "titre": titre.split(" / ")[0] if titre else None,
        "auteurs": [c.split(". ")[0] for c in champs.get("creator", [])][:3],
        "editeur": editeurs[0] if editeurs else None,
        # « Bernard Grasset (Paris) » → « Bernard Grasset » pour chercher la fiche
        "editeur_nom": re.sub(r"\s*\([^)]*\)\s*$", "", editeurs[0]) if editeurs else None,
        "date": (champs.get("date") or [None])[0],
        "url": ark.replace("http://", "https://") if ark else None,
        "source": "Bibliothèque nationale de France",
    }


PAR_PREFIXE = "d'après Wikidata"


def departager(ids: list[str], nom_de, nom_bnf: str | None, au_dessus) -> tuple[str | None, str | None]:
    """Un préfixe partagé par plusieurs éditeurs (souvent ceux d'un même groupe).
    1. le nom d'éditeur de la notice BnF désigne un seul d'entre eux ;
    2. sinon, l'un d'eux détient tous les autres (d'après nos liens) ;
    3. sinon, aucun : on montre la liste, sans choisir."""
    if len(ids) == 1:
        return ids[0], PAR_PREFIXE
    if nom_bnf:
        mots = set(mots_distinctifs(nom_bnf))
        # tous les mots distinctifs de l'entité figurent dans le nom de la BnF
        justes = [e for e in ids if (m := set(mots_distinctifs(nom_de(e)))) and m <= mots]
        if len(justes) > 1:  # le plus précis : le plus de mots en commun
            n = max(len(set(mots_distinctifs(nom_de(e)))) for e in justes)
            justes = [e for e in justes if len(set(mots_distinctifs(nom_de(e)))) == n]
        if len(justes) == 1:
            return justes[0], f"partagé par {len(ids)} éditeurs d'après Wikidata ; choisi par le nom d'éditeur de la notice de la BnF"
    tetes = [e for e in ids if all(e == x or e in au_dessus(x) for x in ids)]
    if len(tetes) == 1:
        return tetes[0], f"partagé par {len(ids)} éditeurs d'après Wikidata, tous détenus par celui-ci"
    return None, None
