"""Index maison d'articles : titre, chapô, date et lien, jamais le texte.

    python -m eticalsearch.articles sources             qui est lu, sur quelle autorisation
    python -m eticalsearch.articles verifier [source]   lit un peu, affiche, n'écrit rien
    python -m eticalsearch.articles collecter [source]  lit les nouveautés et les indexe
    python -m eticalsearch.articles oublier <source>    efface tout ce qui vient d'une source

Règles : config/articles.yaml et docs/autorisations.md. Seules les sources
« autorise » sont lues ; robots.txt est relu à chaque passage ; ce qui vient
d'une source qui n'est plus autorisée est effacé au passage suivant.

L'index `articles` est à part : les imports n'y touchent pas et il n'est pas
publié avec les données ODbL (chaque article garde la licence de sa source).
Aucune IA : un article est rattaché à une société si son nom y est écrit.
"""

from __future__ import annotations

import argparse
import hashlib
import html
import re
import sys
import time
import urllib.error
import urllib.request
import urllib.robotparser
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

import yaml
from elasticsearch import Elasticsearch, NotFoundError, helpers

from .index import ANALYSE
from .normalisation import nettoyer, normaliser

STATUTS = ("autorise", "a_demander", "refuse")
TAILLE_MAX = 8_000_000  # octets par réponse
MAPPING = {
    "dynamic": "strict",
    "properties": {
        "source": {"type": "keyword"},
        "etat": {"type": "keyword"},     # article | ignore (page lue qui n'en est pas un)
        "url": {"type": "keyword"},
        "titre": {"type": "text", "analyzer": "pliage"},
        "resume": {"type": "text", "analyzer": "pliage"},
        "date": {"type": "date"},
        "lu_le": {"type": "date"},
    },
}


class Refus(Exception):
    """Le site ne permet pas la lecture, ou la réponse n'est pas acceptable."""


# --- configuration --------------------------------------------------------------

def charger(config: Path) -> dict:
    c = yaml.safe_load((config / "articles.yaml").read_text("utf-8"))
    for i, s in c["sources"].items():
        if s.get("statut") not in STATUTS:
            raise ValueError(f"articles.yaml, {i} : statut inconnu {s.get('statut')!r}")
        if not s.get("preuve"):
            raise ValueError(f"articles.yaml, {i} : preuve exigée")
        if s["statut"] == "autorise":
            for cle in ("autorisation", "mention", "domaines", "type", "adresses"):
                if not s.get(cle):
                    raise ValueError(f"articles.yaml, {i} : {cle} exigé pour une source autorisée")
            if s["type"] not in LECTEURS:
                raise ValueError(f"articles.yaml, {i} : type inconnu {s['type']!r}")
        elif not s.get("raison"):
            raise ValueError(f"articles.yaml, {i} : raison exigée")
    return c


def autorisees(c: dict) -> dict[str, dict]:
    return {i: s for i, s in c["sources"].items() if s["statut"] == "autorise"}


# --- lecture polie du web --------------------------------------------------------

def du_domaine(url: str, domaines: list[str]) -> bool:
    u = urlsplit(url)
    hote = (u.hostname or "").lower()
    return u.scheme == "https" and any(hote == d or hote.endswith("." + d) for d in domaines)


class Web:
    """Une requête à la fois, espacées, sous un nom de robot identifié."""

    def __init__(self, agent: str, delai: float, dormir=time.sleep, ouvrir=urllib.request.urlopen):
        self.agent, self.delai_min, self.dormir, self.ouvrir = agent, delai, dormir, ouvrir
        self._derniere: float | None = None
        self._robots: dict[str, urllib.robotparser.RobotFileParser] = {}

    def _brut(self, url: str, domaines: list[str], delai: float) -> bytes:
        if not du_domaine(url, domaines):
            raise Refus(f"adresse hors du site autorisé : {url}")
        if self._derniere is not None:
            reste = delai - (time.monotonic() - self._derniere)
            if reste > 0:
                self.dormir(reste)
        try:
            with self.ouvrir(urllib.request.Request(url, headers={"User-Agent": self.agent}), timeout=30) as r:
                if not du_domaine(r.geturl(), domaines):
                    raise Refus(f"{url} renvoie hors du site autorisé")
                contenu = r.read(TAILLE_MAX + 1)
        finally:
            self._derniere = time.monotonic()
        if len(contenu) > TAILLE_MAX:
            raise Refus(f"{url} : réponse trop grande")
        return contenu

    def _regles(self, url: str, domaines: list[str]) -> urllib.robotparser.RobotFileParser:
        hote = urlsplit(url).netloc
        if hote not in self._robots:
            rp = urllib.robotparser.RobotFileParser()
            try:
                texte = self._brut(f"https://{hote}/robots.txt", domaines, self.delai_min).decode("utf-8", "replace")
            except urllib.error.HTTPError as e:
                if e.code not in (404, 410):  # absent = rien d'interdit ; sinon, on s'abstient
                    raise Refus(f"robots.txt de {hote} illisible (code {e.code})") from e
                texte = ""
            rp.parse(texte.splitlines())
            self._robots[hote] = rp
        return self._robots[hote]

    def lire(self, url: str, domaines: list[str]) -> bytes:
        if not du_domaine(url, domaines):
            raise Refus(f"adresse hors du site autorisé : {url}")
        rp = self._regles(url, domaines)
        if not rp.can_fetch(self.agent, url):
            raise Refus(f"robots.txt interdit {url}")
        return self._brut(url, domaines, max(self.delai_min, float(rp.crawl_delay(self.agent) or 0)))


