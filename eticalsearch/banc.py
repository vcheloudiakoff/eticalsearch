"""Banc d'essai du repli web (docs/BRIEF.md, étape 3).

Sans clé d'API, la grille se remplit à la main : pour chaque entité de
config/banc.yaml et chaque couple moteur × requête du modèle « propriété »,
on ouvre la recherche et on note si l'un des 5 premiers résultats donne le
propriétaire attendu, et quel site l'a donné. Les réponses sont gardées dans
un petit index (un document par entité, non indexé, comme le compteur du
registre). La synthèse donne le tableau, la recommandation de moteur et de
requête par défaut, et la liste des sites qui ont fourni les bonnes
réponses (point de départ d'un futur moteur maison).

    python -m eticalsearch.banc             # synthèse → docs/banc-essai/resultats.md
"""

from __future__ import annotations

import argparse
import re
import urllib.parse
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

import yaml

from .repli import modeles as repli_modeles

RACINE = Path(__file__).resolve().parents[1]
TYPES = {"generale": "générale", "sources_choisies": "sources choisies", "simplifiee": "simplifiée"}
REPONSES = ("oui", "non")


def charger(config: Path) -> dict:
    d = yaml.safe_load((config / "banc.yaml").read_text("utf-8"))
    vus = set()
    for e in d["entites"]:
        if e["id"] in vus:
            raise ValueError(f"banc.yaml : entité « {e['id']} » en double")
        vus.add(e["id"])
        if not e.get("attendu"):
            raise ValueError(f"banc.yaml : « {e['id']} » sans propriétaire attendu")
        e.setdefault("reference", "https://fr.wikipedia.org/w/index.php?search="
                     + urllib.parse.quote_plus(e["nom"]))
    return d


def cellules(reglages: repli_modeles.Reglages, banc: dict, e: dict) -> list[dict]:
    """Les couples moteur × requête à essayer pour une entité, dans l'ordre
    d'affichage du repli (même construction que la fiche)."""
    r = repli_modeles.repli(reglages, e["nom"], secteurs=e.get("secteurs") or [],
                            seulement={banc.get("intention", "propriete")})
    sortie = []
    for intention in r["intentions"]:
        for q in intention["requetes"]:
            for l in q["liens"]:
                sortie.append({"id": f"{q['type']}:{l['moteur']}", "type": q["type"],
                               "moteur": l["moteur"], "nom_moteur": l["nom"],
                               "texte": q["texte"], "url": l["url"]})
    return sortie


def avec_releves(banc: dict, reponses: dict[str, dict]) -> dict[str, dict]:
    """Relevés dictés (config/banc.yaml, `releves`) complétés par les notes de
    la page, qui l'emportent case par case."""
    sortie = {}
    for eid, cases in (banc.get("releves") or {}).items():
        sortie[eid] = {"cellules": {cid: {"reponse": c["reponse"], "site": (c.get("sites") or [""])[0],
                                          "sites": list(c.get("sites") or []), "note": c.get("note", ""),
                                          "releve": True}
                                    for cid, c in cases.items()}}
    for eid, doc in reponses.items():
        cases = sortie.setdefault(eid, {"cellules": {}})["cellules"]
        for cid, c in ((doc or {}).get("cellules") or {}).items():
            if c.get("auto") and (cases.get(cid) or {}).get("releve"):
                continue  # une mesure automatique ne remplace pas un relevé humain
            cases[cid] = c
    return sortie


def grille(reglages, banc: dict, reponses: dict[str, dict]) -> dict:
    reponses = avec_releves(banc, reponses)
    lignes = []
    for e in banc["entites"]:
        notees = (reponses.get(e["id"]) or {}).get("cellules") or {}
        lignes.append({**e, "cellules": [{**c, "reponse": notees.get(c["id"])}
                                         for c in cellules(reglages, banc, e)]})
    return {"entites": lignes, "nombre_resultats": banc.get("nombre_resultats", 5),
            "synthese": synthese(reglages, banc, reponses)}


def site_de(texte: str) -> str:
    """« https://www.lesechos.fr/x » ou « Les Echos (lesechos.fr) » → « lesechos.fr »."""
    texte = (texte or "").strip().lower()
    m = re.search(r"([a-z0-9-]+(?:\.[a-z0-9-]+)+)", texte)
    if not m:
        return texte
    hote = m.group(1)
    return hote[4:] if hote.startswith("www.") else hote


def noter(reponses: dict, entite: str, cellule: str, reponse: str | None, site: str = "") -> dict:
    """Met à jour le document d'une entité ; `reponse` None efface la case."""
    if reponse is not None and reponse not in REPONSES:
        raise ValueError(f"réponse « {reponse} » : oui, non ou rien")
    doc = reponses.get(entite) or {"cellules": {}}
    if reponse is None:
        doc["cellules"].pop(cellule, None)
    else:
        doc["cellules"][cellule] = {"reponse": reponse, "site": site_de(site) if reponse == "oui" else "",
                                   "le": datetime.now(timezone.utc).isoformat(timespec="seconds")}
    return doc


