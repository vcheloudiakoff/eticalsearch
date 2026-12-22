"""Index maison d'articles (sans réseau ni Elasticsearch)."""

import io
import urllib.error
from pathlib import Path
from unittest.mock import MagicMock

import pytest

from eticalsearch import articles as A

CONFIG = Path(__file__).resolve().parents[1] / "config"
C = A.charger(CONFIG)

RSS = """<?xml version="1.0" encoding="UTF-8"?><rss version="2.0"><channel><title>x</title>
<item><title>Carrefour &amp; le thon : une plainte</title><link>https://www.actu-environnement.com/a.php4</link>
<pubDate>Mon, 21 Dec 2026 10:00:00 +0100</pubDate><description><![CDATA[<p>Deux ONG <b>dénoncent</b>…</p>]]></description></item>
<item><title>Ailleurs</title><link>https://pirate.example/a</link></item></channel></rss>""".encode()

PLAN = b"""<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
<url><loc>https://basta.media/Democratie</loc></url>
<url><loc>https://basta.media/recent</loc><lastmod>2026-12-21T16:23:49Z</lastmod></url>
<url><loc>https://basta.media/lactalis-condamne-pour-pollution</loc></url></urlset>"""

PAGE = """<html><head><meta property="og:type" content="article"><meta property="og:title" content="L&#8217;ogre">
<meta property="og:description" content="Un chapô."><meta property="article:published_time" content="2026-12-01T08:00:00Z">
</head></html>""".encode()


class FauxWeb:
    """Ouvre des réponses préparées ; note les adresses demandées et les attentes."""

    def __init__(self, pages):
        self.pages, self.vues, self.attentes = pages, [], []

    def ouvrir(self, requete, timeout):
        url = requete.full_url
        self.vues.append(url)
        p = self.pages.get(url)
        if p is None or isinstance(p, int):
            raise urllib.error.HTTPError(url, p or 404, "", {}, None)
        r = io.BytesIO(p[1] if isinstance(p, tuple) else p)
        r.geturl = lambda: p[0] if isinstance(p, tuple) else url
        return r

    def web(self):
        return A.Web("EticalsearchBot/0.1", 5, dormir=self.attentes.append, ouvrir=self.ouvrir)


D = ["basta.media"]


def test_seules_les_sources_permises_sont_lues():
    assert set(A.autorisees(C)) == {"actu-environnement", "basta"}


def test_lire_rss():
    a = A.lire_rss(RSS)[0]
    assert a == {"url": "https://www.actu-environnement.com/a.php4", "titre": "Carrefour & le thon : une plainte",
                 "resume": "Deux ONG dénoncent …", "date": "2026-12-21"}


def test_rss_ignore_les_liens_hors_du_site():
    f = FauxWeb({"https://www.actu-environnement.com/flux/rss/environnement/": RSS})
    s = C["sources"]["actu-environnement"]
    assert len(list(A._collecter_rss(f.web(), s, lambda u: False, C, None))) == 1


def test_xml_avec_entites_refuse():
    with pytest.raises(A.Refus):
        A.lire_rss(b'<!DOCTYPE a [<!ENTITY b "c">]><rss>&b;</rss>')


def test_page():
    assert A.lire_page(PAGE, "u") == {"url": "u", "titre": "L’ogre", "resume": "Un chapô.", "date": "2026-12-01"}
    assert A.lire_page(b"<html><head><meta property='og:title' content='Rubrique'></head></html>", "u") is None


def test_date_de_publication_dans_time():
    page = (b"<html><head><meta property='og:type' content='article'><meta property='og:title' content='T'>"
            b"</head><body><time datetime='2020-01-01'>commentaire</time>"
            b"<time class='date' pubdate='pubdate' datetime='2026-12-11T06:00:00Z'>11 d\xc3\xa9c.</time></body></html>")
    assert A.lire_page(page, "u")["date"] == "2026-12-11"


def test_sans_date_l_article_est_garde():
    page = b"<html><head><meta property='og:type' content='article'><meta property='og:title' content='T'></head></html>"
    a = A.lire_page(page, "u")
    assert a["titre"] == "T" and a["date"] is None


def test_marqueurs_de_suivi_retires():
    assert A.sans_suivi("https://a.fr/x.php4#xtor=RSS-6") == "https://a.fr/x.php4"
    assert A.sans_suivi("https://a.fr/x?id=3&utm_source=rss&xtor=1#haut") == "https://a.fr/x?id=3#haut"
    assert A.sans_suivi(" https://a.fr/x ") == "https://a.fr/x"