# --- lecture des formats -----------------------------------------------------------

def texte_simple(s: str | None) -> str:
    """Texte sans balises ni entités."""
    s = html.unescape(re.sub(r"<[^>]*>", " ", html.unescape(s or "")))
    return nettoyer(s)


def _date(s: str | None) -> str | None:
    s = (s or "").strip()
    if not s:
        return None
    for lire in (parsedate_to_datetime, lambda x: datetime.fromisoformat(x.replace("Z", "+00:00"))):
        try:
            return lire(s).date().isoformat()
        except (ValueError, TypeError):
            continue
    return None


def sans_suivi(url: str) -> str:
    """Adresse sans marqueurs de mesure d'audience (xtor, utm_…), en paramètre
    ou après le # : ils ne servent qu'aux statistiques du site."""
    u = urlsplit(url.strip())
    suivi = lambda cle: cle.lower() == "xtor" or cle.lower().startswith("utm_")
    requete = urlencode([(k, v) for k, v in parse_qsl(u.query, keep_blank_values=True) if not suivi(k)])
    fragment = "" if suivi(u.fragment.split("=", 1)[0]) else u.fragment
    return urlunsplit((u.scheme, u.netloc, u.path, requete, fragment))


def _xml(contenu: bytes) -> ET.Element:
    if b"<!ENTITY" in contenu.upper():
        raise Refus("XML avec entités déclarées : refusé")
    try:
        return ET.fromstring(contenu)
    except ET.ParseError as e:
        raise Refus(f"XML illisible : {e}") from e


def _nom(e: ET.Element) -> str:
    return e.tag.rsplit("}", 1)[-1]


def lire_rss(contenu: bytes) -> list[dict]:
    sortie = []
    for item in _xml(contenu).iter():
        if _nom(item) != "item":
            continue
        c: dict[str, str] = {}
        for x in item:
            c.setdefault(_nom(x), x.text or "")
        if c.get("title") and c.get("link"):
            sortie.append({"url": sans_suivi(c["link"]), "titre": texte_simple(c["title"]),
                           "resume": texte_simple(c.get("description")),
                           "date": _date(c.get("pubDate") or c.get("date"))})
    return sortie


def lire_plan(contenu: bytes) -> list[tuple[str, str]]:
    """(adresse, date de modification ou "") dans l'ordre du plan."""
    sortie = []
    for u in _xml(contenu).iter():
        if _nom(u) == "url":
            c = {_nom(x): (x.text or "").strip() for x in u}
            if c.get("loc"):
                sortie.append((sans_suivi(c["loc"]), c.get("lastmod", "")))
    return sortie


class _Metas(HTMLParser):
    def __init__(self):
        super().__init__()
        self.metas: dict[str, str] = {}
        self.publie_le: str | None = None  # <time> marqué comme date de publication

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        cle = a.get("property") or a.get("name") or a.get("itemprop")
        if tag == "meta" and cle and a.get("content"):
            self.metas.setdefault(cle.lower(), a["content"])
        # seulement une balise <time> qui se dit date de publication : la
        # première venue peut dater un commentaire ou un article voisin
        if (tag == "time" and a.get("datetime") and self.publie_le is None
                and ("pubdate" in a or (a.get("itemprop") or "").lower() == "datepublished")):
            self.publie_le = a["datetime"]


def lire_page(contenu: bytes, url: str) -> dict | None:
    """Titre et chapô déclarés par la page (balises meta) ; None si la page ne
    se déclare pas comme un article."""
    p = _Metas()
    p.feed(contenu.decode("utf-8", "replace"))
    m = p.metas
    publie = m.get("article:published_time")
    if m.get("og:type") != "article" and not publie:
        return None
    titre = texte_simple(m.get("og:title"))
    if not titre:
        return None
    # sans date trouvée, l'article est gardé et affiché « date non indiquée »
    date = _date(publie) or _date(m.get("datepublished")) or _date(p.publie_le)
    return {"url": url, "titre": titre, "date": date,
            "resume": texte_simple(m.get("og:description") or m.get("description"))}


