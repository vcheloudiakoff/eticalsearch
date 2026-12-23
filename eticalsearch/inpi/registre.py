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

# mentions du greffe qui parlent de capital ou de détention : rangées avec
# « Propriété et capital » plutôt qu'avec la vie juridique
MENTION_CAPITAL = re.compile(r"\b(apport|cession|fusion|scission|absorption|transmission universelle"
                             r"|augmentation (du |de )?capital|reduction (du |de )?capital)")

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

    # documents non publics : comptés (ce qu'on ne peut pas lire), jamais lus
    confidentiels = {"actes": 0, "bilans": 0}
    actes, vus = [], set()
    for a in (documents or {}).get("actes") or []:
        if a.get("deleted"):
            continue
        if a.get("confidentiality") not in (None, "Public"):
            confidentiels["actes"] += 1
            continue
        types = [{"type": nettoyer(t.get("typeActe") or ""), "decision": nettoyer(t.get("decision") or "") or None}
                 for t in a.get("typeRdd") or [] if t.get("typeActe")]
        if not types and a.get("libelle"):  # dépôts du guichet unique (depuis 2023)
            types = [{"type": nettoyer(a["libelle"]), "decision": None}]
        date = _date(a.get("dateDepot"))
        cle = (date, tuple((t["type"], t["decision"]) for t in types)) if types else a.get("id")
        if not date or cle in vus:  # même dépôt enregistré plusieurs fois
            continue
        vus.add(cle)
        actes.append({"id": a.get("id"), "date_depot": date, "types": types})

    bilans = []
    for b in (documents or {}).get("bilans") or []:
        if b.get("deleted"):
            continue
        if b.get("confidentiality") not in (None, "Public"):
            confidentiels["bilans"] += 1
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
        "confidentiels": confidentiels,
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


