"""Mesure sur un échantillon de sociétés (décidée le 22/12/2026, docs/PLAN.md).

But : savoir, chiffres à l'appui, ce que le registre et les documents
déposés permettent d'apprendre sur la détention, avant d'ajouter de
nouvelles règles à la remontée de la chaîne. Combien de documents sont
confidentiels, combien sont scannés et combien de ceux-là ont été lus par
reconnaissance de texte (ocr.py), combien de comptes nomment leur société
mère (règle « société mère », comptes.py) ou listent des filiales, combien
de fois la règle « apport de titres » trouve quelque chose.

L'échantillon est dans `config/mesure.yaml`. Chaque société mesurée donne
une ligne (index `registre-mesures`) : des nombres, des SIREN et des noms de
sociétés, jamais d'extrait de document ni de nom de personne.
"""

from __future__ import annotations

from pathlib import Path

import yaml

from .comptes import TYPES


def charger(config: Path) -> dict:
    c = yaml.safe_load((config / "mesure.yaml").read_text("utf-8")) or {}
    vus = set()
    for e in c.get("echantillon") or []:
        s = str(e["siren"])
        if not (len(s) == 9 and s.isdigit()) or s in vus:
            raise ValueError(f"mesure.yaml : SIREN invalide ou en double : {s}")
        vus.add(s)
        e["siren"] = s
    return c


def construire(siren: str, resume: dict | None, etat: str, requetes: int | None, quand: str,
               controle: set[str] | None = None) -> dict:
    """La ligne de mesure d'une société, d'après son résumé du registre.
    `controle` : codes des rôles de contrôle (commissaires aux comptes), comptés
    à part des dirigeants. Les actes lus sont ceux du résumé : relus, ou gardés
    de la consultation précédente (mesure sur les comptes seulement)."""
    ligne = {"siren": siren, "mesure_le": quand, "etat": etat, "requetes": requetes}
    if not resume:
        return ligne
    conf = resume.get("confidentiels") or {}
    lectures = resume.get("lectures") or []
    tous = resume.get("dirigeants") or []
    controle = controle or set()
    dirigeants = [d for d in tous if d.get("role") not in controle]
    bilans = resume.get("bilans") or []
    actes = {
        "publics": len(resume.get("actes") or []), "confidentiels": conf.get("actes", 0),
        "lus": len(lectures), "scannes": sum(bool(l.get("scanne")) for l in lectures),
        "ocr": sum(bool(l.get("ocr")) for l in lectures),
        "erreurs": sum("erreur" in l for l in lectures),
        "avec_apport": sum(bool(l.get("constats")) for l in lectures),
    }
    return {
        **ligne,
        "denomination": resume.get("denomination"),
        "forme_juridique": resume.get("forme_juridique"),
        "associe_unique": resume.get("associe_unique"),
        "associe_unique_dirigeant": resume.get("associe_unique_dirigeant"),
        "dirigeants": {"personnes": sum(d["type"] == "personne" for d in dirigeants),
                       "societes": sum(d["type"] == "societe" for d in dirigeants),
                       "controle": len(tous) - len(dirigeants)},
        "actes": actes,
        "comptes": {
            "publics": len(bilans), "confidentiels": conf.get("bilans", 0),
            "consolides_publics": sum(b.get("type") == "K" for b in bilans),
            "dernier_depot": max((b.get("date_depot") or "" for b in bilans), default="") or None,
            "lus": resume.get("comptes_lus") or [],
        },
        "lecture_incomplete": resume.get("lecture_incomplete", False),
    }


def _pct(n: int, total: int) -> str:
    return f"{n}/{total} ({round(100 * n / total)} %)" if total else "0/0"


def meres(m: dict) -> list[dict]:
    """Sociétés mères trouvées dans les comptes lus d'une ligne (règle
    « société mère », eticalsearch/inpi/comptes.py), sans doublon."""
    vues, sortie = set(), []
    for c in m.get("comptes", {}).get("lus") or []:
        for r in c.get("meres") or []:
            cle = r.get("siren") or r["nom"]
            if cle not in vues:
                vues.add(cle)
                sortie.append(r)
    return sortie