# --- collecte ------------------------------------------------------------------------

def _collecter_rss(web: Web, s: dict, connus, c: dict, limite: int | None):
    for adresse in s["adresses"]:
        for a in lire_rss(web.lire(adresse, s["domaines"])):
            if du_domaine(a["url"], s["domaines"]) and not connus(a["url"]):
                yield {**a, "etat": "article"}


def _collecter_plan(web: Web, s: dict, connus, c: dict, limite: int | None):
    vues = []
    for adresse in s["adresses"]:
        vues += lire_plan(web.lire(adresse, s["domaines"]))
    restantes = [(u, d) for u, d in dict(vues).items()
                 if du_domaine(u, s["domaines"]) and urlsplit(u).path.strip("/") and not connus(u)]
    # d'abord les adresses dont le titre annonce un reproche, puis les plus récentes
    restantes.sort(key=lambda x: x[1], reverse=True)
    restantes.sort(key=lambda x: not mots_trouves(urlsplit(x[0]).path.replace("-", " "), c["mots_reproche"]))
    for u, _ in restantes[:limite or s.get("pages_par_passage", 100)]:
        try:
            a = lire_page(web.lire(u, s["domaines"]), u)
        except urllib.error.HTTPError as e:
            if e.code in (404, 410):
                yield {"url": u, "etat": "ignore"}
                continue
            raise  # 403, 429, 5xx : le site ne veut pas ou ne peut pas, on s'arrête
        except Refus as e:
            print(f"  ignorée : {e}", file=sys.stderr)
            continue
        yield {**a, "etat": "article"} if a else {"url": u, "etat": "ignore"}


LECTEURS = {"rss": _collecter_rss, "plan_du_site": _collecter_plan}


def identifiant(url: str) -> str:
    return hashlib.sha256(url.encode()).hexdigest()


class Index:
    def __init__(self, es: Elasticsearch, prefixe: str = ""):
        self.es, self.nom = es, f"{prefixe}articles"

    def assurer(self) -> None:
        if not self.es.indices.exists(index=self.nom):
            self.es.indices.create(index=self.nom, mappings=MAPPING, settings={
                "number_of_shards": 1, "number_of_replicas": 0, "analysis": ANALYSE})

    def connues(self, source: str) -> set[str]:
        return {h["_source"]["url"] for h in helpers.scan(
            self.es, index=self.nom, _source=["url"], query={"query": {"term": {"source": source}}})}

    def ecrire(self, docs: list[dict]) -> None:
        helpers.bulk(self.es, ({"_index": self.nom, "_id": identifiant(d["url"]), "_source": d} for d in docs),
                     refresh=True)

    def oublier(self, source: str) -> int:
        return self.es.delete_by_query(index=self.nom, refresh=True,
                                       query={"term": {"source": source}})["deleted"]

    def garder(self, sources: list[str]) -> int:
        """Efface ce qui vient d'une source qui n'est plus autorisée."""
        return self.es.delete_by_query(index=self.nom, refresh=True, query={
            "bool": {"must_not": [{"terms": {"source": sources}}]}})["deleted"]


PAQUET = 20


def collecter(c: dict, index: Index, web: Web, seulement: str | None = None) -> dict[str, dict]:
    index.assurer()
    sources = autorisees(c)
    bilan = {"(effacés, source non autorisée)": {"articles": index.garder(sorted(sources))}}
    for i, s in sources.items():
        if seulement and i != seulement:
            continue
        b = bilan[i] = {"articles": 0, "ignorees": 0, "erreur": None}
        connues, paquet = index.connues(i), []
        try:
            for a in LECTEURS[s["type"]](web, s, connues.__contains__, c, None):
                paquet.append({**a, "source": i, "lu_le": datetime.now(timezone.utc).isoformat(timespec="seconds")})
                b["articles" if a["etat"] == "article" else "ignorees"] += 1
                if len(paquet) >= PAQUET:  # un arrêt en cours de route ne perd pas tout
                    index.ecrire(paquet)
                    paquet = []
        except (Refus, OSError) as e:  # une source en panne n'arrête pas les autres
            b["erreur"] = str(e)
        if paquet:
            index.ecrire(paquet)
    return bilan


# --- rattacher un article à une société ------------------------------------------------

_MOT = re.compile(r"[^\W_]+")


def _mots(texte: str) -> list[tuple[str, str]]:
    return [(m, normaliser(m)) for m in _MOT.findall(texte)]


