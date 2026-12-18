"""Registre national des entreprises : de la réponse de l'API au modèle.

Deux étapes, sans accès au réseau :

1. `resumer` garde de la fiche et de la liste des documents ce qui sera
   affiché, et rien d'autre. Jamais de date de naissance, d'adresse, de
   commune ni de nationalité : seuls le nom, le premier prénom et le rôle des
   dirigeants sont conservés. La date de naissance (mois et année) sert
   seulement, en mémoire, à calculer une empreinte qui reconnaît la même
   personne d'une société à l'autre ; elle n'est pas gardée.
2. `vers_modele` transforme ce résumé en entités, liens et faits.

Un seul lien de détention est déduit du registre : quand la société déclare
un associé unique qui est aussi son dirigeant, et qu'elle n'a qu'un seul
dirigeant, celui-ci détient 100 % du capital. Tout le reste est rapporté
comme des faits, tel que le registre le dit.
"""

from __future__ import annotations

import hashlib
import re
from datetime import datetime

from ..modele import Entite, Fait, Lien, Source
from ..normalisation import nettoyer, normaliser, slug

SOURCE_ID = "inpi"

TYPES_BILAN = {"C": "comptes sociaux", "K": "comptes consolidés", "S": "comptes simplifiés"}


# --- 1. résumé ---------------------------------------------------------------

def _date(valeur) -> str | None:
    """« 2026-09-24T19:41:56+02:00 » → « 2026-09-24 » ; None si illisible."""
    if not isinstance(valeur, str) or len(valeur) < 10:
        return None
    try:
        return datetime.fromisoformat(valeur[:10]).date().isoformat()
    except ValueError:
        return None


def _casse(mot: str) -> str:
    """« PAUL-ANTOINE » → « Paul-Antoine » ; un mot déjà en casse mixte ne change pas."""
    if mot != mot.upper():
        return mot
    return re.sub(r"[^\W\d_]+", lambda m: m.group(0).capitalize(), mot.lower())


def _empreinte_personne(nom: str, prenoms: list[str], naissance: str | None) -> str:
    cle = "|".join([normaliser(nom), normaliser(" ".join(prenoms)), (naissance or "")[:7]])
    return hashlib.sha256(cle.encode()).hexdigest()[:10]


def _dirigeant(p: dict) -> dict | None:
    if p.get("actif") is False:
        return None
    sortie = {
        "role": str(p.get("roleEntreprise") or ""),
        "role_autre": p.get("autreRoleEntreprise") or None,
        "second_role": str(p["secondRoleEntreprise"]) if p.get("secondRoleEntreprise") else None,
    }
    if p.get("typeDePersonne") == "INDIVIDU":
        d = (p.get("individu") or {}).get("descriptionPersonne") or {}
        nom = nettoyer(d.get("nomUsage") or d.get("nom") or "")
        prenoms = [nettoyer(x) for x in (d.get("prenoms") or []) if x]
        if not nom:
            return None
        return {**sortie, "type": "personne", "nom": _casse(nom),
                "prenom": _casse(prenoms[0]) if prenoms else None,
                "empreinte": _empreinte_personne(nom, prenoms, d.get("dateDeNaissance"))}
    if p.get("typeDePersonne") == "ENTREPRISE":
        e = p.get("entreprise") or {}
        if not e.get("denomination"):
            return None
        siren = re.sub(r"\D", "", str(e.get("siren") or "")) or None
        return {**sortie, "type": "societe", "nom": nettoyer(e["denomination"]),
                "siren": siren if siren and len(siren) == 9 else None}
    return None


def _exclue(texte: str, motifs: list[str]) -> bool:
    t = normaliser(texte)
    return any(m in t for m in motifs)


