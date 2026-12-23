"""Import d'Open Food Facts et de ses bases sœurs (Open Beauty Facts, Open
Products Facts, Open Pet Food Facts ; toutes : base ODbL 1.0, contenus
DbCL 1.0) : marques et sociétés qui les publient, produits vendus en France.

Une seule implémentation, paramétrée par la section de config/sources.yaml
de chaque base : `id` (identifiant de source, « openfoodfacts » par défaut),
`nom`, `nom_court` (dans les textes), `suffixe_natures` (natures des faits),
`site` (adresse des fiches), `url_telechargement`, `colonnes` (les
exports des bases sœurs n'ont pas la colonne `brands` : on lit `brands_en`),
`activites_proprietaires` (activités NAF des sociétés rattachables).

Lit l'export CSV (`en.openfoodfacts.org.products.csv.gz` et équivalents,
colonnes séparées par des tabulations, UTF-8) en flux, ligne à ligne, sans le
décompresser sur le disque. Seuls les produits dont `countries_tags` contient
le pays retenu (`pays`) sont lus. Mesures préalables :
docs/mesure-open-food-facts.md, docs/mesure-open-beauty-facts.md.

Deux champs d'Open Food Facts désignent une société :
- `brand_owner` : propriétaire de la marque, texte libre (rare en France) ;
- `owner` : compte de la plateforme des producteurs qui publie la fiche
  (« org-laita-s-a-s ») ; c'est le fabricant ou son distributeur en France,
  pas forcément la société titulaire de la marque.

Règles, sans rien deviner :
1. une marque = un nom du champ `brands` (liste séparée par des virgules),
   comparé par son identifiant (slug) ; entité `marque:<slug>` créée si elle
   compte au moins `produits_min_par_marque` produits ou si elle est reliée,
   sauf si son nom est celui d'une société citée pour elle (le champ donne
   parfois la société : « Ferrero, Nutella, FERRERO FRANCE COMMERCIALE ») ;
2. une société citée est comparée par `cle_societe` (slug sans forme
   juridique) aux unités légales Sirene actives, diffusibles, personnes
   morales, des activités `activites_proprietaires` ;
3. **lien** « marque » société → marque seulement si tous les produits de la
   marque qui citent une société citent la même, et si son nom est porté par
   une seule unité Sirene des activités de la base ; sinon un **fait** donne
   les sociétés citées telles quelles, avec leur nombre de produits
   (désaccord affiché, jamais tranché) ;
4. **produits** : seulement ceux d'une marque reliée qui citent eux-mêmes la
   société, au plus `produits_par_marque` par marque (les plus scannés) et
   `produits_max` en tout ; entité `produit:ean-<code>` avec le code-barres
   dans `identifiants.ean` (code GS1 valide seulement), lien « marque »
   marque → produit, et un fait « origine » avec le lieu de fabrication et le
   code emballeur tels qu'écrits, et le lien vers la fiche Open Food Facts.

Aucune image ni ressource d'Open Food Facts n'est gardée : seulement le lien
vers la fiche du produit (attribution exigée par Open Food Facts).
"""

from __future__ import annotations

import csv
import gzip
import heapq
import io
import sys
from collections import Counter
from datetime import date, datetime, timezone
from pathlib import Path

from ..modele import Entite, Fait, Lien, Source
from ..normalisation import cle_societe, nettoyer, slug
from .telechargement import sha256, telecharger

SOURCE_ID = "openfoodfacts"          # base par défaut (sans `id` dans la config)
SITE = "https://world.openfoodfacts.org"
CHAMPS = ("brand_owner", "owner")
LIBELLE_CHAMP = {
    "brand_owner": "propriétaire de la marque (champ brand_owner)",
    "owner": "compte producteur qui publie la fiche (champ owner)",
}
# colonnes lues, sous leur nom dans l'export d'Open Food Facts ; une base sœur
# peut les lire sous un autre nom (`colonnes` dans sa config)
COLONNES = ("brands", "manufacturing_places", "emb_codes")


# --- paramètres d'une base --------------------------------------------------------

def source_id(config: dict) -> str:
    return config.get("id") or SOURCE_ID


def nom_base(config: dict) -> str:
    """Nom de la base dans les textes (« Open Beauty Facts »)."""
    return config.get("nom_court") or "Open Food Facts"


def url_produit(config: dict, code: str) -> str:
    return f"{config.get('site') or SITE}/product/{code}"


def url_marque(config: dict, s: str) -> str:
    return f"{config.get('site') or SITE}/brand/{s}"


