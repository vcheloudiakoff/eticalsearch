"""Construction de la fiche d'une entité, sans accès à Elasticsearch.

Entrées : l'entité, le graphe des liens, les noms des entités, les faits
utiles, les sources, la date du jour, les réglages d'ancienneté. Sortie : un
dictionnaire prêt à servir en JSON. Aucune donnée n'est corrigée ni
tranchée : les désaccords entre sources sont décrits, pas résolus.
"""

from __future__ import annotations

import yaml
from pathlib import Path

from datetime import date

from .graphe import Chemin, Graphe, Part, part_du_lien
from .modele import Lien

MOIS = ["janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août",
        "septembre", "octobre", "novembre", "décembre"]

AUCUN_FAIT = ("Aucun fait recensé dans nos sources. Cela ne veut pas dire "
              "qu'il n'y a rien à signaler.")
AUCUN_DETENTEUR = ("Aucun détenteur recensé dans nos sources. Cela ne veut pas "
                   "dire que cette entité n'a pas de propriétaire.")

SIRENE_SANS_ACTIONNAIRES = ("Le répertoire Sirene identifie cette entreprise mais ne recense "
                            "pas ses actionnaires. La liste des actionnaires d'une société non "
                            "cotée n'est pas publique en France.")

PORTEFEUILLE_MAX = 40
PHRASES_MAX = 4  # au-delà, la répartition détaillée prend le relais

STATUTS = {
    "concordant": "Les sources concordent : la carte 2025 nomme un ou des propriétaires "
                  "finaux qui figurent aussi en tête de la chaîne.",
    "partiel": "Concordance partielle : une partie seulement des propriétaires nommés par "
               "la carte 2025 figure en tête de la chaîne.",
    "desaccord": "Les sources ne concordent pas : aucun des propriétaires nommés par la "
                 "carte 2025 ne figure en tête de la chaîne.",
    "non_comparable": "Comparaison impossible : le propriétaire nommé par la carte 2025 "
                      "n'a pas été rapproché d'une entité connue.",
    "seule_source": "Aucune chaîne de détention recensée par ailleurs : la carte 2025 est "
                    "la seule source pour ce propriétaire.",
}


# --- ancienneté ---------------------------------------------------------------

def mois_ecoules(depuis: date, aujourdhui: date) -> int:
    n = (aujourdhui.year - depuis.year) * 12 + aujourdhui.month - depuis.month
    if aujourdhui.day < depuis.day:
        n -= 1
    return max(n, 0)


def anciennete(date_iso: str, source: str, aujourdhui: date, reglages: dict) -> dict:
    d = date.fromisoformat(date_iso[:10])
    n = mois_ecoules(d, aujourdhui)
    seuil = int(reglages.get("seuil_mois", 12))
    texte = f"Données de {MOIS[d.month - 1]} {d.year}"
    texte += " (ce mois-ci)." if n == 0 else f" (il y a {n} mois)."
    resultat = {"date": d.isoformat(), "mois": n, "texte": texte, "message": None}
    if n > seuil:
        message = (reglages.get("sources") or {}).get(source) \
            or reglages.get("message_defaut", "")
        resultat["message"] = " ".join(message.format(seuil=seuil).split())
    return resultat


# --- mise en forme ------------------------------------------------------------

def _part(p: Part) -> dict:
    return {"min": p.min, "max": p.max, "texte": str(p)}