def resumer(siren: str, fiche: dict, documents: dict | None, reglages: dict) -> dict:
    """Ce qui est gardé d'une consultation du registre."""
    contenu = ((fiche or {}).get("formality") or {}).get("content") or {}
    pm = contenu.get("personneMorale") or {}
    identite = pm.get("identite") or {}
    entreprise = identite.get("entreprise") or {}
    description = identite.get("description") or {}

    dirigeants = [d for p in (pm.get("composition") or {}).get("pouvoirs") or []
                  if (d := _dirigeant(p))]

    motifs = [normaliser(m) for m in reglages.get("observations_exclues", [])]
    observations, exclues = [], 0
    for o in (pm.get("observations") or {}).get("rcs") or []:
        texte = nettoyer(o.get("texte") or "")
        date = _date(o.get("dateAjout")) or _date(o.get("dateGreffe"))
        if not texte or o.get("etatObs") not in (None, "Ajout"):
            continue
        if _exclue(texte, motifs):
            exclues += 1
            continue
        if date:  # une observation sans date n'est pas datable : non affichée
            observations.append({"date": date, "texte": texte})

    actes, vus = [], set()
    for a in (documents or {}).get("actes") or []:
        if a.get("deleted") or a.get("confidentiality") not in (None, "Public"):
            continue
        types = [{"type": nettoyer(t.get("typeActe") or ""), "decision": nettoyer(t.get("decision") or "") or None}
                 for t in a.get("typeRdd") or [] if t.get("typeActe")]
        date = _date(a.get("dateDepot"))
        cle = (date, tuple((t["type"], t["decision"]) for t in types))
        if not date or cle in vus:  # même dépôt enregistré plusieurs fois
            continue
        vus.add(cle)
        actes.append({"id": a.get("id"), "date_depot": date, "types": types})

    bilans = []
    for b in (documents or {}).get("bilans") or []:
        if b.get("deleted") or b.get("confidentiality") not in (None, "Public"):
            continue
        if not _date(b.get("dateCloture")):
            continue
        bilans.append({"id": b.get("id"), "date_cloture": _date(b["dateCloture"]),
                       "date_depot": _date(b.get("dateDepot")), "type": b.get("typeBilan")})

    capital = description.get("montantCapital")
    return {
        "siren": siren,
        "denomination": nettoyer(entreprise.get("denomination") or "") or None,
        "forme_juridique": str(entreprise.get("formeJuridique") or (fiche or {}).get("formality", {}).get("formeJuridique") or "") or None,
        "capital": float(capital) if isinstance(capital, (int, float)) else None,
        "devise": description.get("deviseCapital"),
        "associe_unique": description.get("indicateurAssocieUnique"),
        "associe_unique_dirigeant": description.get("indicateurAssocieUniqueDirigeant"),
        "mis_a_jour": _date((fiche or {}).get("updatedAt")),
        "dirigeants": dirigeants,
        "observations": sorted(observations, key=lambda o: o["date"], reverse=True),
        "observations_exclues": exclues,
        "actes": sorted(actes, key=lambda a: a["date_depot"], reverse=True),
        "bilans": sorted(bilans, key=lambda b: (b["date_cloture"], b["type"] or ""), reverse=True),
    }


# --- 2. modèle ---------------------------------------------------------------

def id_societe(siren: str) -> str:
    return f"organisation:siren-{siren}"  # même forme que l'import Sirene


def id_personne(d: dict) -> str:
    nom = " ".join(x for x in (d.get("prenom"), d["nom"]) if x)
    return f"personne:rne-{slug(nom)}-{d['empreinte']}"


def nom_personne(d: dict) -> str:
    return " ".join(x for x in (d.get("prenom"), d["nom"]) if x)


def libelle_role(d: dict, roles: dict) -> str:
    r = roles.get(d.get("role") or "")
    if r:
        libelle = r["libelle"]
    elif d.get("role_autre"):
        libelle = f"{d['role_autre'].lower()} (code {d['role']})"
    else:
        libelle = f"rôle de code {d.get('role') or '?'}"
    second = roles.get(d.get("second_role") or "")
    if second:
        libelle += f" et {second['libelle'].lower()}"
    return libelle


def _ordre_role(d: dict, roles: dict) -> tuple:
    return (0 if d.get("role") in roles else 1, d.get("role") or "", d["nom"])


def construire_source(reglages: dict, date_donnees: str, date_consultation: str) -> Source:
    s = reglages["source"]
    return Source(id=SOURCE_ID, nom=s["nom"], producteur=s["producteur"], url=s["url"],
                  licence=s["licence"], licence_url=s["licence_url"], attribution=s["attribution"],
                  date_donnees=date_donnees, date_consultation=date_consultation,
                  version="consultation à la demande", url_telechargement=s["url_telechargement"],
                  note=s.get("note"))