def fichier(config: dict) -> str:
    """Nom du fichier téléchargé : celui de l'adresse de l'export."""
    return config["url_telechargement"].rstrip("/").rsplit("/", 1)[-1]


def colonne(config: dict, nom: str) -> str:
    return (config.get("colonnes") or {}).get(nom, nom)


def natures(config: dict) -> tuple[str, str]:
    """Natures des faits (sociétés citées pour une marque, fiche d'un produit)."""
    suffixe = config.get("suffixe_natures") or "open_food_facts"
    return f"societes_{suffixe}", f"fiche_{suffixe}"


# --- téléchargement -------------------------------------------------------------

def destination(config: dict, dossier_raw: Path, jour: str | None = None) -> Path:
    return dossier_raw / source_id(config) / (jour or config["date_donnees"]) / fichier(config)


def telecharger_source(config: dict, dossier_raw: Path) -> Path:
    """Fichier figé par config/sources.yaml (date et empreinte)."""
    if not config.get("date_donnees"):
        raise RuntimeError(f"{nom_base(config)} : date_donnees non renseignée dans config/sources.yaml "
                           "(laisser vide pour prendre l'export le plus récent)")
    return telecharger(config["url_telechargement"], destination(config, dossier_raw),
                       config.get("sha256"))


def export_recent(config: dict, dossier_raw: Path, aujourd_hui: date | None = None) -> tuple[Path, dict]:
    """L'export à importer et la configuration datée qui va avec.

    L'export change chaque nuit : on ne fige pas son empreinte d'avance (décidé
    le 23/12/2026). Si `date_donnees` est renseignée, ce fichier-là, contrôlé
    par son empreinte ; sinon le dernier export déjà téléchargé s'il a moins de
    `reutiliser_jours` jours, sinon celui du jour. La date et l'empreinte
    calculée sont écrites dans la source, donc dans le rapport d'import."""
    if config.get("date_donnees"):
        return telecharger_source(config, dossier_raw), config
    aujourd_hui = aujourd_hui or date.today()
    garder = int(config.get("reutiliser_jours", 7))
    deja = sorted((p.parent.name for p in (dossier_raw / source_id(config)).glob(f"*/{fichier(config)}")),
                  reverse=True)
    recents = [j for j in deja if (aujourd_hui - date.fromisoformat(j)).days < garder]
    if recents:
        jour = recents[0]
        chemin = destination(config, dossier_raw, jour)
    else:
        jour = aujourd_hui.isoformat()
        chemin = telecharger(config["url_telechargement"], destination(config, dossier_raw, jour))
    return chemin, {**config, "date_donnees": jour, "sha256": sha256(chemin)}


def telecharger_export_du_jour(config: dict, dossier_raw: Path) -> tuple[Path, str, str]:
    """Télécharge l'export du jour (1,6 Go pour Open Food Facts) ; renvoie chemin, date, empreinte à
    recopier dans config/sources.yaml."""
    jour = date.today().isoformat()
    chemin = telecharger(config["url_telechargement"], destination(config, dossier_raw, jour))
    return chemin, jour, sha256(chemin)


def construire_source(config: dict, date_consultation: str, version: str) -> Source:
    return Source(
        id=source_id(config), nom=config["nom"], producteur=config["producteur"], url=config["url"],
        licence=config["licence"], licence_url=config["licence_url"],
        attribution=config["attribution"], date_donnees=config["date_donnees"],
        date_consultation=date_consultation, version=version,
        url_telechargement=config["url_telechargement"], note=config.get("note"),
    )


# --- lecture ----------------------------------------------------------------------

def lignes(chemin: Path):
    """Lignes de l'export (dict par colonne), en flux. Une ligne dont le nombre
    de colonnes diffère de l'en-tête est rendue comme None (comptée à part)."""
    csv.field_size_limit(1 << 30)
    brut = gzip.open(chemin, "rb") if chemin.suffix == ".gz" else chemin.open("rb")
    with brut, io.TextIOWrapper(brut, encoding="utf-8", errors="replace", newline="") as texte:
        lecteur = csv.reader(texte, delimiter="\t", quoting=csv.QUOTE_NONE)
        entete = next(lecteur)
        for ligne in lecteur:
            yield dict(zip(entete, ligne)) if len(ligne) == len(entete) else None


def marques(texte: str) -> list[tuple[str, str]]:
    """[(slug, nom affiché)] du champ `brands`, sans doublon."""
    vues, sortie = set(), []
    for morceau in (texte or "").split(","):
        nom = nettoyer(morceau)
        if nom.lower().startswith("xx:"):
            nom = nettoyer(nom[3:])
        try:
            s = slug(nom)
        except ValueError:
            continue
        if s not in vues:
            vues.add(s)
            sortie.append((s, nom))
    return sortie