def synthese(echantillon: list[dict], mesures: dict[str, dict]) -> dict:
    """Les chiffres de la mesure, sur les sociétés mesurées."""
    faites = [mesures[e["siren"]] for e in echantillon if e["siren"] in mesures]
    trouvees = [m for m in faites if m.get("etat") == "fait"]
    lus = [c for m in trouvees for c in m["comptes"]["lus"] if "erreur" not in c]
    textes = [c for c in lus if "trouve" in c]  # texte lu, y compris par OCR
    actes_lus = sum(m["actes"]["lus"] for m in trouvees)
    actes_tous = sum(m["actes"]["publics"] + m["actes"]["confidentiels"] for m in trouvees)
    comptes_tous = sum(m["comptes"]["publics"] + m["comptes"]["confidentiels"] for m in trouvees)
    n = len(trouvees)

    def soc(cond) -> str:
        return _pct(sum(1 for m in trouvees if cond(m)), n)

    def cpt(cle: str) -> int:
        return sum(1 for c in textes if c["trouve"].get(cle))

    return {
        "echantillon": len(echantillon), "mesurees": len(faites), "trouvees": n,
        "introuvables": sum(m.get("etat") == "inconnu" for m in faites),
        "erreurs": sum(m.get("etat") in ("erreur", "quota") for m in faites),
        "requetes": sum(m.get("requetes") or 0 for m in faites),
        "societes": {
            "associe unique déclaré": soc(lambda m: m.get("associe_unique")),
            "associé unique et seul dirigeant (propriétaire connu sans PDF)": soc(lambda m: m.get("associe_unique_dirigeant")),
            "au moins une société parmi les dirigeants (hors commissaires aux comptes)":
                soc(lambda m: m["dirigeants"]["societes"] > 0),
            "au moins des comptes publics": soc(lambda m: m["comptes"]["publics"] > 0),
            "au moins des comptes confidentiels": soc(lambda m: m["comptes"]["confidentiels"] > 0),
            "aucun compte public mais des confidentiels": soc(lambda m: not m["comptes"]["publics"] and m["comptes"]["confidentiels"]),
            "comptes consolidés publics": soc(lambda m: m["comptes"]["consolides_publics"] > 0),
            "société mère nommée dans les comptes": soc(lambda m: bool(meres(m))),
            "société mère nommée avec son SIREN": soc(lambda m: any(r.get("siren") for r in meres(m))),
            "détenteur connu : associé unique seul dirigeant, ou mère nommée":
                soc(lambda m: m.get("associe_unique_dirigeant") or bool(meres(m))),
            "un apport de titres trouvé dans les actes": soc(lambda m: m["actes"]["avec_apport"] > 0),
        },
        "documents": {
            "actes confidentiels": _pct(sum(m["actes"]["confidentiels"] for m in trouvees), actes_tous),
            "actes lus scannés": _pct(sum(m["actes"]["scannes"] for m in trouvees), actes_lus),
            "comptes confidentiels": _pct(sum(m["comptes"]["confidentiels"] for m in trouvees), comptes_tous),
            "comptes lus scannés": _pct(sum(1 for c in lus if c.get("scanne")), len(lus)),
            "actes lus par OCR (au moins une page)": _pct(sum(m["actes"].get("ocr", 0) for m in trouvees), actes_lus),
            "comptes lus par OCR (au moins une page)": _pct(sum(1 for c in lus if c.get("ocr")), len(lus)),
            "comptes lus : société mère nommée (règle)": _pct(sum(1 for c in textes if c.get("meres")), len(textes)),
            "comptes lus : mot « consolidation » ou « société mère » (indice large)": _pct(cpt("consolidante"), len(textes)),
            "comptes lus coupés (trop de pages)": _pct(sum(1 for c in textes if c.get("tronque")), len(textes)),
            "comptes lus : filiales et participations": _pct(cpt("filiales"), len(textes)),
            "comptes lus : dispense de consolidation": _pct(cpt("dispense"), len(textes)),
            "comptes lus : demande de confidentialité": _pct(cpt("confidentialite"), len(textes)),
        },
    }


ETATS = {"fait": "mesurée", "inconnu": "introuvable au registre", "erreur": "erreur du registre",
         "quota": "interrompue (quota INPI)"}


GENRES_MERE = {"consolidante": "consolide ses comptes", "integration_fiscale": "intégration fiscale, 95 % au moins",
               "capital": "détient le capital"}