def vers_modele(resume: dict, reglages: dict) -> dict:
    """Entités, liens et faits tirés d'un résumé. Entités : à fusionner avec
    celles de la base (mêmes identifiants `organisation:siren-…`)."""
    roles = reglages.get("roles") or {}
    siren = resume["siren"]
    societe = id_societe(siren)
    date = resume.get("mis_a_jour") or resume["consulte_le"][:10]
    url = reglages["url_fiche"].format(siren=siren)
    nom_societe = resume.get("denomination") or f"SIREN {siren}"

    entites: list[Entite] = [Entite(
        id=societe, nom=nom_societe, genre="organisation",
        identifiants={"siren": siren}, sources=[SOURCE_ID],
        attributs={SOURCE_ID: {k: resume.get(k) for k in (
            "capital", "devise", "associe_unique", "associe_unique_dirigeant", "mis_a_jour")}},
    )]
    liens: list[Lien] = []
    faits: list[Fait] = []

    dirigeants = sorted(resume.get("dirigeants") or [], key=lambda d: _ordre_role(d, roles))
    refs = []
    for d in dirigeants:
        if d["type"] == "personne":
            eid, nom = id_personne(d), nom_personne(d)
            entites.append(Entite(id=eid, nom=nom, genre="personne", sources=[SOURCE_ID]))
        elif d.get("siren"):
            eid, nom = id_societe(d["siren"]), d["nom"]
            entites.append(Entite(id=eid, nom=nom, genre="organisation",
                                  identifiants={"siren": d["siren"]}, sources=[SOURCE_ID]))
        else:
            eid, nom = None, d["nom"]
        d["_id"], d["_nom"] = eid, nom
        if eid:
            refs.append({"libelle": nom, "entites": [eid]})
            faits.append(Fait(
                id=f"{SOURCE_ID}:{siren}:role:{eid}", entite=eid, theme="juridique",
                nature="rne_role", date=date, source=SOURCE_ID, url=url,
                texte=f"{libelle_role(d, roles)[:1].upper()}{libelle_role(d, roles)[1:]} "
                      f"de {nom_societe} (SIREN {siren}), selon le registre.",
                references=[{"libelle": nom_societe, "entites": [societe]}]))

    if dirigeants:
        texte = "Dirigeants déclarés au registre : " + " ; ".join(
            f"{d['_nom']} ({libelle_role(d, roles)})" for d in dirigeants) + "."
        faits.append(Fait(id=f"{SOURCE_ID}:{siren}:dirigeants", entite=societe, theme="juridique",
                          nature="rne_dirigeants", date=date, texte=texte, source=SOURCE_ID,
                          references=refs, url=url))

    # détention : associé unique qui est aussi le seul dirigeant
    seul = dirigeants[0] if len(dirigeants) == 1 else None
    if resume.get("associe_unique") and resume.get("associe_unique_dirigeant") and seul and seul["_id"]:
        liens.append(Lien(
            id=f"{SOURCE_ID}:{siren}:associe-unique", de=seul["_id"], vers=societe,
            nature="capital", part_min=100.0, part_max=100.0,
            qualificatif="associé unique et seul dirigeant déclaré", valeur_brute="", date=date, source=SOURCE_ID,
            ids_source=[siren]))
    elif resume.get("associe_unique"):
        precision = (" Il est l'un des dirigeants déclarés, sans que le registre précise lequel."
                     if resume.get("associe_unique_dirigeant") else
                     " Le registre ne le nomme pas.")
        faits.append(Fait(id=f"{SOURCE_ID}:{siren}:associe-unique", entite=societe, theme="capital",
                          nature="rne_associe_unique", date=date, source=SOURCE_ID, url=url,
                          texte="La société déclare un associé unique, qui détient donc tout "
                                "son capital." + precision))

    for i, o in enumerate(resume.get("observations") or []):
        faits.append(Fait(id=f"{SOURCE_ID}:{siren}:observation:{i}", entite=societe,
                          theme="juridique", nature="rne_observation", date=o["date"],
                          texte=f"Mention du greffe : {o['texte']}", source=SOURCE_ID, url=url))

    for a in resume.get("actes") or []:
        parties = []
        for t in a["types"]:
            parties.append(t["type"] + (f" ({t['decision'][:1].lower()}{t['decision'][1:]})"
                                        if t.get("decision") else ""))
        faits.append(Fait(id=f"{SOURCE_ID}:{siren}:acte:{a['id']}", entite=societe,
                          theme="juridique", nature="rne_acte", date=a["date_depot"],
                          texte="Acte déposé au greffe : " + " ; ".join(parties or ["type non précisé"]) + ".",
                          source=SOURCE_ID, url=url))

    for b in resume.get("bilans") or []:
        genre = TYPES_BILAN.get(b.get("type") or "", "comptes annuels")
        faits.append(Fait(id=f"{SOURCE_ID}:{siren}:bilan:{b['id']}", entite=societe,
                          theme="juridique", nature="rne_comptes",
                          date=b.get("date_depot") or b["date_cloture"],
                          texte=f"Comptes de l'exercice clos le "
                                f"{'/'.join(reversed(b['date_cloture'].split('-')))} déposés ({genre}).",
                          source=SOURCE_ID, url=url))

    return {"entites": entites, "liens": liens, "faits": faits}