# comptes producteurs relus à la main (config/comptes_producteurs.yaml) :
# « org-unilever-france-gms » → nom Sirene de la société, et son SIREN
COMPTES: dict[str, dict] = {}


def cles_verifiees() -> dict[str, str]:
    """{clé du nom Sirene: SIREN} des comptes relus à la main."""
    return {cle_societe(c["nom"]): str(c["siren"]) for c in COMPTES.values()}


def societes(ligne: dict) -> dict[str, tuple[str, str]]:
    """{clé de société: (champ, texte d'origine)} cités par un produit."""
    sortie = {}
    for champ in CHAMPS:
        v = nettoyer(ligne.get(champ) or "")
        if champ == "owner":
            if not v.startswith("org-"):
                continue  # compte d'une personne, pas d'une société
            cle = (cle_societe(COMPTES[v]["nom"]) if v in COMPTES
                   else cle_societe(v.removeprefix("org-")))
        else:
            cle = cle_societe(v)
        if v and cle:
            sortie.setdefault(cle, (champ, v))
    return sortie


def ean_valide(code: str) -> bool:
    """Code GS1 (EAN-8, UPC-A, EAN-13, GTIN-14) dont la clé de contrôle est juste."""
    if not code.isdigit() or len(code) not in (8, 12, 13, 14):
        return False
    chiffres = [int(c) for c in code]
    somme = sum(c * (3 if i % 2 == 0 else 1) for i, c in enumerate(reversed(chiffres[:-1])))
    return (10 - somme % 10) % 10 == chiffres[-1]


def _scans(v: str) -> int:
    try:
        return int(float(v or 0))
    except ValueError:
        return 0


def normaliser_source(chemin: Path, config: dict, date_consultation: str | None = None) -> dict:
    """Lit l'export et rassemble, par marque, les sociétés citées et les
    meilleurs produits candidats. Ne rapproche rien de Sirene (voir `relier`)."""
    date_consultation = date_consultation or datetime.now(timezone.utc).isoformat(timespec="seconds")
    COMPTES.clear()
    COMPTES.update(config.get("comptes_producteurs") or {})
    pays = config.get("pays", "en:france")
    c_marques, c_fab, c_emb = (colonne(config, c) for c in COLONNES)
    base = nom_base(config)
    par_marque = int(config.get("produits_par_marque", 200))
    agreg: dict[str, dict] = {}
    lues = retenues = mal_formees = avec_marque = avec_societe = 0
    for l in lignes(chemin):
        lues += 1
        if l is None:
            mal_formees += 1
            continue
        if pays not in (l.get("countries_tags") or "").split(","):
            continue
        retenues += 1
        ms = marques(l.get(c_marques) or "")
        if not ms:
            continue
        avec_marque += 1
        socs = societes(l)
        avec_societe += bool(socs)
        code = (l.get("code") or "").strip()
        for s, nom in ms:
            a = agreg.setdefault(s, {"noms": Counter(), "produits": 0, "societes": {}, "candidats": []})
            a["produits"] += 1
            if len(a["noms"]) < 20 or nom in a["noms"]:
                a["noms"][nom] += 1
            for cle, (champ, texte) in socs.items():
                c = a["societes"].setdefault(cle, {"produits": 0, "textes": Counter()})
                c["produits"] += 1
                c["textes"][(champ, texte)] += 1
            if socs and ean_valide(code):
                produit = (_scans(l.get("unique_scans_n")), code, lues, {
                    "nom": nettoyer(l.get("product_name") or "")[:200],
                    "marques": nettoyer(l.get(c_marques) or "")[:200],
                    "societes": sorted(socs),
                    "fabrication": nettoyer(l.get(c_fab) or "")[:300],
                    "emballeur": nettoyer(l.get(c_emb) or "")[:300],
                })
                if len(a["candidats"]) < par_marque:
                    heapq.heappush(a["candidats"], produit)
                elif produit[:2] > a["candidats"][0][:2]:
                    heapq.heapreplace(a["candidats"], produit)
        if lues % 500_000 == 0:
            print(f"  {base} : {lues:,} lignes lues".replace(",", " "), file=sys.stderr, flush=True)
    version = config.get("sha256") or sha256(chemin)
    avertissements = []
    if mal_formees:
        avertissements.append(f"{base} : {mal_formees} lignes mal formées ignorées")
    return {
        "config": config,
        "source": construire_source(config, date_consultation, version),
        "marques": agreg,
        "lues": lues, "retenues": retenues, "avec_marque": avec_marque, "avec_societe": avec_societe,
        "avertissements": avertissements,
    }