def synthese(reglages, banc: dict, reponses: dict[str, dict]) -> dict:
    """Taux par couple moteur × requête, recommandation, sites ayant répondu."""
    reponses = avec_releves(banc, reponses)
    ordre_moteurs = [m.id for m in reglages.moteurs]
    total = len(banc["entites"])
    colonnes: dict[str, dict] = {}
    sites, par_entite = Counter(), {}
    for e in banc["entites"]:
        notees = (reponses.get(e["id"]) or {}).get("cellules") or {}
        trouve = False
        for c in cellules(reglages, banc, e):
            k = colonnes.setdefault(c["id"], {"id": c["id"], "type": c["type"], "moteur": c["moteur"],
                                               "nom_moteur": c["nom_moteur"], "oui": 0, "notees": 0})
            n = notees.get(c["id"])
            if n:
                k["notees"] += 1
                if n["reponse"] == "oui":
                    k["oui"] += 1
                    trouve = True
                    for site in n.get("sites") or ([n["site"]] if n.get("site") else []):
                        sites[site] += 1
        par_entite[e["id"]] = trouve
    for k in colonnes.values():
        k["taux"] = round(k["oui"] / k["notees"], 3) if k["notees"] else None
    # au moins les trois quarts des entités notées pour être recommandé
    eligibles = [k for k in colonnes.values() if k["notees"] >= max(1, round(total * 0.75))]
    rang = lambda k: (-k["taux"], ordre_moteurs.index(k["moteur"]) if k["moteur"] in ordre_moteurs else 99,
                      list(TYPES).index(k["type"]) if k["type"] in TYPES else 9)
    recommande = sorted(eligibles, key=rang)[0] if eligibles else None
    return {"colonnes": sorted(colonnes.values(), key=lambda k: (list(TYPES).index(k["type"]) if k["type"] in TYPES else 9,
                                                                  ordre_moteurs.index(k["moteur"]) if k["moteur"] in ordre_moteurs else 99)),
            "recommande": recommande, "total": total,
            "cases": sum(k["notees"] for k in colonnes.values()),
            "cases_total": sum(1 for e in banc["entites"] for _ in cellules(reglages, banc, e)),
            "sans_reponse": sorted(eid for eid, t in par_entite.items()
                                   if not t and (reponses.get(eid) or {}).get("cellules")),
            "sites": sites.most_common()}


def rapport(s: dict, banc: dict) -> str:
    pct = lambda k: "—" if k["taux"] is None else f"{round(k['taux'] * 100)} %"
    l = ["# Banc d'essai du repli web : résultats", "",
         f"Généré le {datetime.now(timezone.utc).date().isoformat()} d'après la grille remplie à la main "
         f"({s['cases']} cases notées sur {s['cases_total']}). Question : l'un des "
         f"{banc.get('nombre_resultats', 5)} premiers résultats donne-t-il le propriétaire attendu "
         "(config/banc.yaml) ?", "",
         "| Requête | Moteur | Trouvé | Entités notées | Taux |", "|---|---|---|---|---|"]
    for k in s["colonnes"]:
        l.append(f"| {TYPES.get(k['type'], k['type'])} | {k['nom_moteur']} | {k['oui']} | {k['notees']} | {pct(k)} |")
    l += ["", "## Recommandation", ""]
    r = s["recommande"]
    if r:
        l.append(f"Par défaut : **{r['nom_moteur']}**, requête **{TYPES.get(r['type'], r['type'])}** "
                 f"({pct(r)} sur {r['notees']} entités). Règle : meilleur taux parmi les couples notés pour "
                 "au moins les trois quarts des entités ; à égalité, l'ordre de config/moteurs.yaml.")
    else:
        l.append("Pas encore de recommandation : aucun couple n'est noté pour les trois quarts des entités.")
    if s["sans_reponse"]:
        l += ["", "Aucune requête n'a trouvé le propriétaire pour : " + ", ".join(s["sans_reponse"]) + "."]
    l += ["", "## Sites qui ont fourni les bonnes réponses", "",
          "Point de départ de la liste des sites privilégiés et d'un futur moteur maison.", ""]
    l += [f"- {site} : {n}" for site, n in s["sites"]] or ["- (aucun noté)"]
    return "\n".join(l) + "\n"


# --- mesure automatique (moteurs à API) --------------------------------------

PAGE_MAX = 2_000_000
AGENT = "Eticalsearch-banc/0.1 (logiciel libre, AGPL-3.0)"


def lire_page(url: str) -> str:
    """Texte brut d'une page de résultat (balises retirées), « » si illisible."""
    import html
    import urllib.request
    try:
        r = urllib.request.Request(url, headers={"User-Agent": AGENT, "Accept": "text/html"})
        with urllib.request.urlopen(r, timeout=15) as rep:
            if "html" not in (rep.headers.get("Content-Type") or ""):
                return ""
            brut = rep.read(PAGE_MAX).decode(rep.headers.get_content_charset() or "utf-8", "replace")
    except Exception:
        return ""
    brut = re.sub(r"(?is)<(script|style)\b.*?</\1>", " ", brut)
    return html.unescape(re.sub(r"<[^>]+>", " ", brut))