class Contexte:
    def __init__(self, graphe: Graphe, entites: dict[str, dict], sources: dict[str, dict],
                 aujourdhui: date, reglages: dict, natures: dict | None = None):
        self.graphe = graphe
        self.natures = natures or {}  # config/faits.yaml : rubrique et preuve par nature
        self.entites = entites
        self.sources = sources
        self.aujourdhui = aujourdhui
        self.reglages = reglages

    def ref(self, eid: str) -> dict:
        e = self.entites.get(eid)
        return {"id": eid, "nom": e["nom"] if e else eid, "genre": e["genre"] if e else None}

    def anciennete(self, date_iso: str, source: str) -> dict:
        return anciennete(date_iso, source, self.aujourdhui, self.reglages)

    def maillon(self, l: Lien) -> dict:
        return {
            "id": l.id, "de": self.ref(l.de), "vers": self.ref(l.vers),
            "nature": l.nature, "part": _part(part_du_lien(l)),
            "part_lien": texte_part_lien(l),
            "qualificatif": l.qualificatif, "valeur_brute": l.valeur_brute,
            "source": l.source, "date": l.date,
            "anciennete": self.anciennete(l.date, l.source),
            "preuve": preuve(l),
            "part_possible": l.part_possible, "remarque": l.remarque,
        }

    def chemin(self, c: Chemin) -> dict:
        return {
            "part": _part(c.part),
            "maillons": [self.maillon(l) for l in c.depuis_la_tete],
            "entites": [self.ref(e) for e in reversed(c.entites)],
        }

    def fait(self, f: dict, via: str | None = None) -> dict:
        sortie = {
            "id": f["id"], "theme": f["theme"], "nature": f["nature"], "texte": f["texte"],
            "date": f["date"], "source": f["source"],
            "references": [{"libelle": r["libelle"],
                            "entites": [self.ref(e) for e in r["entites"]]}
                           for r in f.get("references", [])],
            "anciennete": self.anciennete(f["date"], f["source"]),
            "url": f.get("url"),
        }
        n = self.natures.get(f["nature"])
        if n:
            sortie["rubrique"] = n["rubrique"]
            sortie["preuve"] = {"type": f"p-{n['preuve']}", "libelle": PREUVES_FAITS[n["preuve"]]}
            if n.get("libelle"):
                sortie["libelle"] = n["libelle"]
        if via:
            sortie["via"] = self.ref(via)
        return sortie


# --- nature de la preuve, part d'un lien -------------------------------------------

PREUVES = {
    "registre": "Déclaré au registre",
    "acte": "Lu dans des actes",
    "enquete": "Enquête journalistique",
    "wikidata": "Wikidata",
    "openfoodfacts": "Open Food Facts",
    "openbeautyfacts": "Open Beauty Facts",
    "openproductsfacts": "Open Products Facts",
    "openpetfoodfacts": "Open Pet Food Facts",
}
# bases collaboratives des produits : une preuve par base (attribution exacte)
BASES_PRODUITS = ("openfoodfacts", "openbeautyfacts", "openproductsfacts", "openpetfoodfacts")


# mêmes types de preuve que les dossiers (docs/dossiers.md)
PREUVES_FAITS = {
    "reconnu": "Reconnu par l'entreprise",
    "officiel": "Établi par une institution publique",
    "presse": "Rapporté par la presse",
    "denonce": "Dénoncé par des organisations",
}


def charger_natures(dossier_config: Path) -> dict:
    """config/faits.yaml, vérifié : rubrique et preuve connues."""
    chemin = dossier_config / "faits.yaml"
    if not chemin.exists():
        return {}
    natures = (yaml.safe_load(chemin.read_text("utf-8")) or {}).get("natures") or {}
    for nom, n in natures.items():
        if n.get("rubrique") not in ("reproche", "engagement") or n.get("preuve") not in PREUVES_FAITS:
            raise ValueError(f"config/faits.yaml, {nom} : rubrique ou preuve inconnue")
    return natures


MARQUES_MAX = 2000


def marques_et_produits(g: Graphe, eid: str) -> list[str]:
    """Marques que `eid` possède directement (liens « marque »), puis leurs
    produits ; au plus MARQUES_MAX. Pas au-delà : un rappel d'un produit ne
    remonte qu'au propriétaire de sa marque, pas à toute la chaîne."""
    sortie: list[str] = []
    for l in g.detenus(eid):
        if l.nature == "marque" and l.vers not in sortie:
            sortie.append(l.vers)
            sortie += [p.vers for p in g.detenus(l.vers) if p.nature == "marque"]
        if len(sortie) >= MARQUES_MAX:
            break
    return list(dict.fromkeys(sortie))[:MARQUES_MAX]


def preuve(l: Lien) -> dict:
    """Sur quoi repose un lien : déclaration au registre, lecture d'un acte,
    enquête journalistique. Le lecteur doit voir la différence d'un coup d'œil."""
    if l.source == "inpi":
        genre = "acte" if ":apport:" in l.id else "registre"
    elif l.source == "mdiplo":
        genre = "enquete"
    elif l.source == "wikidata" or l.source in BASES_PRODUITS:
        genre = l.source
    else:
        genre = "autre"
    return {"type": genre, "libelle": PREUVES.get(genre, l.source)}