def cles_societes(off: dict) -> set[str]:
    """Noms de société à chercher dans Sirene (voir sirene.normaliser_source)."""
    return {c for a in off["marques"].values() for c in a["societes"]}


# --- rapprochement et création des entités ------------------------------------------

def _nom_marque(a: dict) -> str:
    # forme la plus fréquente ; à égalité, la première rencontrée. Les exports
    # des bases sœurs donnent souvent l'identifiant (« yves-rocher ») au lieu
    # du nom écrit : une forme écrite (« Yves Rocher ») passe avant.
    formes = [n for n, _ in a["noms"].most_common()]
    ecrites = [n for n in formes if n != slug(n)]
    return (ecrites or formes)[0]


def _cites(c: dict) -> str:
    return " ; ".join(f"« {t} » ({LIBELLE_CHAMP[ch]})" for (ch, t), _ in c["textes"].most_common(3))


def relier(off: dict, par_nom: dict[str, list[Entite]] | None, config: dict) -> dict:
    """Entités marque et produit, liens et faits, d'après les sociétés citées
    et les unités Sirene de même nom (`par_nom`, None si Sirene n'est pas lu).
    Si la config donne `activites_proprietaires`, seules les unités de ces
    activités comptent (Sirene est lu une fois pour toutes les bases).

    Renvoie aussi `societes` : les unités Sirene désignées, à ajouter à la base
    si elles n'y sont pas déjà."""
    sid, base = source_id(config), nom_base(config)
    actives = tuple(str(a) for a in config.get("activites_proprietaires") or ())
    COMPTES.clear()
    COMPTES.update(config.get("comptes_producteurs") or {})
    verifiees = cles_verifiees()
    if par_nom is not None and actives:
        # compte relu à la main : la société de ce SIREN, quelle que soit son activité
        par_nom = {cle: ([e for e in us if e.identifiants.get("siren") == verifiees[cle]] if cle in verifiees
                         else [e for e in us if str((e.attributs.get("sirene") or {}).get("activite") or "")
                               .startswith(actives)]) for cle, us in par_nom.items()}
    date_d = off["source"].date_donnees
    minimum = int(config.get("produits_min_par_marque", 5))
    plafond = int(config.get("produits_max", 100_000))
    entites, liens, faits, retenues_sirene = [], [], [], {}
    compte = Counter()
    candidats_produits = []  # (scans, code, infos, marque, société)
    for s, a in sorted(off["marques"].items()):
        mid = f"marque:{s}"
        nom = _nom_marque(a)
        socs = a["societes"]
        if cle_societe(nom) in socs or any(cle_societe(n) in socs for n in a["noms"]):
            # le champ « brands » donne parfois la société elle-même
            # (« Ferrero France Commerciale ») : pas une marque
            compte["marque_nom_de_societe"] += 1
            continue
        unique = None
        if len(socs) == 1 and par_nom is not None:
            (cle, c), = socs.items()
            homonymes = par_nom.get(cle) or []
            # assez de produits, et la majorité de ceux de la marque : un seul
            # produit cité par Carrefour ne fait pas de Softsoap une marque Carrefour
            assez = (c["produits"] >= int(config.get("lien_produits_min", 2))
                     and c["produits"] >= float(config.get("lien_part_min", 0.5)) * a["produits"])
            if len(homonymes) == 1 and not assez:
                compte["societe_trop_peu_de_produits"] += 1
            elif len(homonymes) == 1:
                unique = (cle, c, homonymes[0])
            else:
                compte["societe_" + ("absente" if not homonymes else "homonymes")] += 1
        elif len(socs) > 1:
            compte["plusieurs_societes"] += 1
        if unique is None and a["produits"] < minimum:
            continue
        alias = [n for n, _ in a["noms"].most_common(5) if n != nom]
        entites.append(Entite(
            id=mid, nom=nom, genre="marque", alias=alias,
            attributs={sid: {"produits_france": a["produits"], "url": url_marque(config, s)}},
            sources=[sid]))
        compte["marques"] += 1
        if unique is not None:
            cle, c, soc = unique
            retenues_sirene[soc.id] = soc
            liens.append(Lien(
                id=f"{sid}:{s}:{soc.identifiants['siren']}", de=soc.id, vers=mid,
                nature="marque", part_min=None, part_max=None,
                qualificatif=f"société citée pour la marque ({base})",
                valeur_brute=_cites(c), date=date_d, source=sid,
                ids_source=sorted(p[1] for p in a["candidats"])[:20],
                remarque=(f"{c['produits']} produits sur {a['produits']} vendus en France citent cette "
                          f"société, aucun n'en cite une autre. Rattachée à Sirene par le nom exact : "
                          f"seule société active de ce nom dans les activités retenues. "
                          f"Le compte producteur peut être le distributeur en France plutôt que "
                          f"la société titulaire de la marque.")))
            compte["marques_reliees"] += 1
            for scans, code, _, infos in a["candidats"]:
                candidats_produits.append((scans, code, infos, mid, cle))
        elif socs:
            faits.append(fait_societes(mid, nom, a, par_nom, date_d, retenues_sirene, config))
    # produits : les plus scannés d'abord, un code-barres une seule fois
    candidats_produits.sort(key=lambda p: (-p[0], p[1]))
    vus: dict[str, Entite] = {}
    for scans, code, infos, mid, cle in candidats_produits:
        if cle not in infos["societes"]:
            continue
        pid = f"produit:ean-{code}"
        if pid not in vus:
            if len(vus) >= plafond:
                compte["produits_au_dela_du_plafond"] += 1
                continue
            vus[pid] = Entite(
                id=pid, nom=infos["nom"] or f"{infos['marques']} ({code})", genre="produit",
                identifiants={"ean": code},
                attributs={sid: {"url": url_produit(config, code), "marques": infos["marques"],
                                 "scans": scans}},
                sources=[sid])
            faits.append(fait_produit(pid, code, infos, date_d, config))
        liens.append(Lien(
            id=f"{sid}:{mid.removeprefix('marque:')}:{code}", de=mid, vers=pid, nature="marque",
            part_min=None, part_max=None, qualificatif=f"produit vendu sous la marque ({base})",
            valeur_brute=infos["marques"], date=date_d, source=sid, ids_source=[code]))
    entites += vus.values()
    compte["produits"] = len(vus)
    return {"source": off["source"], "nom": base, "entites": entites, "liens": liens, "faits": faits,
            "societes": list(retenues_sirene.values()), "compte": compte}