def vers_modele(resume: dict, reglages: dict, etrangeres: dict[str, str] | None = None) -> dict:
    """Entités, liens et faits tirés d'un résumé. Entités : à fusionner avec
    celles de la base (mêmes identifiants `organisation:siren-…`).

    `etrangeres` : forme de comparaison du nom (`comptes.cle_societe`) →
    identifiant de l'élément Wikidata importé pour ce nom
    (`attributs.wikidata.mere_etrangere_de`, imports/wikidata.py). Une société
    sans SIREN (dirigeante, ou mère de droit étranger nommée dans les comptes)
    y est cherchée par son nom exact : la chaîne continue alors par Wikidata."""
    from .comptes import cle_societe
    roles = reglages.get("roles") or {}
    etrangeres = etrangeres or {}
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
            # sans SIREN : société non immatriculée en France (souvent de droit
            # étranger) ; son élément Wikidata, s'il a été importé pour ce nom
            eid, nom = etrangeres.get(cle_societe(d["nom"])), d["nom"]
            d["_wikidata"] = eid is not None
        d["_id"], d["_nom"] = eid, nom
        if eid:
            refs.append({"libelle": nom, "entites": [eid]})
            faits.append(Fait(
                id=f"{SOURCE_ID}:{siren}:role:{eid}", entite=eid, theme="juridique",
                nature="rne_role", date=date, source=SOURCE_ID, url=url,
                texte=f"{libelle_role(d, roles)[:1].upper()}{libelle_role(d, roles)[1:]} "
                      f"de {nom_societe} (SIREN {siren}), selon le registre.",
                references=[{"libelle": nom_societe, "entites": [societe]}]))

    controle = [d for d in dirigeants if (roles.get(d.get("role") or "") or {}).get("controle")]
    direction = [d for d in dirigeants if d not in controle]
    if dirigeants:
        parties = []
        if direction:
            parties.append("Dirigeants déclarés au registre : " + " ; ".join(
                f"{d['_nom']} ({libelle_role(d, roles)})" for d in direction) + ".")
        if controle:
            parties.append("Contrôle des comptes : " + " ; ".join(
                f"{d['_nom']} ({libelle_role(d, roles).lower()})" for d in controle) + ".")
        texte = " ".join(parties)
        faits.append(Fait(id=f"{SOURCE_ID}:{siren}:dirigeants", entite=societe, theme="juridique",
                          nature="rne_dirigeants", date=date, texte=texte, source=SOURCE_ID,
                          references=refs, url=url))

    # détention : associé unique qui est aussi le seul dirigeant
    seul = direction[0] if len(direction) == 1 else None
    if resume.get("associe_unique") and resume.get("associe_unique_dirigeant") and seul and seul["_id"]:
        liens.append(Lien(
            id=f"{SOURCE_ID}:{siren}:associe-unique", de=seul["_id"], vers=societe,
            nature="capital", part_min=100.0, part_max=100.0,
            qualificatif="associé unique et seul dirigeant déclaré", valeur_brute="", date=date, source=SOURCE_ID,
            ids_source=[siren], remarque=(
                "Société sans SIREN, rattachée à son élément Wikidata par son nom exact ; "
                "ses détenteurs viennent de Wikidata." if seul.get("_wikidata") else None)))
    elif resume.get("associe_unique"):
        precision = (" Il est l'un des dirigeants déclarés, sans que le registre précise lequel."
                     if resume.get("associe_unique_dirigeant") else
                     " Le registre ne le nomme pas.")
        faits.append(Fait(id=f"{SOURCE_ID}:{siren}:associe-unique", entite=societe, theme="capital",
                          nature="rne_associe_unique", date=date, source=SOURCE_ID, url=url,
                          texte="La société déclare un associé unique, qui détient donc tout "
                                "son capital." + precision))

    for i, o in enumerate(resume.get("observations") or []):
        theme = "capital" if MENTION_CAPITAL.search(normaliser(o["texte"])) else "juridique"
        faits.append(Fait(id=f"{SOURCE_ID}:{siren}:observation:{i}", entite=societe,
                          theme=theme, nature="rne_observation", date=o["date"],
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

    m = apports_vers_modele(resume, societe, nom_societe, url)
    mm = meres_vers_modele(resume, societe, nom_societe, url, etrangeres)
    return {"entites": entites + m["entites"] + mm["entites"], "liens": liens + m["liens"] + mm["liens"],
            "faits": faits + m["faits"] + mm["faits"]}


# --- société mère nommée dans les comptes déposés ----------------------------------

def meres_vers_modele(resume: dict, societe: str, nom_societe: str, url: str,
                      etrangeres: dict[str, str] | None = None) -> dict:
    """Société mère nommée dans les derniers comptes lus (règle
    eticalsearch/inpi/comptes.py). Fait toujours ; lien seulement si l'on sait
    de quelle société il s'agit (SIREN écrit, nom exact unique dans la base,
    ou, pour une société de droit étranger, élément Wikidata importé pour ce
    nom exact : `etrangeres`, voir vers_modele)."""
    from . import comptes, pistes
    etrangeres = etrangeres or {}
    siren = resume["siren"]
    entites, liens, faits = [], [], []
    for m in pistes.meres_lues(resume):
        nom = m["nom"].upper()
        cible = m.get("siren") or m.get("siren_nom")
        wd = None if cible or not comptes.etrangere(m["nom"]) else etrangeres.get(comptes.cle_societe(m["nom"]))
        quand = _jj_mm_aaaa(m["date_cloture"]) if m.get("date_cloture") else None
        ou = f"comptes de l'exercice clos le {quand}" if quand else "derniers comptes"
        qui = f"{nom} (SIREN {cible})" if cible else nom
        if m["genre"] == "integration_fiscale":
            dit = (f"fait partie du groupe d'intégration fiscale dont la tête est {qui}, "
                   "régime qui suppose une détention d'au moins 95 %")
        elif m["genre"] == "capital":
            dit = f"a son capital détenu à {m['part_min']:g} % par {qui}".replace(".", ",")
        else:
            dit = f"est incluse dans les comptes consolidés de {qui}"
            if m.get("ensemble"):
                dit += f" (ensemble le plus {m['ensemble']})"
        texte = f"Selon ses {ou}, lus automatiquement (page {m['page']}), {nom_societe} {dit}."
        if m.get("siren_nom") and not m.get("siren"):
            texte += " Le SIREN n'est pas écrit dans les comptes : il est retrouvé par le nom exact dans la base."
        elif wd:
            texte += (" D'après sa forme juridique, cette société est de droit étranger : le registre "
                      "français s'arrête là, la suite de la chaîne vient de Wikidata (élément retrouvé "
                      "par son nom exact).")
        elif not cible and comptes.etrangere(m["nom"]):
            texte += (" D'après sa forme juridique, cette société est de droit étranger : "
                      "le registre français ne permet pas de remonter au-dessus.")
        elif not cible:
            texte += " Aucune société de la base ne porte exactement ce nom : la chaîne s'arrête ici."
        cle = cible or re.sub(r"\W+", "-", m["nom"])
        cible_id = id_societe(cible) if cible else wd
        faits.append(Fait(id=f"{SOURCE_ID}:{siren}:mere:{m['genre']}:{cle}", entite=societe, theme="capital",
                          nature="rne_comptes_mere", date=m.get("date_cloture") or resume.get("consulte_le", "")[:10],
                          texte=texte, source=SOURCE_ID, url=url,
                          references=[{"libelle": nom, "entites": [cible_id]}] if cible_id else []))
        if not cible_id or cible == siren:
            continue
        if cible:  # l'élément Wikidata est déjà dans la base (import)
            entites.append(Entite(id=cible_id, nom=nom, genre="organisation",
                                  identifiants={"siren": cible}, sources=[SOURCE_ID]))
        if wd:
            remarque = ("Société de droit étranger, rattachée à son élément Wikidata par son nom exact ; "
                        "ses détenteurs viennent de Wikidata.")
        elif not m.get("siren"):
            remarque = "SIREN retrouvé par le nom exact dans la base, non écrit dans les comptes."
        else:
            remarque = None
        base = dict(id=f"{SOURCE_ID}:{siren}:mere:{m['genre']}:{cible or wd}", de=cible_id, vers=societe,
                    date=m.get("date_cloture") or "", source=SOURCE_ID, remarque=remarque)
        if m["genre"] == "integration_fiscale":
            liens.append(Lien(**base, nature="capital", part_min=95.0, part_max=100.0, qualificatif="au moins",
                              valeur_brute=f"tête du groupe d'intégration fiscale ({ou}, lus automatiquement)"))
        elif m["genre"] == "capital":
            liens.append(Lien(**base, nature="capital", part_min=m["part_min"], part_max=m["part_min"],
                              qualificatif="égal à",
                              valeur_brute=f"capital détenu à {m['part_min']:g} % ({ou}, lus automatiquement)"))
        else:
            liens.append(Lien(**base, nature="controle", part_min=None, part_max=None,
                              qualificatif="consolide ses comptes",
                              valeur_brute=f"incluse dans ses comptes consolidés ({ou}, lus automatiquement)"))
    return {"entites": entites, "liens": liens, "faits": faits}


# --- apports lus dans les actes ---------------------------------------------------

def _n(x: int) -> str:
    return f"{x:,}".replace(",", "\u202f")


def _pct(x: float) -> str:
    return f"{x:.1f}".rstrip("0").rstrip(".").replace(".", ",") + " %"


def _jj_mm_aaaa(iso: str) -> str:
    return "/".join(reversed(iso.split("-")))


def apports_vers_modele(resume: dict, societe: str, nom_societe: str, url: str) -> dict:
    """Apports de titres lus dans les actes de la société : elle a reçu des
    titres d'une autre société. Lien « au moins » : rien ne dit qu'elle n'en
    détenait pas déjà, ni qu'elle ne les a pas cédés depuis."""
    siren = resume["siren"]
    par_cible: dict[str, list[dict]] = {}
    for lecture in resume.get("lectures") or []:
        for c in lecture.get("constats") or []:
            if c.get("regle") == "apport_titres" and c["siren"] != siren:
                par_cible.setdefault(c["siren"], []).append({**c, "_lecture": lecture})
    entites, liens, faits = [], [], []
    for cible, constats in sorted(par_cible.items()):
        # opérations : même nombre (en chiffres), dates compatibles
        operations: list[dict] = []
        for c in sorted(constats, key=lambda c: (c["date_operation"] is None, c["_lecture"]["date_depot"])):
            op = next((o for o in operations if o["nombre"] == c["nombre"] and (
                not o["date"] or not c["date_operation"] or o["date"] == c["date_operation"])), None)
            if op is None:
                op = {"nombre": c["nombre"], "date": c["date_operation"], "ecarts": [], "actes": []}
                operations.append(op)
            op["date"] = op["date"] or c["date_operation"]
            l = c["_lecture"]
            op["actes"].append(f"{(l['types'] or ['acte'])[0]}, acte déposé le "
                               f"{_jj_mm_aaaa(l['date_depot'])}, page {c['page']}")
            if c.get("nombre_lettres") is not None and c["nombre_lettres"] != c["nombre"]:
                op["ecarts"].append(f"« {c['lettres']} ({_n(c['nombre'])}) » "
                                    f"({(l['types'] or ['acte'])[0]}, acte déposé le "
                                    f"{_jj_mm_aaaa(l['date_depot'])}, page {c['page']})")
                op["bas"] = min(op.get("bas", c["nombre"]), c["nombre_lettres"], c["nombre"])
        totaux = [c["total"] for c in constats if c.get("total")]
        total = totaux[0] if totaux else None
        titres = constats[0]["titres"]
        nom_cible = constats[0]["nom"]
        cible_id = id_societe(cible)
        entites.append(Entite(id=cible_id, nom=nom_cible, genre="organisation",
                              identifiants={"siren": cible}, sources=[SOURCE_ID]))
        date = max(c["_lecture"]["date_depot"] for c in constats)

        phrases = []
        for o in operations:
            p = f"apport de {_n(o['nombre'])} {titres}" + (f" le {o['date']}" if o["date"] else "")
            p += f" ({' ; '.join(dict.fromkeys(o['actes']))})"
            phrases.append(p)
        texte = (f"Selon les actes déposés par {nom_societe}, lus automatiquement, la société a "
                 f"reçu des {titres} de {nom_cible} (SIREN {cible}) : " + " ; ".join(phrases) + ".")
        for o in operations:
            for e in o["ecarts"]:
                texte += f" Nombre en lettres et en chiffres différents : {e}."
        # borne basse sûre : le plus grand apport, pris à sa valeur la plus basse
        bas = max(o.get("bas", o["nombre"]) for o in operations)
        if total:
            texte += f" {nom_cible} compte {_n(total)} {titres}."
            if len(operations) > 1:
                somme = sum(o.get("bas", o["nombre"]) for o in operations)
                texte += (f" Si aucun de ces titres n'a été cédé depuis, {nom_societe} en "
                          f"détiendrait au moins {_n(somme)}, soit {_pct(100 * somme / total)}.")
        faits.append(Fait(id=f"{SOURCE_ID}:{siren}:apports:{cible}", entite=societe, theme="capital",
                          nature="rne_apport", date=date, texte=texte, source=SOURCE_ID, url=url,
                          references=[{"libelle": nom_cible, "entites": [cible_id]}]))
        faits.append(Fait(id=f"{SOURCE_ID}:{siren}:apports-recus:{cible}", entite=cible_id,
                          theme="capital", nature="rne_apport", date=date, texte=texte,
                          source=SOURCE_ID, url=url,
                          references=[{"libelle": nom_societe, "entites": [societe]}]))
        ecarts = [e for o in operations for e in o["ecarts"]]
        remarque = ("Les actes ne concordent pas : nombre en lettres et en chiffres différents, "
                    + " ; ".join(ecarts) + ". La plus basse des deux valeurs sert au calcul."
                    if ecarts else None)
        if total and bas <= total:
            part = round(100 * bas / total, 2)
            somme = sum(o.get("bas", o["nombre"]) for o in operations)
            possible = round(100 * somme / total, 2) if len(operations) > 1 and somme <= total else None
            liens.append(Lien(
                id=f"{SOURCE_ID}:{siren}:apport:{cible}", de=societe, vers=cible_id, nature="capital",
                part_min=part, part_max=100.0, qualificatif="au moins",
                valeur_brute=f"{_n(bas)} {titres} sur {_n(total)}, reçues par apport (actes lus automatiquement)",
                date=date, source=SOURCE_ID, ids_source=list(dict.fromkeys(c["_lecture"]["acte"] for c in constats)),
                part_possible=possible, remarque=remarque,
                ))
        else:
            liens.append(Lien(
                id=f"{SOURCE_ID}:{siren}:apport:{cible}", de=societe, vers=cible_id,
                nature="participation", part_min=None, part_max=None,
                qualificatif=f"au moins {_n(bas)} {titres}",
                valeur_brute="nombre total de titres inconnu (actes lus automatiquement)",
                date=date, source=SOURCE_ID, ids_source=list(dict.fromkeys(c["_lecture"]["acte"] for c in constats)),
                remarque=remarque))
    return {"entites": entites, "liens": liens, "faits": faits}
