from eticalsearch import isbn


def test_normaliser():
    assert isbn.normaliser("978-2-246-82768-9") == "9782246827689"
    assert isbn.normaliser("9782246827685") is None           # clé fausse
    assert isbn.normaliser("2-07-036024-5") == "9782070360246"  # ISBN-10 converti
    assert isbn.normaliser("2070360248") is None
    assert isbn.normaliser("Grasset") is None
    assert isbn.ressemble("978 2246 827686") and not isbn.ressemble("grasset")


def test_plus_long_prefixe():
    connus = {"978201", "9782246", "9782070", "97827424"}
    assert isbn.plus_long_prefixe("9782246827689", connus) == "9782246"
    assert isbn.plus_long_prefixe("9782012345678", connus) == "978201"
    assert isbn.plus_long_prefixe("9791234567896", connus) is None
    assert isbn.avec_tirets("9782246827689", "9782246") == "978-2-246-82768-9"


def test_lire_notice():
    xml = """<srw:record><oai_dc:dc xmlns:dc="x">
    <dc:identifier>http://catalogue.bnf.fr/ark:/12148/cb485002767</dc:identifier>
    <dc:title>La trilogie de Constantinople / Metin Arditi</dc:title>
    <dc:creator>Arditi, Metin (1945-....). Auteur du texte</dc:creator>
    <dc:publisher>Bernard Grasset (Paris)</dc:publisher><dc:date>2025</dc:date></oai_dc:dc></srw:record>"""
    n = isbn.lire_notice(xml)
    assert n["titre"] == "La trilogie de Constantinople"
    assert n["editeur_nom"] == "Bernard Grasset" and n["date"] == "2025"
    assert n["url"] == "https://catalogue.bnf.fr/ark:/12148/cb485002767"
    assert isbn.lire_notice("<rien/>") is None


def test_departager():
    noms = {"g": "EDITIONS GALLIMARD", "j": "GALLIMARD JEUNESSE", "h": "Hoëbeke"}
    au_dessus = {"g": set(), "j": {"g"}, "h": set()}.get
    assert isbn.departager(["g"], noms.get, None, au_dessus)[0] == "g"
    assert isbn.departager(["g", "j", "h"], noms.get, "Gallimard", au_dessus)[0] == "g"
    assert isbn.departager(["g", "j", "h"], noms.get, "Gallimard jeunesse", au_dessus)[0] == "j"
    assert isbn.departager(["g", "j"], noms.get, None, au_dessus)[0] == "g"       # g détient j
    assert isbn.departager(["g", "j", "h"], noms.get, None, au_dessus) == (None, None)