def fait_societes(mid: str, nom: str, a: dict, par_nom: dict | None, date_d: str,
                  retenues: dict[str, Entite], config: dict | None = None) -> Fait:
    """Sociétés citées pour une marque, telles quelles, quand aucune n'est
    rattachée sans doute (plusieurs sociétés, nom absent de Sirene ou porté
    par plusieurs unités, Sirene non lu). Une société dont le nom n'est porté
    que par une unité Sirene est désignée dans `references` (et ajoutée à
    `retenues`), sans lien de détention."""
    config = config or {}
    sid, s = source_id(config), mid.removeprefix("marque:")
    morceaux, references = [], []
    for cle, c in sorted(a["societes"].items(), key=lambda kv: (-kv[1]["produits"], kv[0])):
        homonymes = None if par_nom is None else (par_nom.get(cle) or [])
        if homonymes is None:
            etat, ids = "Sirene non lu", []
        elif not homonymes:
            etat, ids = "aucune société active de ce nom dans Sirene (activités retenues)", []
        elif len(homonymes) == 1:
            soc = homonymes[0]
            retenues[soc.id] = soc
            etat, ids = f"seule société active de ce nom dans Sirene : SIREN {soc.identifiants['siren']}", [soc.id]
        else:
            etat, ids = f"{len(homonymes)} sociétés actives de ce nom dans Sirene, non rattachée", []
        morceaux.append(f"{_cites(c)}, {c['produits']} produits — {etat}")
        references.append({"libelle": c["textes"].most_common(1)[0][0][1], "entites": ids})
    return Fait(
        id=f"{sid}:societes:{s}", entite=mid, theme="capital",
        nature=natures(config)[0], date=date_d,
        texte=(f"Sociétés citées par {nom_base(config)} pour les {a['produits']} produits « {nom} » "
               f"vendus en France : " + " · ".join(morceaux) + "."),
        source=sid, references=references, url=url_marque(config, s))


def fait_produit(pid: str, code: str, infos: dict, date_d: str, config: dict | None = None) -> Fait:
    config = config or {}
    morceaux = [f"Marques : {infos['marques']}."]
    morceaux.append(f"Lieux de fabrication ou de transformation : {infos['fabrication']}."
                    if infos["fabrication"] else "Lieu de fabrication non renseigné.")
    morceaux.append(f"Code emballeur : {infos['emballeur']}." if infos["emballeur"]
                    else "Code emballeur non renseigné.")
    return Fait(id=f"{source_id(config)}:produit:{code}", entite=pid, theme="origine",
                nature=natures(config)[1], date=date_d, texte=" ".join(morceaux),
                source=source_id(config), url=url_produit(config, code))
