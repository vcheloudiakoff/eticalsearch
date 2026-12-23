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

Règle « société mère » (`meres`), mise au point le 22/12/2026 sur les
annexes de 12 sociétés de l'échantillon. Formulations reconnues :

1. le bloc normalisé « entité qui établit les états financiers consolidés de
   l'ensemble le plus grand / le plus petit d'entités dont l'entité fait partie
   en tant que filiale » (règlement ANC 2022-06, PCG art. 831-4) : nom, siège,
   SIREN si l'entité est française ;
2. « les comptes de la société sont inclus … dans les comptes consolidés de X »,
   « fait l'objet d'une consolidation … par la société X », « fait partie du
   périmètre de consolidation du groupe X » ;
3. l'intégration fiscale : « groupe d'intégration fiscale dont la société mère
   est X », « société tête de groupe : X ». Ce régime suppose que la mère
   détient au moins 95 % de la filiale, directement ou indirectement (CGI,
   art. 223 A) ;
4. « le capital social est détenu à N % par X ».

Une société qui se désigne elle-même (« tête de groupe, à savoir France
Télévisions SA ») est écartée. Les SIREN sont ceux écrits près du nom, clé de
contrôle vérifiée ; un nom sans SIREN reste un nom, à rapprocher ensuite.

Le PDF est lu en mémoire, jamais conservé (ocr.py : dossier temporaire
effacé aussitôt). Seuls ces constats
sortent du module : ni extrait, ni nom de personne. Un PDF sans texte est
signalé « scanné » ; ses pages sont lues par reconnaissance de texte
(ocr.py) quand les réglages le permettent, et le résultat porte alors `ocr`.
"""

from __future__ import annotations

import re

from ..normalisation import normaliser
from . import ocr as reconnaissance
from .actes import texte_des_pages
from .nombres import siren_valide  # noqa: F401 (utilisée aussi par l'API)

PAGES_MAX = 400          # des comptes consolidés dépassent souvent 200 pages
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
        r"(?:dispensee?|exemptee?) (?:de l.obligation )?d.etablir (?:et de publier )?des (?:comptes|etats financiers) consolides",
        r"n.etablit pas (?:de comptes|d.etats financiers) consolides", r"exemption de consolidation",
        r"l\.? ?233-17",
    ],
    "confidentialite": [
        r"ne (?:soit|sera|seront|soient) pas rendus? publics?", r"declaration de confidentialite",
        r"option (?:pour la|de) confidentialite", r"l\.? ?232-25",
    ],
}
_MOTIFS = {k: re.compile("|".join(v)) for k, v in MOTIFS.items()}
_SIREN = re.compile(r"(?<!\d)(\d{3})[ .\u00a0]?(\d{3})[ .\u00a0]?(\d{3})(?!\d)")


# polices mal encodées : ligatures rendues par d'autres caractères
# (vu le 22/12/2026 dans des comptes déposés : « integraɵon », « meʃre », « Υiscale »)
# appliquée après normaliser, qui met en minuscules : « Ɵ » devient « ɵ », « Υ » « υ »
_LIGATURES = str.maketrans({"ɵ": "ti", "ʃ": "tt", "υ": "f", "ﬁ": "fi", "ﬂ": "fl", "ﬀ": "ff", "ﬃ": "ffi", "ﬄ": "ffl"})


def _texte(brut: str) -> str:
    return normaliser(re.sub(r"\s+", " ", brut)).translate(_LIGATURES)

FORMES = r"(?:sa|sas|sasu|sarl|eurl|snc|sca|se|scs|sc|bv|b\.v\.?|nv|ltd|limited|gmbh|ag|slu|sl|spa|srl|inc|llc|plc)"
# fin d'un nom : adresse, capital, numéro, ponctuation forte, suite de phrase
_FIN_NOM = re.compile(
    r"\s*(?:[,;:()\[\]«»\u2013\u2014]|\s-\s|\.\s|(?<![a-z])\d|\bsiege\b|\bcapital\b|\badresse\b|\bimmatricul|\bdont\b|\bqui\b"
    r"|\bsous\b|\bau\b|\bn°|\brcs\b|\bsiren\b|\bavec\b|\bentite\b|\bles comptes\b|\bconvention\b|\bdepuis\b"
    r"|\bsuivant\b|\bselon\b|\bpour\b|\bdans\b|\bet (?:les|la|le|ses|de)\b|$)")
_PAS_UN_NOM = {"", "ci-dessous", "ci-apres", "suivant", "suivante", "suivantes", "la societe", "societe", "groupe",
               "le groupe", "-", "nom", "denomination", "francaise", "une societe francaise", "elle-meme"}

# intitulés de formulaires laissés vides (« tête de groupe : date de clôture : »)
_ETIQUETTE = re.compile(r"(?:date|adresse|montant|exercice|designation|denomination|siret?|n°|numero|forme|nom)\b"
                        # comptes consolidés d'une tête de groupe : méthodes, pas des sociétés (mesure du 22/12/2026)
                        r"|(?:la |une )?(?:methode|integration|mise en equivalence|consolidation|depuis|filiales|"
                        r"entreprises|participations|societes|entites|ensemble|perimetre|exercice)\b")

_MERES = [
    # 1. bloc normalisé : le nom suit l'en-tête (« nom : cma cgm siege : … »)
    ("consolidante", r"entite etablissant les etats financiers consolides de l.ensemble le plus (?P<ensemble>grand|petit) d.entites"
                     r"[^:]{0,120}?en tant qu(?:e|.entite) filiale\s*(?:nom\s*:?\s*)(?P<nom>[^:]{2,80}?)\s+siege\b"),
    # 1 bis. bloc normalisé : le nom précède l'en-tête (« … consolides ecotone holdco i 217 chemin … 850055351 entite etablissant … »)
    ("consolidante", r"informations sur l.entite qui etablit les etats financiers consolides\s*:?\s*"
                     r"(?:informations sur l.entite qui etablit les etats financiers consolides\s*)?(?:nom\s*:?\s*)?"
                     r"(?P<nom>[a-z][^:]{1,80}?)(?=\s+(?:siege\b|\d))"),
    # 2. inclus dans les comptes consolidés de X
    ("consolidante", r"(?:inclus|integres?|consolides?|compris)e?s?,?\s(?:[^.]{0,80}?)dans les (?:comptes|etats financiers) consolides"
                     r" (?:de|du groupe|de la societe)\b\s*:?\s*(?:nom de la societe\s*:\s*)?(?P<nom>[^:]{2,80})"),
    # 3. consolidée par la société X ; périmètre de consolidation du groupe X
    ("consolidante", r"(?:fait l.objet d.une consolidation|est consolidee?|sont consolides)[^.]{0,80}?\bpar (?:la societe |le groupe )?(?P<nom>[^:]{2,80})"),
    ("consolidante", r"(?:fait partie du|(?:incluse?|integree?|comprise?)s? dans le) perimetre de consolidation"
                     r" (?:du groupe |de la societe |de )(?P<nom>[^:]{2,80})"),
    # 4. intégration fiscale : au moins 95 %, directement ou indirectement
    ("integration_fiscale", r"integration fiscale[^.]{0,120}?dont la (?:societe )?(?:mere|tete de groupe) est (?:la societe )?(?P<nom>[^:]{2,80})"),
    ("integration_fiscale", r"(?:societe )?tete de (?:groupe|l.integration)(?: fiscale?| fiscal)?\s*(?::|, a savoir|est|, une societe francaise\s*:)\s*"
                            r"(?:la societe )?(?P<nom>[^:]{2,80})"),
    # 5. capital détenu à N % par X
    ("capital", r"capital (?:social )?(?:de la societe )?(?:est )?detenu (?:a hauteur de |a )?(?P<part>\d{1,3}(?:[.,]\d+)?) ?% par "
                r"(?:la societe |le groupe )?(?P<nom>[^:]{2,80})"),
]
_MERES = [(g, re.compile(m)) for g, m in _MERES]


def _nom(brut: str) -> str | None:
    """Le nom de société au début de `brut`, coupé à la première fin plausible."""
    brut = brut.strip()
    if not brut[:1].isalnum():  # « (filiales et entreprises associées » : début de parenthèse, pas un nom
        return None
    m = _FIN_NOM.search(brut, 1)
    nom = brut[: m.start()] if m else brut
    nom = re.sub(r"^(?:la societe|le groupe|societe|groupe)\s+", "", nom).strip(" .-'\"")
    if nom in _PAS_UN_NOM or _ETIQUETTE.match(nom) or len(nom) < 2 or len(nom) > 70 or not re.search(r"[a-z]", nom):
        return None
    return nom


def _mots(nom: str) -> set[str]:
    return {m for m in re.findall(r"[a-z0-9]+", nom) if not re.fullmatch(FORMES, m) and len(m) > 1}


ETRANGERES = re.compile(r"\b(?:bv|b\.v\.?|nv|ltd|limited|gmbh|ag|slu|sl|spa|srl|inc|llc|plc)$")
_FORME_FIN = re.compile(rf"(?:\s+{FORMES}\.?)+$")
_FORME_DEBUT = re.compile(rf"^(?:{FORMES}\.?\s+)+")


def sans_forme(nom: str) -> str:
    """« sas les mousquetaires » → « les mousquetaires » ; Sirene écrit les
    dénominations sans la forme juridique."""
    return _FORME_DEBUT.sub("", _FORME_FIN.sub("", nom.strip())).strip()


def cle_societe(nom: str) -> str:
    """Forme de comparaison d'un nom de société, forme juridique ôtée, sans
    accents, casse, espaces ni ponctuation (« Action Holding B.V. » =
    « ACTION HOLDING BV » = « actionholding »). Sert à retrouver une société
    de droit étranger dans Wikidata (23/12/2026) : deux noms ne sont
    rapprochés que si ces formes sont égales, jamais par approximation."""
    from ..normalisation import cle_enseigne
    return cle_enseigne(sans_forme(normaliser(re.sub(r"\s+", " ", nom))))


def etrangere(nom: str) -> bool:
    """Forme juridique étrangère en fin de nom (« action holding bv ») : le
    registre français ne permet pas de remonter au-dessus."""
    return bool(ETRANGERES.search(nom.strip()))


def _soi(nom: str, nom_soi: str | None) -> bool:
    """La société se nomme elle-même : le nom trouvé contient tous les mots du
    sien (« France Télévisions SA » pour France Télévisions). « Danone » pour
    Danone Produits Frais France n'est pas elle-même."""
    if not nom_soi:
        return False
    a, b = _mots(nom), _mots(normaliser(nom_soi))
    return bool(b) and a >= b