def test_robots_interdit():
    f = FauxWeb({"https://basta.media/robots.txt": b"User-agent: *\nDisallow: /ecrire/", "https://basta.media/ecrire/a": b"x"})
    with pytest.raises(A.Refus):
        f.web().lire("https://basta.media/ecrire/a", D)
    assert "https://basta.media/ecrire/a" not in f.vues


def test_robots_illisible_on_s_abstient():
    with pytest.raises(A.Refus):
        FauxWeb({"https://basta.media/robots.txt": 503, "https://basta.media/a": b"x"}).web().lire("https://basta.media/a", D)


def test_delai_du_site_respecte():
    f = FauxWeb({"https://basta.media/robots.txt": b"User-agent: *\nCrawl-delay: 20", "https://basta.media/a": b"x"})
    f.web().lire("https://basta.media/a", D)
    assert f.attentes and f.attentes[-1] > 19


def test_renvoi_hors_du_site_refuse():
    f = FauxWeb({"https://basta.media/a": ("https://pirate.example/", b"x")})
    with pytest.raises(A.Refus):
        f.web().lire("https://basta.media/a", D)


def test_plan_du_site_reproches_d_abord():
    f = FauxWeb({"https://basta.media/sitemap.xml": PLAN, "https://basta.media/recent": PAGE,
                 "https://basta.media/lactalis-condamne-pour-pollution": PAGE,
                 "https://basta.media/Democratie": b"<html></html>"})
    lus = list(A._collecter_plan(f.web(), C["sources"]["basta"], lambda u: False, C, None))
    assert [a["url"].rsplit("/", 1)[1] for a in lus] == ["lactalis-condamne-pour-pollution", "recent", "Democratie"]
    assert lus[-1]["etat"] == "ignore"


def test_site_qui_refuse_arrete_la_source_sans_perdre_le_reste():
    f = FauxWeb({"https://basta.media/sitemap.xml": PLAN, "https://basta.media/lactalis-condamne-pour-pollution": PAGE,
                 "https://basta.media/recent": 429, "https://www.actu-environnement.com/flux/rss/environnement/": RSS})
    index = MagicMock()
    index.connues.return_value = set()
    b = A.collecter(C, index, f.web())
    assert b["basta"]["articles"] == 1 and "429" in b["basta"]["erreur"]
    assert b["actu-environnement"]["articles"] == 1
    assert "https://basta.media/Democratie" not in f.vues


@pytest.mark.parametrize("texte, nom, attendu", [
    ("La justice vise Carrefour.", "CARREFOUR", True),
    ("Au carrefour de deux mondes", "Carrefour", False),
    ("Les Carrefours", "Carrefour", False),
    ("Chez L’Oréal, la colère", "L'Oreal", True),
    ("Le groupe Eyrolles rachète", "GROUPE EYROLLES", True),
    ("Groupe et Eyrolles", "GROUPE EYROLLES", False),
])
def test_cite(texte, nom, attendu):
    assert A.cite(texte, nom) is attendu


def test_mots_trouves():
    assert A.mots_trouves("Une ONG dénonce du travail forcé", C["mots_reproche"]) == ["dénonce", "travail forcé"]


def test_noms_ambigus_jamais_cherches():
    es = MagicMock()
    assert A.chercher(es, "", C, ["Orange", "Le Monde", "EDF"]) == []
    es.search.assert_not_called()


def test_chercher_reproches_d_abord_et_faux_amis_ecartes():
    def h(titre, resume="", source="basta"):
        return {"_source": {"titre": titre, "resume": resume, "url": "https://basta.media/x", "source": source, "date": "2026-01-01"}}
    es = MagicMock()
    es.search.return_value = {"hits": {"hits": [
        h("Carrefour ouvre un magasin", "x" * 900), h("Un carrefour dangereux"), h("Plainte contre Carrefour", "Court.")]}}
    r = A.chercher(es, "", C, ["Carrefour"])
    assert [a["titre"] for a in r] == ["Plainte contre Carrefour", "Carrefour ouvre un magasin"]
    assert r[0]["mots"] == ["plainte"] and r[0]["resume"] == "Court." and r[1]["resume"] is None
