"""Commandes d'import.

    python -m eticalsearch.imports tout       télécharge, fusionne, indexe
    python -m eticalsearch.imports verifier   idem sans écrire l'index (rapport seul)
    python -m eticalsearch.imports proposer   libellés à ajouter à config/rapprochements.yaml

Options --sans-… : voir --help (dont --sans-icpe, --sans-irep, --sans-bilans-ges,
--sans-environnement pour les faits environnementaux).

Les fichiers téléchargés sont gardés dans data/raw (une version = un dossier) ;
le résultat fusionné est écrit dans data/normalise/fusion.json pour relecture.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from collections import Counter
from pathlib import Path

import yaml

from . import (bilans_ges, bodacc, carte2025, cnil, concurrence, egapro, engagements, fusion, hatvp,
               icpe, irep, mdiplo, openfoodfacts, rappelconso, sirene, wikidata)

RACINE = Path(os.environ.get("ETICALSEARCH_RACINE", Path(__file__).resolve().parents[2]))
CONFIG = RACINE / "config"
DATA = RACINE / "data"


def _yaml(nom: str) -> dict:
    with (CONFIG / nom).open(encoding="utf-8") as f:
        return yaml.safe_load(f) or {}


def charger_wikidata(entites_sirene: list | None = None) -> dict:
    """`entites_sirene` : pour chercher dans Wikidata les enseignes (noms
    d'usage) portées par de nombreuses sociétés ; sans elles, la dernière
    extraction des enseignes est reprise s'il y en a une."""
    sources, regles = _yaml("sources.yaml"), _yaml("rapprochements.yaml")
    config = sources["wikidata"]
    t = regles.get("mdiplo_sirene") or {}
    sirens = sorted({str(s) for s in [*(t.get("surs") or {}).values(), *(t.get("a_confirmer") or {}).values()]})
    chemin = wikidata.telecharger_source(config, DATA / "raw", sirens)
    ens = None
    if config.get("enseignes"):
        noms = wikidata.enseignes_sirene(entites_sirene or [], int(config["enseignes"].get("seuil", 10)))
        ens = wikidata.telecharger_enseignes(config, DATA / "raw", noms)
    mer = None
    if config.get("meres_etrangeres"):
        mer = wikidata.telecharger_meres(config, DATA / "raw", noms_etrangers_du_registre())
    return wikidata.normaliser_source(chemin, config, ens, mer)


def noms_etrangers_du_registre() -> dict[str, str]:
    """Sociétés sans SIREN où s'arrête la chaîne du registre (mères de droit
    étranger, dirigeantes), lues dans l'index `registre` : celui-ci est rempli
    par le site au fil des consultations ; l'import le lit sans jamais
    l'écrire. Index absent ou injoignable : aucun nom (la dernière extraction
    est reprise s'il y en a une)."""
    from elasticsearch import helpers
    from .. import index
    try:
        es = index.client()
        nom = f"{index.PREFIXE}registre"
        if not es.indices.exists(index=nom):
            return {}
        resumes = [h["_source"]["resume"] for h in helpers.scan(
            es, index=nom, query={"query": {"term": {"etat": "fait"}}}) if h["_source"].get("resume")]
    except Exception as e:
        print(f"  registre illisible ({type(e).__name__}) : sociétés étrangères non cherchées",
              file=sys.stderr, flush=True)
        return {}
    noms = wikidata.meres_etrangeres(resumes, _yaml("inpi.yaml").get("roles") or {})
    print(f"Registre : {len(resumes)} sociétés consultées, {len(noms)} sociétés sans SIREN à chercher dans Wikidata",
          file=sys.stderr, flush=True)
    return noms


# Open Food Facts et ses bases sœurs : (section de config/sources.yaml,
# option --sans-… pour s'en passer, nom, taille de l'export compressé mesurée
# le 23/12/2026). Même importeur pour toutes.
BASES_PRODUITS = (
    ("openfoodfacts", "off", "Open Food Facts", "1,6 Go"),
    ("openbeautyfacts", "obf", "Open Beauty Facts", "22 Mo"),
    ("openproductsfacts", "opf", "Open Products Facts", "7 Mo"),
    ("openpetfoodfacts", "opff", "Open Pet Food Facts", "3 Mo"),
)


def charger_openfoodfacts(nom: str = "openfoodfacts") -> dict | None:
    """Dernier export de la base (téléchargé s'il a plus de
    `reutiliser_jours` jours) ; date et empreinte dans le rapport."""
    config = _yaml("sources.yaml")[nom]
    taille = next((t for n, _, _, t in BASES_PRODUITS if n == nom), "?")
    print(f"{openfoodfacts.nom_base(config)} : export récent ({taille} à télécharger s'il manque) et lecture…",
          file=sys.stderr, flush=True)
    chemin, config = openfoodfacts.export_recent(config, DATA / "raw")
    config["comptes_producteurs"] = _yaml("comptes_producteurs.yaml").get("comptes") or {}
    return openfoodfacts.normaliser_source(chemin, config)


# Sources facultatives injoignables ou en erreur : sautées, l'import continue,
# et le rapport le dit (une panne d'un site public ne doit pas faire échouer
# un import d'une heure).
SAUTEES: list[str] = []


def facultatif(nom: str, fonction, defaut=None):
    try:
        return fonction()
    except Exception as e:  # réseau, format changé, site fermé…
        message = f"{nom} sautée : {type(e).__name__} : {str(e)[:200]}"
        print(message, file=sys.stderr, flush=True)
        SAUTEES.append(message)
        return defaut


def charger_egapro() -> dict:
    """Index de l'égalité professionnelle et représentation aux postes de
    direction (ministère du Travail) : 25 Mo, repris s'il a moins de
    `reutiliser_jours` jours."""
    sources = _yaml("sources.yaml")
    chemins = {sid: egapro.telecharger_source({**sources[sid], "id": sid}, DATA / "raw")
               for sid in (egapro.SOURCE_INDEX, egapro.SOURCE_REPRESENTATION)}
    return egapro.normaliser_source(chemins, sources)


def charger_hatvp() -> dict:
    """Répertoire des représentants d'intérêts (HATVP) : 14 Mo, repris s'il a
    moins de `reutiliser_jours` jours."""
    config = _yaml("sources.yaml")[hatvp.SOURCE_ID]
    chemin, jour = hatvp.telecharger_source(config, DATA / "raw")
    return hatvp.normaliser_source(chemin, jour, config)


def rapport_par_siren(lots: list[dict]) -> list[str]:
    """Section du rapport pour les sources publiées par SIREN (Egapro, HATVP)."""
    if not lots:
        return []
    lignes = ["", "## Social et influence (sources par SIREN)", ""]
    for lot in lots:
        for sid, k in lot["comptes"].items():
            lignes.append(f"- {sid} : " + ", ".join(f"{c} {v}" for c, v in k.items()))
        for nature, n in sorted((lot.get("rattaches") or {}).items()):
            lignes.append(f"  - {nature} : {n} faits rattachés à une société de la base")
        if not lot.get("rattaches"):
            lignes.append("  - aucun fait rattaché (société absente de la base)")
    return lignes


def bases_a_lire(sources: dict, sans: set[str]) -> list[str]:
    """Bases de produits présentes dans config/sources.yaml, `actif` (vrai par
    défaut), et non écartées par une option --sans-…"""
    return [nom for nom, option, _, _ in BASES_PRODUITS
            if nom in sources and (sources[nom] or {}).get("actif", True) and option not in sans]


def charger_engagements(sans: set[str] = frozenset()) -> list[dict]:
    """Listes d'engagements (Agence Bio, EPV, Écolabel européen, HVE, achats
    responsables, inclusion), de quelques mégaoctets à 21 Mo, reprises si
    téléchargées depuis moins de `reutiliser_jours` jours."""
    sources, sortie = _yaml("sources.yaml"), []
    for cle in engagements.NORMALISER:
        if cle in sans:
            continue
        print(f"Engagements : liste {cle}…", file=sys.stderr, flush=True)
        lu = facultatif(cle, lambda cle=cle: engagements.charger(cle, sources[cle], DATA / "raw"))
        if lu is not None:
            sortie.append(lu)
    return sortie


def charger_reproches(sans: set[str]) -> dict:
    """Reproches établis par des institutions publiques (docs/mesure-reproches-officiels.md),
    lus sans rattachement ; `sans` : sources à ne pas lire."""
    sources, raw, lus = _yaml("sources.yaml"), DATA / "raw", {}
    if "rappelconso" not in sans:
        print("RappelConso : export des rappels (≈ 19 Mo)…", file=sys.stderr, flush=True)
        lu = facultatif("rappelconso", lambda: rappelconso.normaliser_source(
            *rappelconso.telecharger_source(sources["rappelconso"], raw)))
        if lu is not None:
            lus["rappelconso"] = lu
    if "cnil" not in sans:
        print("CNIL : délibérations (≈ 20 Mo la première fois)…", file=sys.stderr, flush=True)
        lu = facultatif("cnil", lambda: cnil.normaliser_source(*cnil.telecharger_source(sources["cnil"], raw)))
        if lu is not None:
            lus["cnil"] = lu
    if "concurrence" not in sans:
        lu = facultatif("concurrence", lambda: concurrence.normaliser_source(
            *concurrence.telecharger_source(sources["concurrence"], raw)))
        if lu is not None:
            lus["concurrence"] = lu
    return lus


# Faits environnementaux rattachés par SIREN (docs/mesure-environnement.md) :
# identifiant de source → module d'import. Chaque module offre
# telecharger_source, lire, sirens_cites et normaliser_source.
ENVIRONNEMENT = {"icpe": icpe, "irep": irep, "bilans_ges": bilans_ges}


def charger_environnement(sans: set[str]) -> dict[str, dict]:
    """Télécharge et lit les sources environnementales retenues (celles de
    `sans` exceptées). La récolte des installations classées prend environ
    une demi-heure la première fois (≈ 1 400 requêtes à Géorisques)."""
    sources = _yaml("sources.yaml")
    lus = {}
    for nom, module in ENVIRONNEMENT.items():
        if nom in sans:
            continue
        config = sources[nom]
        print(f"{config['nom']} : téléchargement et lecture…", file=sys.stderr, flush=True)
        def lire(module=module, config=config):
            chemin = module.telecharger_source(config, DATA / "raw")
            return {"config": config, "chemin": chemin, "donnees": module.lire(chemin)}
        lu = facultatif(nom, lire)
        if lu is not None:
            lus[nom] = lu
    return lus


def sirens_environnement(env: dict[str, dict]) -> set[str]:
    """Sociétés citées par les sources environnementales qui le prévoient
    (`ajouter_societes` dans config/sources.yaml) : importées de Sirene quelle
    que soit leur activité."""
    return {s for nom, e in env.items() if e["config"].get("ajouter_societes")
            for s in ENVIRONNEMENT[nom].sirens_cites(e["donnees"])}


def normaliser_environnement(env: dict[str, dict], connus: dict[str, str]) -> dict[str, dict]:
    return {nom: ENVIRONNEMENT[nom].normaliser_source(e["chemin"], connus, e["config"], donnees=e["donnees"])
            for nom, e in env.items()}


def charger(avec_sirene: bool = True, off: dict | list[dict] | None = None, avec_etablissements: bool = True,
            eng: list[dict] | None = None, sirens_en_plus: set[str] | None = None
            ) -> tuple[dict, dict, dict | None, dict | None]:
    """`off` : bases de produits lues (Open Food Facts et bases sœurs)."""
    bases = [off] if isinstance(off, dict) else list(off or [])
    sources = _yaml("sources.yaml")
    raw = DATA / "raw"
    m = mdiplo.normaliser_source(mdiplo.telecharger_source(sources["mdiplo"], raw), sources["mdiplo"])
    c = carte2025.normaliser_source(
        carte2025.telecharger_source(sources["carte2025"], raw), sources["carte2025"])
    s = None
    if avec_sirene:
        print("Lecture de Sirene (quelques minutes)…", file=sys.stderr, flush=True)
        unites = sirene.telecharger_source(sources["sirene"], raw)
        if avec_etablissements:
            print("Établissements Sirene : téléchargement (3 Go la première fois) et lecture…",
                  file=sys.stderr, flush=True)
        etab = sirene.telecharger_etablissements(sources["sirene"], raw) if avec_etablissements else None
        # sociétés citées par les bases de produits, cherchées par leur nom
        # exact dans les activités de toutes les bases ; chaque base ne
        # garde ensuite que les siennes (openfoodfacts.relier)
        noms = set().union(*(openfoodfacts.cles_societes(o) for o in bases)) if bases else None
        activites = []
        for o in bases:
            activites += [str(a) for a in o["config"].get("activites_proprietaires") or ()
                          if str(a) not in activites]
        # titulaires des labels dont la liste le prévoit (importer_titulaires),
        # retenus même hors des secteurs suivis
        en_plus = {siren for e in eng or [] if sources[e["source"].id].get("importer_titulaires")
                   for siren in e["par_siren"]}
        s = sirene.normaliser_source(
            unites, sources["sirene"], etablissements=etab, noms=noms, activites_noms=tuple(activites),
            sirens_en_plus=en_plus | (sirens_en_plus or set()))
    b = None
    if s is not None:
        # annonces téléchargées pour les secteurs suivis seulement, pas pour
        # les holdings ; une holding citée par une annonce y est rattachée
        suivis = {str(k) for k in sources["sirene"]["secteurs"]}
        connus = {e.identifiants["siren"]: e.id for e in s["entites"]}
        a_telecharger = [e.identifiants["siren"] for e in s["entites"]
                         if e.attributs["sirene"]["activite"] in suivis]
        print(f"Annonces BODACC de {len(a_telecharger)} sociétés…", file=sys.stderr, flush=True)
        chemins = bodacc.telecharger_source(sources["bodacc"], a_telecharger, raw)
        b = bodacc.normaliser_source(chemins, connus, sources["bodacc"])
    return m, c, s, b


def rapport(m: dict, c: dict, f: dict, sir: dict | None = None, bod: dict | None = None,
            off: dict | list[dict] | None = None, off_relie: dict | list[dict] | None = None,
            par_siren: list[dict] | None = None, eng: list[dict] | None = None,
            reproches: dict | None = None, env: dict | None = None) -> str:
    lignes = ["# Rapport d'import", ""]
    for s in f["sources"]:
        lignes.append(f"- {s.id} : {s.nom} — données du {s.date_donnees}, version {s.version[:12]}, "
                      f"licence {s.licence}")
    lignes += ["", "## Entités", ""]
    for genre, n in sorted(Counter(e.genre for e in f["entites"]).items()):
        lignes.append(f"- {genre} : {n}")
    par_source = Counter(tuple(sorted(e.sources)) for e in f["entites"])
    for srcs, n in sorted(par_source.items()):
        lignes.append(f"  - présentes dans {' + '.join(srcs)} : {n}")
    lignes += ["", "## Liens (mdiplo)", ""]
    for (nature, chiffre), n in sorted(Counter(
            (l.nature, "part chiffrée" if l.part_min is not None else "part non chiffrée")
            for l in f["liens"]).items()):
        lignes.append(f"- {nature}, {chiffre} : {n}")
    intervalles = sum(1 for l in f["liens"] if l.part_min is not None and l.part_min != l.part_max)
    lignes.append(f"- dont parts en intervalle (« supérieur à », « inférieur à ») : {intervalles}")
    lignes += ["", "## Faits (carte 2025)", ""]
    faits = [x for x in f["faits"] if x.source == carte2025.SOURCE_ID]
    refs = [r for x in faits for r in x.references]
    lignes.append(f"- propriétaire final déclaré : {len(faits)} médias")
    lignes.append(f"- libellés de propriétaire rapprochés : {sum(1 for r in refs if r['entites'])}"
                  f" / {len(refs)}")
    if sir is not None:
        lignes += ["", "## Sirene", ""]
        lignes.append(f"- unités légales lues : {sir['lues']:,}".replace(",", " "))
        lignes.append(f"- retenues (secteurs, actives, diffusibles, personnes morales) : {len(sir['entites'])}")
        lignes.append(f"  - dont retenues par un établissement d'un secteur suivi : {sir.get('par_etablissement', 0)}")
        lignes.append(f"  - dont retenues hors secteurs parce qu'une source les cite par leur SIREN "
                      f"(société à mission, label, environnement) : {sir.get('par_engagement', 0)}")
        for code, n in sorted(Counter(e.attributs["sirene"]["activite"] for e in sir["entites"]).items()):
            lignes.append(f"  - {code} : {n}")
    if bod is not None:
        lignes += ["", "## BODACC", ""]
        lignes.append(f"- annonces lues (hors dépôts de comptes) : {bod['lues']}")
        lignes.append(f"- faits créés : {len(bod['faits'])}, pour "
                      f"{len({x.entite for x in bod['faits']})} sociétés")
        for nature, n in sorted(Counter(x.nature for x in bod["faits"]).items()):
            lignes.append(f"  - {nature} : {n}")
    lues = [off] if isinstance(off, dict) else list(off or [])
    reliees = [off_relie] if isinstance(off_relie, dict) else list(off_relie or [])
    for off, off_relie in zip(lues, reliees):
        k = off_relie["compte"]
        n = lambda x: f"{x:,}".replace(",", " ")
        lignes += ["", f"## {off_relie.get('nom') or 'Open Food Facts'}", ""]
        lignes.append(f"- lignes lues : {n(off['lues'])} ; produits vendus en France : {n(off['retenues'])}, "
                      f"dont avec marque : {n(off['avec_marque'])}, citant une société : {n(off['avec_societe'])}")
        lignes.append(f"- marques distinctes : {n(len(off['marques']))} ; entités marque créées : {n(k['marques'])}")
        lignes.append(f"- marques reliées à une société Sirene (lien « marque ») : {n(k['marques_reliees'])}")
        lignes.append(f"- non reliées : plusieurs sociétés citées {n(k['plusieurs_societes'])}, "
                      f"nom absent de Sirene {n(k['societe_absente'])}, "
                      f"nom porté par plusieurs sociétés {n(k['societe_homonymes'])}")
        lignes.append(f"- noms de société écrits comme marque, écartés : {n(k['marque_nom_de_societe'])}")
        lignes.append(f"- produits (code-barres) : {n(k['produits'])}"
                      + (f", {n(k['produits_au_dela_du_plafond'])} au-delà du plafond"
                         if k["produits_au_dela_du_plafond"] else ""))
    lignes += rapport_par_siren(par_siren or [])
    natures_eng = ("societe_a_mission", "economie_sociale_solidaire", "certification_bio",
                   "entreprise_patrimoine_vivant", "ecolabel_europeen", "certification_hve",
                   "label_achats_responsables", "insertion_activite_economique", "geiq",
                   "travail_protege")
    comptes = Counter(x.nature for x in f["faits"] if x.nature in natures_eng)
    if comptes or eng:
        lignes += ["", "## Engagements et reconnaissances", ""]
        for nature in natures_eng:
            if comptes[nature]:
                lignes.append(f"- {nature} : {comptes[nature]} faits")
        for e in eng or []:
            lignes.append(f"- liste {e['source'].id} (mise à jour du {e['source'].date_donnees}) : "
                          f"{e['lues']} lignes, {e['sans_siret']} sans SIRET valide, "
                          f"{len(e['par_siren'])} SIREN distincts, "
                          f"{e.get('rattaches', 0)} rattachés à une société de la base")
    lignes += rapport_reproches(reproches or {})
    if env:
        n = lambda x: f"{x:,}".replace(",", " ")
        lignes += ["", "## Environnement", ""]
        if "icpe" in env:
            k = env["icpe"]["compte"]
            lignes.append(f"- installations classées (Géorisques, au {env['icpe']['source'].date_donnees}) : "
                          f"{n(k['installations'])} lues, {n(k['avec_siret'])} avec un SIRET, "
                          f"{n(k['societes'])} sociétés exploitantes, dont {n(k['rattachees'])} dans la base")
            lignes.append(f"  - faits « installations exploitées » : {n(k['faits_installations'])}")
            lignes.append(f"  - faits « mises en demeure » : {n(k['faits_mises_en_demeure'])} "
                          f"({n(k['arretes'])} arrêtés, dont {n(k['sanctions'])} dont le titre mentionne "
                          "une amende ou une astreinte)")
        if "irep" in env:
            k = env["irep"]["compte"]
            lignes.append(f"- registre des émissions polluantes ({env['irep']['source'].version[:12]}) : "
                          f"{n(k['etablissements'])} établissements, {n(k['societes'])} sociétés, "
                          f"faits pour {n(k['rattachees'])} sociétés de la base")
        if "bilans_ges" in env:
            k = env["bilans_ges"]["compte"]
            lignes.append(f"- bilans GES (ADEME) : {n(k['bilans'])} bilans d'entreprises et d'associations, "
                          f"{n(k['societes'])} sociétés, faits pour {n(k['rattachees'])} sociétés de la base "
                          f"et {n(k['consolidees'])} sociétés comprises dans le bilan consolidé d'une autre")
    lignes += ["", "## Avertissements", ""]
    avert_sirene = sir["avertissements"] if sir else []
    if len(avert_sirene) > 20:
        avert_sirene = avert_sirene[:20] + [f"… et {len(sir['avertissements']) - 20} autres (Sirene)"]
    avert_off = [a for o in lues for a in o["avertissements"]]
    avert_eng = [a for e in eng or [] for a in e.get("avertissements") or []]
    for a in (SAUTEES + m["avertissements"] + c["avertissements"] + avert_sirene + avert_off + avert_eng
              + f["journal"]):
        lignes.append(f"- {a}")
    return "\n".join(lignes) + "\n"


def rapport_reproches(relies: dict) -> list[str]:
    """Lignes du rapport pour les reproches établis par des institutions publiques."""
    if not relies:
        return []
    n = lambda x: f"{x:,}".replace(",", " ")
    lignes = ["", "## Reproches établis par des institutions publiques", ""]
    if "rappelconso" in relies:
        k = relies["rappelconso"]["compte"]
        lignes.append(f"- RappelConso : {n(k['rappels'])} fiches lues, {n(k['rappels_rattaches'])} rattachées "
                      f"à une entité ; faits sur des produits (code-barres) {n(k['faits_produits'])}, "
                      f"sur des marques {n(k['faits_marques'])}, sur des sociétés "
                      f"(config/rapprochements.yaml) {n(k['faits_societes'])} ; sans marque {n(k['sans_marque'])}")
    if "cnil" in relies:
        k, r = relies["cnil"]["compte"], relies["cnil"]
        lignes.append(f"- CNIL : {n(k['sanctions'])} délibérations de sanction ; anonymes ou hors sociétés "
                      f"{n(k['anonymes_ou_hors_societes'])} ; publication nominative expirée "
                      f"{n(k['publication_nominative_expiree'])} ; faits créés {n(k['faits'])} ; "
                      f"sociétés nommées non rattachées {n(k['societes_non_rattachees'])}")
        lignes += [f"  - non rattachée : {x}" for x in r["non_rattachees"][:30]]
    if "concurrence" in relies:
        k, r = relies["concurrence"]["compte"], relies["concurrence"]
        lignes.append(f"- Autorité de la concurrence : {n(k['decisions_avec_sanction'])} décisions avec un "
                      f"montant de sanction ; plusieurs entreprises concernées (non importées) "
                      f"{n(k['plusieurs_entreprises'])} ; faits créés {n(k['faits'])} ; "
                      f"entreprise non rattachée {n(k['non_rattachees'])}")
        lignes += [f"  - non rattachée : {x}" for x in r["non_rattachees"][:30]]
    return lignes


def sauver(f: dict, texte_rapport: str) -> Path:
    dossier = DATA / "normalise"
    dossier.mkdir(parents=True, exist_ok=True)
    sortie = {
        "sources": [s.vers_dict() for s in f["sources"]],
        "entites": [e.vers_dict() for e in f["entites"]],
        "liens": [l.vers_dict() for l in f["liens"]],
        "faits": [x.vers_dict() for x in f["faits"]],
    }
    (dossier / "fusion.json").write_text(json.dumps(sortie, ensure_ascii=False, indent=1), "utf-8")
    (dossier / "rapport.md").write_text(texte_rapport, "utf-8")
    return dossier


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="imports", description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("commande", choices=["tout", "verifier", "proposer"])
    p.add_argument("--sans-sirene", action="store_true", help="ne pas lire Sirene (plus rapide)")
    p.add_argument("--sans-etablissements", action="store_true",
                   help="ne pas lire les établissements Sirene (3 Go à télécharger la première fois)")
    for _, option, nom, taille in BASES_PRODUITS:
        p.add_argument(f"--sans-{option}", action="store_true",
                       help=f"ne pas lire {nom} ({taille} à télécharger s'il manque ; "
                            f"seulement si la base est active dans config/sources.yaml)")
    p.add_argument("--sans-egapro", action="store_true",
                   help="ne pas lire l'index de l'égalité professionnelle (25 Mo)")
    p.add_argument("--sans-hatvp", action="store_true",
                   help="ne pas lire le répertoire des représentants d'intérêts de la HATVP (14 Mo)")
    for cle, nom in (("agencebio", "l'annuaire de l'Agence Bio"),
                     ("epv", "la liste des entreprises du patrimoine vivant"),
                     ("ecolabel", "les listes de l'Écolabel européen (ADEME)"),
                     ("hve", "l'annuaire des exploitations Haute Valeur Environnementale (3 Mo)"),
                     ("achats-responsables", "la liste du label Relations fournisseurs et achats responsables"),
                     ("inclusion", "les structures de l'inclusion de data·inclusion (21 Mo)")):
        p.add_argument(f"--sans-{cle}", action="store_true", help=f"ne pas lire {nom}")
    p.add_argument("--sans-rappelconso", action="store_true", help="ne pas lire RappelConso")
    p.add_argument("--sans-cnil", action="store_true", help="ne pas lire les sanctions de la CNIL")
    p.add_argument("--sans-concurrence", action="store_true",
                   help="ne pas lire les sanctions de l'Autorité de la concurrence")
    p.add_argument("--sans-icpe", action="store_true",
                   help="ne pas lire les installations classées (Géorisques, ≈ 30 min la première fois)")
    p.add_argument("--sans-irep", action="store_true", help="ne pas lire le registre des émissions polluantes")
    p.add_argument("--sans-bilans-ges", action="store_true", help="ne pas lire les bilans GES de l'ADEME")
    p.add_argument("--sans-environnement", action="store_true",
                   help="ne lire aucune des trois sources environnementales")
    args = p.parse_args(argv)

    sources = _yaml("sources.yaml")
    sans = {o for _, o, _, _ in BASES_PRODUITS if getattr(args, f"sans_{o}")}
    noms_off = [] if args.commande == "proposer" else bases_a_lire(sources, sans)
    off = [o for nom in noms_off if (o := facultatif(nom, lambda nom=nom: charger_openfoodfacts(nom)))]
    eng = [] if args.commande == "proposer" else charger_engagements(
        {k for k in engagements.NORMALISER if getattr(args, f"sans_{k}")})
    sans_env = set(ENVIRONNEMENT) if args.sans_environnement or args.commande == "proposer" else {
        nom for nom, option in (("icpe", args.sans_icpe), ("irep", args.sans_irep),
                                ("bilans_ges", args.sans_bilans_ges)) if option}
    env = charger_environnement(sans_env)
    m, c, s, b = charger(avec_sirene=not args.sans_sirene and args.commande != "proposer", off=off,
                         avec_etablissements=not args.sans_etablissements, eng=eng,
                         sirens_en_plus=sirens_environnement(env))
    w = charger_wikidata(s["entites"] if s else None)
    regles = _yaml("rapprochements.yaml")
    if args.commande == "proposer":
        sys.stdout.write(fusion.proposer(m, c, regles))
        sys.stdout.write(fusion.proposer_wikidata(m, w, regles))
        return 0
    off_relie = [openfoodfacts.relier(o, s["par_nom"] if s else None, o["config"]) for o in off]
    par_siren = []
    if not args.sans_egapro:
        print("Egapro : index de l'égalité professionnelle (25 Mo s'il manque)…", file=sys.stderr, flush=True)
        if (lot := facultatif("egapro", charger_egapro)) is not None:
            par_siren.append(lot)
    if not args.sans_hatvp:
        print("HATVP : répertoire des représentants d'intérêts (14 Mo s'il manque)…",
              file=sys.stderr, flush=True)
        if (lot := facultatif("hatvp", charger_hatvp)) is not None:
            par_siren.append(lot)
    try:
        f = fusion.fusionner(m, c, regles, s, b, w, off_relie, par_siren, eng)
    except fusion.RapprochementManquant as e:
        print(e, file=sys.stderr)
        return 2
    sans_rep = {nom for nom in ("rappelconso", "cnil", "concurrence") if getattr(args, f"sans_{nom}")}
    relies = fusion.ajouter_reproches(f, charger_reproches(sans_rep), regles, _yaml("sources.yaml"))
    env_faits = normaliser_environnement(env, fusion.par_siren(f["entites"]))
    for r in env_faits.values():
        fusion.ajouter_faits(f, r)
    texte = rapport(m, c, f, s, b, off, off_relie, par_siren, eng, relies, env_faits)
    dossier = sauver(f, texte)
    print(texte)
    print(f"Résultat écrit dans {dossier}")
    if args.commande == "tout":
        from .. import index
        comptes = index.ecrire(index.client(), {
            "sources": [s.vers_dict() for s in f["sources"]],
            "entites": [e.vers_dict() for e in f["entites"]],
            "liens": [l.vers_dict() for l in f["liens"]],
            "faits": [x.vers_dict() for x in f["faits"]],
        })
        print("Index Elasticsearch :", ", ".join(f"{k} {v}" for k, v in comptes.items()))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