def meres(pages: list[str], siren: str, nom_soi: str | None = None) -> list[dict]:
    """Sociétés qui consolident ou détiennent `siren`, d'après ses comptes.
    Chaque constat : genre (consolidante, integration_fiscale, capital), nom,
    siren (s'il est écrit à côté), part_min (95 pour l'intégration fiscale,
    N pour « détenu à N % »), ensemble (grand / petit pour le bloc normalisé),
    page."""
    trouves: dict[tuple, dict] = {}
    for n, page in enumerate(pages, 1):
        t = _texte(page)
        for genre, motif in _MERES:
            for m in motif.finditer(t):
                nom = _nom(m.group("nom"))
                if not nom or _soi(nom, nom_soi):
                    continue
                suite = t[m.start("nom"): m.start("nom") + 250]
                sirens = [s for s in ("".join(x.groups()) for x in _SIREN.finditer(suite))
                          if siren_valide(s) and s != siren]
                part = None
                if genre == "capital":
                    part = float(m.group("part").replace(",", "."))
                    if not 0 < part <= 100:
                        continue
                elif genre == "integration_fiscale":
                    part = 95.0
                ensemble = m.group("ensemble") if "ensemble" in m.re.groupindex else None
                cle = (genre, sirens[0] if sirens else nom)
                if cle not in trouves:
                    trouves[cle] = {"genre": genre, "nom": nom, "siren": sirens[0] if sirens else None,
                                    "part_min": part, "ensemble": ensemble, "page": n}
    return list(trouves.values())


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