def cite(texte: str, nom: str) -> bool:
    """Vrai si `nom` est écrit dans `texte`, mots entiers et dans l'ordre, avec
    une majuscule à son mot principal (« Carrefour », pas « un carrefour »)."""
    cherche = [n for _, n in _mots(nom)]
    if not cherche:
        return False
    principal = max(range(len(cherche)), key=lambda k: len(cherche[k]))
    mots = _mots(texte)
    for i in range(len(mots) - len(cherche) + 1):
        if [n for _, n in mots[i:i + len(cherche)]] == cherche:
            m = mots[i + principal][0]
            if m[0].isupper() or m[0].isdigit():
                return True
    return False


def mots_trouves(texte: str, lexique: list[str]) -> list[str]:
    """Mots du texte qui commencent par une entrée du lexique, tels qu'écrits."""
    mots = _mots(texte)
    sortie = []
    for entree in lexique:
        e = entree.split()
        for i in range(len(mots) - len(e) + 1):
            tranche = mots[i:i + len(e)]
            if all(n == x for (_, n), x in zip(tranche[:-1], e[:-1])) and tranche[-1][1].startswith(e[-1]):
                trouve = " ".join(m for m, _ in tranche).lower()
                if trouve not in sortie:
                    sortie.append(trouve)
                break
    return sortie


def noms_utiles(noms: list[str], ambigus: list[str]) -> list[str]:
    interdits = {normaliser(a) for a in ambigus}
    return [n for n in dict.fromkeys(noms) if len(normaliser(n)) >= 4 and normaliser(n) not in interdits]


def chercher(es: Elasticsearch, prefixe: str, c: dict, noms: list[str], maximum: int = 8) -> list[dict]:
    """Articles qui citent l'un des noms ; ceux qui parlent d'un reproche d'abord."""
    noms = noms_utiles(noms, c["noms_ambigus"])
    sources = autorisees(c)
    if not noms or not sources:
        return []
    try:
        r = es.search(index=f"{prefixe}articles", size=100, sort=[{"date": {"order": "desc", "missing": "_last"}}],
                      query={"bool": {
                          "filter": [{"term": {"etat": "article"}}, {"terms": {"source": sorted(sources)}}],
                          "should": [{"match_phrase": {ch: n}} for n in noms for ch in ("titre", "resume")],
                          "minimum_should_match": 1}})
    except NotFoundError:  # rien n'a encore été collecté
        return []
    sortie = []
    for h in r["hits"]["hits"]:
        a = h["_source"]
        texte = f"{a['titre']} . {a.get('resume') or ''}"
        if not any(cite(texte, n) for n in noms):
            continue
        s, resume = sources[a["source"]], a.get("resume") or None
        sortie.append({"titre": a["titre"], "url": a["url"], "date": a.get("date"),
                       "resume": resume if resume and len(resume) <= c["resume_max"] else None,
                       "source": s["nom"], "mention": s["mention"],
                       "mots": mots_trouves(texte, c["mots_reproche"])})
    sortie.sort(key=lambda a: not a["mots"])  # tri stable : la date reste le second critère
    return sortie[:maximum]


# --- commandes -------------------------------------------------------------------------

def main(argv: list[str] | None = None) -> int:
    import os

    from .index import PREFIXE, client
    racine = Path(os.environ.get("ETICALSEARCH_RACINE", Path(__file__).resolve().parents[1]))
    p = argparse.ArgumentParser(prog="articles", description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("commande", choices=["sources", "verifier", "collecter", "oublier"])
    p.add_argument("source", nargs="?")
    args = p.parse_args(argv)
    c = charger(racine / "config")
    if args.commande == "sources":
        for i, s in c["sources"].items():
            print(f"{s['statut']:<11} {i:<22} {s.get('autorisation') or s['raison']}")
        return 0
    if args.commande == "oublier":
        if not args.source:
            p.error("oublier : préciser la source")
        print(f"{Index(client(), PREFIXE).oublier(args.source)} documents effacés")
        return 0
    if args.source and args.source not in autorisees(c):
        p.error(f"source non autorisée ou inconnue : {args.source}")
    web = Web(c["agent"], c["delai_s"])
    if args.commande == "verifier":
        for i, s in autorisees(c).items():
            if args.source and i != args.source:
                continue
            print(f"== {s['nom']}")
            try:
                for n, a in enumerate(LECTEURS[s["type"]](web, s, lambda u: False, c, 5)):
                    if n >= 5:
                        break
                    print(f"- [{a['etat']}] {a.get('date')} {a.get('titre')} <{a['url']}>\n    {a.get('resume')}")
            except (Refus, OSError) as e:
                print(f"  erreur : {e}")
        return 0
    bilan = collecter(c, Index(client(), PREFIXE), web, args.source)
    for i, b in bilan.items():
        print(f"{i} : {b}")
    return 1 if any(b.get("erreur") for b in bilan.values()) else 0


if __name__ == "__main__":
    raise SystemExit(main())