def _contient(texte: str, noms: list[str]) -> str | None:
    from .normalisation import normaliser
    t = " " + re.sub(r"[^a-z0-9]+", " ", normaliser(texte)) + " "
    for nom in noms:
        n = " " + re.sub(r"[^a-z0-9]+", " ", normaliser(nom)).strip() + " "
        if n.strip() and n in t:
            return nom
    return None


def juger(resultats, attendu: list[str], lire=lire_page) -> dict:
    """Règle lisible, sans IA : « oui » si un des noms attendus figure dans le
    titre ou l'extrait d'un résultat ; sinon dans le texte de sa page. Les
    sites qui le donnent sont gardés dans l'ordre des résultats."""
    sites, preuves = [], []
    for rang, r in enumerate(resultats, 1):
        nom = _contient(f"{r.titre} {r.extrait} {r.url}", attendu)
        comment = "extrait"
        if not nom:
            nom, comment = _contient(lire(r.url), attendu), "page"
        if nom:
            site = site_de(r.url)
            if site not in sites:
                sites.append(site)
            preuves.append(f"{rang}. {site} ({comment} : {nom})")
    return {"reponse": "oui" if sites else "non", "site": sites[0] if sites else "", "sites": sites,
            "note": "; ".join(preuves) if preuves else f"aucun des {len(resultats)} résultats ne cite "
                    + " ou ".join(attendu),
            "resultats": [{"titre": r.titre, "url": r.url} for r in resultats],
            "auto": True, "le": datetime.now(timezone.utc).isoformat(timespec="seconds")}


def executer(reglages, banc: dict, moteur, memoire, lire=lire_page, journal=print, etat: dict | None = None) -> dict:
    """Mesure toutes les cases du moteur `moteur` (qui sait `chercher`). Une
    case notée à la main n'est pas remplacée."""
    etat = etat if etat is not None else {}
    nombre = banc.get("nombre_resultats", 5)
    faites = erreurs = 0
    for e in banc["entites"]:
        doc = memoire.toutes().get(e["id"]) or {"cellules": {}}
        for c in cellules(reglages, banc, e):
            if c["moteur"] != moteur.id:
                continue
            deja = doc["cellules"].get(c["id"])
            if deja and not deja.get("auto"):
                continue
            etat["en_cours"] = f"{e['nom']} — {TYPES.get(c['type'], c['type'])}"
            try:
                doc["cellules"][c["id"]] = juger(moteur.chercher(c["texte"], nombre), e["attendu"], lire)
                faites += 1
            except Exception as ex:
                erreurs += 1
                journal(f"{e['id']} {c['id']} : {type(ex).__name__} : {ex}")
                etat["derniere_erreur"] = f"{e['nom']} : {type(ex).__name__} : {str(ex)[:200]}"
            etat["faites"], etat["erreurs"] = faites, erreurs
        memoire.ecrire(e["id"], doc)
    etat["en_cours"] = None
    return {"faites": faites, "erreurs": erreurs}


class MemoireBanc:
    """Réponses du banc, un document par entité, dans un index non interrogé."""

    def __init__(self, es, prefixe: str):
        self.es, self.index = es, f"{prefixe}banc"

    def toutes(self) -> dict[str, dict]:
        from elasticsearch import helpers
        if not self.es.indices.exists(index=self.index):
            return {}
        return {h["_id"]: h["_source"] for h in helpers.scan(self.es, index=self.index)}

    def ecrire(self, entite: str, doc: dict) -> None:
        if not self.es.indices.exists(index=self.index):
            self.es.indices.create(index=self.index, mappings={"enabled": False},
                                   settings={"number_of_shards": 1, "number_of_replicas": 0})
            self.es.cluster.health(index=self.index, wait_for_status="green", timeout="30s")
        self.es.index(index=self.index, id=entite, document=doc, refresh=True)


def main(argv=None) -> None:
    from . import index
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("--sortie", type=Path, default=RACINE / "docs" / "banc-essai" / "resultats.md")
    p.add_argument("--brave", action="store_true", help="mesurer d'abord les cases Brave par l'API (BRAVE_API_CLE)")
    args = p.parse_args(argv)
    config = RACINE / "config"
    banc, reglages = charger(config), repli_modeles.charger(config)
    if args.brave:
        from .repli.moteurs.brave import BraveApi
        print(executer(reglages, banc, BraveApi(), MemoireBanc(index.client(), index.PREFIXE)))
    texte = rapport(synthese(reglages, banc, MemoireBanc(index.client(), index.PREFIXE).toutes()), banc)
    args.sortie.parent.mkdir(parents=True, exist_ok=True)
    args.sortie.write_text(texte, "utf-8")
    print(texte)


if __name__ == "__main__":
    main()