def lire(pdf: bytes, siren: str, nom_soi: str | None = None,
         ocr: reconnaissance.Reglages | None = None) -> dict:
    """Constats d'un PDF de comptes ; `scanne` s'il n'a pas de texte, `ocr` :
    nombre de pages lues par reconnaissance de texte (avec `ocr` réglé)."""
    pages = texte_des_pages(pdf, PAGES_MAX)
    tronque = len(pages) >= PAGES_MAX
    scanne = sum(len(p.strip()) for p in pages) < 200
    pages, lues_ocr, non_lues = reconnaissance.lire_document(pdf, pages, ocr)
    plus = {"ocr": lues_ocr} if lues_ocr else {}
    if lues_ocr and non_lues:
        plus["ocr_non_lues"] = non_lues
    if sum(len(p.strip()) for p in pages) < 200:
        return {"pages": len(pages), "scanne": True, **plus}
    texte = _texte(" ".join(pages))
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
    return {"pages": len(pages), "tronque": tronque, "scanne": scanne, **plus, "trouve": trouve,
            "meres": meres(pages, siren, nom_soi),
            "siren_consolidante": pres["consolidante"], "siren_filiales": pres["filiales"],
            "siren_ailleurs": len(tous - set(pres["consolidante"]) - set(pres["filiales"]))}