def _pct(x: float) -> str:
    return f"{x:.2f}".rstrip("0").rstrip(".").replace(".", ",") + "\u00a0%"


def texte_part_lien(l: Lien) -> str:
    """« 100 % », « au moins 5 % » (lien « au moins »), sinon le texte de la part."""
    p = part_du_lien(l)
    if p.chiffree and l.qualificatif == "au moins" and p.max >= 100:
        return f"au moins {_pct(p.min)}"
    return str(p).replace(" %", "\u00a0%")


# --- en bref : réponse, répartition, repères -------------------------------------------

def _de(nom: str) -> str:
    return "d'" if nom[:1].lower() in "aeiouyéèêàâîôûh" else "de "


def poids(c) -> float:
    """Pour ordonner les chemins seulement : produit des parts connues, une
    société mère ou un contrôle non chiffrés comptant pour 1."""
    w = 1.0
    for l in c.maillons:
        if l.part_min is not None:
            w *= l.part_min / 100
        elif l.nature == "participation":
            w *= 0.01
    return w


def phrase_maillon(l: Lien, ctx: "Contexte") -> list:
    """Phrase en morceaux (texte ou référence d'entité) : « H détient 100 % de C. »"""
    h, c = ctx.ref(l.de), ctx.ref(l.vers)
    p = part_du_lien(l)
    if not p.chiffree:
        if l.qualificatif == "société mère":
            return [h, f" est la société mère {_de(c['nom'])}", c, "."]
        verbe = " contrôle " if l.nature == "controle" else " a une participation dans "
        return [h, verbe, c, " (part non chiffrée)."]
    return [h, f" détient {texte_part_lien(l)} {_de(c['nom'])}", c, "."]


def repartition(eid: str, d, ctx: "Contexte") -> list[dict]:
    """Pour l'entité et chaque société de ses chaînes : détenteurs directs,
    part prouvée, part possible, part inconnue."""
    ordre: list[str] = [eid]
    for c in [c for t in d.tetes for c in t.chemins] + d.boucles:
        for e in c.entites:
            if e not in ordre:
                ordre.append(e)
    sortie = []
    for e in ordre:
        liens = ctx.graphe.detenteurs(e)
        if not liens:
            continue
        connus = [l for l in liens if l.nature == "capital" and l.part_min is not None]
        somme = sum(min(l.part_min, 100.0) for l in connus)
        segments = []
        for l in liens:
            p = part_du_lien(l)
            possible = None
            if l.part_possible is not None and p.chiffree and l.part_possible > p.min:
                possible = round(l.part_possible - p.min, 6)
            segments.append({**ctx.maillon(l), "largeur": p.min if p.chiffree else 0,
                             "largeur_possible": possible or 0})
        sortie.append({
            "entite": ctx.ref(e),
            "segments": segments,
            "inconnu": round(max(0.0, 100.0 - somme), 6),
            "non_chiffre": any(not part_du_lien(l).chiffree for l in liens),
        })
    return sortie


CLASSEMENTS = (("rangChallenges", "classement Challenges des fortunes de France"),
               ("milliardaireForbes", "classement Forbes des milliardaires"))


def classements(e: dict) -> str | None:
    """Rangs les plus récents repris par mdiplo ; None si la personne n'est
    pas dans mdiplo (on ne sait rien), phrase prudente si elle n'y est pas classée."""
    m = (e.get("attributs") or {}).get("mdiplo")
    if "mdiplo" not in e.get("sources", []):
        return None
    morceaux = []
    for cle, libelle in CLASSEMENTS:
        annees = sorted((k[len(cle):], v) for k, v in (m or {}).items() if k.startswith(cle) and v)
        if annees:
            annee, rang = annees[-1]
            morceaux.append(f"{libelle} {annee} : rang {rang}")
    if morceaux:
        return " ; ".join(morceaux) + " (repris par mdiplo, déc. 2024)."
    return ("Non cité dans les classements Challenges et Forbes repris par mdiplo (déc. 2024) ; "
            "cela ne dit rien de sa fortune.")