def _mere(r: dict) -> str:
    quoi = GENRES_MERE.get(r.get("genre"), r.get("genre"))
    if r.get("genre") == "capital" and r.get("part_min") is not None:
        quoi = f"détient {r['part_min']:g} %"
    if r.get("ensemble"):
        quoi += f", ensemble le plus {r['ensemble']}"
    return f"{r['nom']} ({r['siren'] or 'SIREN non écrit'} ; {quoi})"


def _comptes_lus(m: dict) -> str:
    morceaux = []
    for c in m["comptes"]["lus"]:
        genre = TYPES.get(c.get("type") or "", "comptes")
        quand = (c.get("date_cloture") or "")[:4]
        if "erreur" in c:
            morceaux.append(f"{genre} {quand} : erreur")
        elif "trouve" not in c:
            ocr = f", {c['ocr']} p. lues par OCR" if c.get("ocr") else ""
            morceaux.append(f"{genre} {quand} : scannés ({c['pages']} p.{ocr})")
        else:
            t = c["trouve"]
            vu = [k for k, lib in (("consolidante", "consolidante"), ("filiales", "filiales"),
                                   ("dispense", "dispense"), ("confidentialite", "confidentialité")) if t.get(k)]
            mere = "; ".join(_mere(r) for r in c.get("meres") or [])
            ocr = f", {c['ocr']} p. par OCR" if c.get("ocr") else ""
            morceaux.append(f"{genre} {quand} ({c['pages']} p.{ocr}{', coupés' if c.get('tronque') else ''}) : "
                            + (f"**mère : {mere}**" if mere else ", ".join(vu) or "rien de cherché"))
    return " · ".join(morceaux) or "aucun lu"


def rapport(echantillon: list[dict], mesures: dict[str, dict], date: str) -> str:
    """Rapport en Markdown : la synthèse, puis une ligne par société."""
    s = synthese(echantillon, mesures)
    lignes = [
        f"# Mesure du {date} : ce que le registre permet de savoir sur la détention",
        "",
        f"Échantillon : {s['echantillon']} sociétés (`config/mesure.yaml`). Mesurées : {s['mesurees']}, "
        f"trouvées au registre : {s['trouvees']}, introuvables : {s['introuvables']}, erreurs : {s['erreurs']}. "
        f"Requêtes envoyées à l'INPI : {s['requetes']}.",
        "",
        "Règles fixes, aucune IA. Seuls des nombres, des SIREN et des noms de sociétés sont gardés. "
        "Une « mère » est une société que les comptes désignent comme consolidante, tête d'intégration "
        "fiscale ou détentrice du capital ; son SIREN est celui écrit à côté, quand il y en a un.",
        "",
        "## Par société mesurée (sur les sociétés trouvées)",
        "",
        "| Constat | Sociétés |", "|---|---|",
        *[f"| {k} | {v} |" for k, v in s["societes"].items()],
        "",
        "## Documents",
        "",
        "| Constat | Nombre |", "|---|---|",
        *[f"| {k} | {v} |" for k, v in s["documents"].items()],
        "",
        "## Détail",
        "",
        "| Groupe | Société | SIREN | État | Forme | Dirigeants (pers./soc., hors CAC) | Actes publics / confid. / lus / scannés / par OCR / apport | Comptes publics / confid. | Comptes lus | Requêtes |",
        "|---|---|---|---|---|---|---|---|---|---|",
    ]
    for e in echantillon:
        m = mesures.get(e["siren"])
        if not m:
            lignes.append(f"| {e.get('groupe', '')} | {e['nom']} | {e['siren']} | pas encore mesurée | | | | | | |")
            continue
        if m.get("etat") != "fait":
            lignes.append(f"| {e.get('groupe', '')} | {e['nom']} | {e['siren']} | {ETATS.get(m['etat'], m['etat'])} | | | | | | {m.get('requetes') or ''} |")
            continue
        a, c, d = m["actes"], m["comptes"], m["dirigeants"]
        lignes.append(
            f"| {e.get('groupe', '')} | {e['nom']} | {e['siren']} | mesurée | {m.get('forme_juridique') or ''} "
            f"| {d['personnes']} / {d['societes']} "
            f"| {a['publics']} / {a['confidentiels']} / {a['lus']} / {a['scannes']} / {a.get('ocr', 0)} / {a['avec_apport']} "
            f"| {c['publics']} / {c['confidentiels']} | {_comptes_lus(m)} | {m.get('requetes') or ''} |")
    return "\n".join(lignes) + "\n"