def en_bref(eid: str, d, ctx: "Contexte", rep: list[dict]) -> dict | None:
    if not d.detenue:
        return None
    # le chemin qui pèse le plus d'abord, en entier ; les autres têtes ensuite
    chemins = sorted((c for t in d.tetes for c in t.chemins), key=poids, reverse=True)
    principal = chemins[0] if chemins else None
    phrases = [phrase_maillon(l, ctx) for l in principal.maillons] if principal else []
    autres_tetes = []
    for c in chemins[1:]:
        if c.tete and c.tete != principal.tete and c.tete not in [x["id"] for x in autres_tetes]:
            autres_tetes.append(ctx.ref(c.tete))
    inconnus = []
    for r in rep:
        nom = r["entite"]
        if r["inconnu"] >= 100 and r["non_chiffre"]:
            inconnus.append([f"La répartition du capital {_de(nom['nom'])}", nom,
                             " n'est pas chiffrée dans nos sources."])
        elif r["inconnu"] > 0.5:
            inconnus.append([f"Les détenteurs du reste {_de(nom['nom'])}", nom,
                             f" (jusqu'à {_pct(r['inconnu'])}) ne sont pas connus."])
    reperes = []
    if len(d.tetes) == 1:
        tete = ctx.entites.get(d.tetes[0].entite) or {}
        nom = tete.get("nom", "")
        if tete.get("genre") == "personne":
            nature = "une famille" if nom.lower().startswith("famille") else "une personne"
        else:
            nature = {"organisation": "une organisation", "media": "un média"}.get(tete.get("genre"), "?")
        reperes.append({"titre": "Tête de chaîne connue", "texte": nature})
        if tete.get("genre") == "personne" and (c := classements(tete)):
            reperes.append({"titre": "Classements de fortune", "texte": c})
    # seules les organisations sont immatriculées ; un titre de presse ne l'est pas
    societes = {e for c in chemins for e in c.entites
                if (ctx.entites.get(e) or {}).get("genre") == "organisation"}
    # pays : SIREN (France) ou pays donné par Wikidata
    pays: dict[str, list[str]] = {}
    for e in sorted(societes, key=lambda x: ctx.ref(x)["nom"]):
        x = ctx.entites.get(e) or {}
        if (x.get("identifiants") or {}).get("siren"):
            p = "France"
        else:
            p = ((x.get("attributs") or {}).get("wikidata") or {}).get("pays") or "non renseigné"
        pays.setdefault(p, []).append(ctx.ref(e)["nom"])
    if societes and set(pays) != {"non renseigné"}:  # rien à dire si on ne sait rien
        if set(pays) == {"France"}:
            texte = "toutes les sociétés de la chaîne sont en France (SIREN ou Wikidata)"
        else:
            principal = max(pays, key=lambda p: (p != "non renseigné", len(pays[p])))
            texte = f"{principal} pour {len(pays[principal])} société{'s' if len(pays[principal]) > 1 else ''}"
            texte += "".join(f" ; {p} : {', '.join(n)}" for p, n in pays.items() if p != principal)
        reperes.append({"titre": "Pays", "texte": texte})
    if len(d.tetes) > 1:
        reperes.insert(0, {"titre": "Têtes de chaîne", "texte": f"{len(d.tetes)} détenteurs en tête de chaîne"})
    return {"phrases": phrases, "inconnus": inconnus[:PHRASES_MAX],
            "reperes": reperes, "autres_tetes": autres_tetes, "plus": 0}


# --- comparaison des sources -------------------------------------------------

def comparer(fait: dict, tetes: set[str], ctx: Contexte) -> dict:
    """Compare un fait « propriétaire final » aux têtes de chaîne des liens."""
    nommes = [e for r in fait.get("references", []) for e in r["entites"]]
    nommes = list(dict.fromkeys(nommes))
    non_rapproches = [r["libelle"] for r in fait.get("references", []) if not r["entites"]]
    communs = set(nommes) & tetes
    if not tetes:
        statut = "seule_source"
    elif not nommes:
        statut = "non_comparable"
    elif not communs:
        statut = "desaccord"
    elif set(nommes) <= tetes and not non_rapproches:
        statut = "concordant"
    else:
        statut = "partiel"
    return {
        "source": fait["source"], "date": fait["date"], "texte": fait["texte"],
        "anciennete": ctx.anciennete(fait["date"], fait["source"]),
        "nommes": [ctx.ref(e) for e in nommes],
        "non_rapproches": non_rapproches,
        "tetes": [ctx.ref(e) for e in sorted(tetes)],
        "communs": [ctx.ref(e) for e in sorted(communs)],
        "statut": statut, "explication": STATUTS[statut],
    }


# --- fiche ----------------------------------------------------------------------

def construire(eid: str, ctx: Contexte, faits_par_entite: dict[str, list[dict]]) -> dict:
    """`faits_par_entite` doit contenir les faits de l'entité et de ses détenteurs."""
    g = ctx.graphe
    d = g.detention(eid)
    tetes = {t.entite for t in d.tetes}

    # au-dessus : toutes les entités traversées par les chemins, sauf l'entité
    au_dessus: list[str] = []
    for c in [c for t in d.tetes for c in t.chemins] + d.boucles:
        for e in c.entites[1:]:
            if e != eid and e not in au_dessus:
                au_dessus.append(e)

    propres = [ctx.fait(f) for f in faits_par_entite.get(eid, [])]
    # des détenteurs, on reprend ce qui parle de propriété et de capital, et ce qui
    # leur est reproché ou reconnu quand la nature le prévoit (config/faits.yaml)
    herites = [ctx.fait(f, via=e) for e in au_dessus for f in faits_par_entite.get(e, [])
               if f["theme"] == "capital" or (
                   (ctx.natures.get(f["nature"]) or {}).get("heritee")
                   # jamais un reproche ni un engagement repris d'une personne
                   and not e.startswith("personne:"))]

    # de ses marques et de leurs produits : ce que la nature fait remonter
    # (config/faits.yaml, `remonte`), par exemple un rappel de produit
    dessous = marques_et_produits(g, eid)
    des_marques = [{**ctx.fait(f), "sur": ctx.ref(e)} for e in dessous for f in faits_par_entite.get(e, [])
                   if (ctx.natures.get(f["nature"]) or {}).get("remonte")]

    comparaisons = [comparer(f, tetes, ctx) for f in faits_par_entite.get(eid, [])
                    if f["nature"] == "proprietaire_final"]

    portefeuille = []
    for t in sorted(tetes):
        autres = sorted(g.portefeuille(t) - {eid}, key=lambda e: ctx.ref(e)["nom"].casefold())
        portefeuille.append({
            "tete": ctx.ref(t), "total": len(autres),
            "entites": [ctx.ref(e) for e in autres[:PORTEFEUILLE_MAX]],
        })

    sources_citees = set(ctx.entites.get(eid, {}).get("sources", []))
    sources_citees |= {l.source for c in [c for t in d.tetes for c in t.chemins] for l in c.maillons}
    sources_citees |= {f["source"] for f in propres + herites}
    sources_citees |= {l.source for l in g.detenus(eid)}

    rep = repartition(eid, d, ctx)
    return {
        "entite": ctx.entites[eid],
        "en_bref": en_bref(eid, d, ctx, rep),
        "repartition": rep,
        "detention": {
            "detenue": d.detenue,
            "message": None if d.detenue else AUCUN_DETENTEUR,
            "precision": SIRENE_SANS_ACTIONNAIRES
            if not d.detenue and "sirene" in ctx.entites[eid].get("sources", []) else None,
            "tetes": [{"entite": ctx.ref(t.entite),
                       "chemins": [ctx.chemin(c) for c in t.chemins]} for t in d.tetes],
            "boucles": [ctx.chemin(c) for c in d.boucles],
            "incoherences": [{"entite": ctx.ref(i["entite"]), "total_min": i["total_min"],
                              "liens": i["liens"]} for i in d.incoherences],
            "tronque": d.tronque,
        },
        "detient": [ctx.maillon(l) for l in g.detenus(eid)],
        "comparaisons": comparaisons,
        "portefeuille": portefeuille,
        "faits": {"propres": propres, "herites": herites, "des_marques": des_marques,
                  "message": None if propres or herites else AUCUN_FAIT},
        "sources": [ctx.sources[s] for s in sorted(sources_citees) if s in ctx.sources],
    }
