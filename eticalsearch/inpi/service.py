"""Consultation du registre à la demande, mémoire partagée sur le serveur.

Quand quelqu'un ouvre la fiche d'une société, l'interface demande sa
consultation (`demander`). Une file unique, traitée par un fil d'exécution
en arrière-plan, interroge le registre au rythme permis par le limiteur du
client. Le résultat (le résumé, sans données personnelles superflues) est
gardé dans l'index `registre`, que les imports ne touchent pas : la personne
suivante le voit tout de suite, sans nouvel appel à l'INPI.

Rien de ce que tape ou ouvre une personne n'est enregistré : l'index ne
contient que le SIREN, l'état et le résumé du registre.
"""

from __future__ import annotations

import logging
import threading
from collections import OrderedDict, deque
from datetime import datetime, timedelta, timezone

from elasticsearch import Elasticsearch, NotFoundError, helpers

from . import actes, pistes, registre
from .client import Client, ErreurRegistre, QuotaDepasse

journal = logging.getLogger("eticalsearch.inpi")

MAPPING = {
    "dynamic": "strict",
    "properties": {
        "siren": {"type": "keyword"},
        "etat": {"type": "keyword"},          # fait | inconnu | erreur
        "consulte_le": {"type": "date"},
        "erreur": {"type": "keyword", "index": False},
        "resume": {"type": "object", "enabled": False},  # gardé, jamais indexé
    },
}

PAUSE_QUOTA = timedelta(hours=1)
SUIVIS_MAX = 500          # sociétés ouvertes dont on garde le déroulé
OUVERTE = "société ouverte"


class MemoireCompteur:
    """Garde l'état du compteur de requêtes dans un petit index (un document)."""

    def __init__(self, es: Elasticsearch, prefixe: str):
        self.es, self.index = es, f"{prefixe}registre-compteur"

    def charger(self) -> dict | None:
        try:
            return self.es.get(index=self.index, id="compteur")["_source"]
        except NotFoundError:
            return None

    def sauver(self, etat: dict) -> None:
        if not self.es.indices.exists(index=self.index):
            self.es.indices.create(index=self.index, mappings={"enabled": False},
                                   settings={"number_of_shards": 1, "number_of_replicas": 0})
        self.es.index(index=self.index, id="compteur", document=etat)


def maintenant() -> datetime:
    return datetime.now(timezone.utc)


class Registre:
    def __init__(self, es: Elasticsearch, prefixe: str, client: Client | None, reglages: dict,
                 horloge=maintenant):
        self.es, self.index, self.prefixe = es, f"{prefixe}registre", prefixe
        self.client, self.reglages, self.horloge = client, reglages, horloge
        self._file: deque[str] = deque()   # demandes des visiteurs, d'abord
        self._fond: deque[str] = deque()   # remontée de la chaîne, ensuite
        self._profondeur: dict[str, int] = {}
        self._origine: dict[str, str] = {}  # piste → société ouverte qui l'a fait naître
        # déroulé de la recherche, par société ouverte, pour l'afficher pas à pas :
        # sociétés consultées, pourquoi, étape en cours, ce qu'on y a trouvé.
        # En mémoire seulement ; ne contient que des SIREN et des noms de sociétés.
        self._suivis: OrderedDict[str, OrderedDict[str, dict]] = OrderedDict()
        self._verrou = threading.Condition()
        self._en_cours: str | None = None
        self._pause_jusqua: datetime | None = None
        self._fil: threading.Thread | None = None
        self.generation = 0  # augmente à chaque écriture : la fiche se recharge
        self._index_pret = False

    @property
    def actif(self) -> bool:
        return self.client is not None

    # --- stockage ---

    def _assurer_index(self) -> None:
        if not self._index_pret:
            if not self.es.indices.exists(index=self.index):
                self.es.indices.create(index=self.index, mappings=MAPPING,
                                       settings={"number_of_shards": 1, "number_of_replicas": 0})
            # l'index existe dès le début de sa création, avant que son shard
            # soit prêt : une lecture à ce moment-là recevrait un 503. « yellow »
            # ne suffit pas (un index neuf l'est avant d'avoir son shard) ;
            # « green » est atteignable, l'index n'a pas de réplique.
            self.es.cluster.health(index=self.index, wait_for_status="green", timeout="30s")
            self._index_pret = True

    def lire(self, siren: str) -> dict | None:
        if not self._index_pret:
            if not self.es.indices.exists(index=self.index):
                return None
            self._assurer_index()
        try:
            return self.es.get(index=self.index, id=siren)["_source"]
        except NotFoundError:
            return None

    def tout(self) -> list[dict]:
        """Résumés des sociétés consultées avec succès."""
        if not self.es.indices.exists(index=self.index):
            return []
        return [h["_source"]["resume"] for h in helpers.scan(
            self.es, index=self.index, query={"query": {"term": {"etat": "fait"}}})]

    def _ecrire(self, doc: dict) -> None:
        self._assurer_index()
        self.es.index(index=self.index, id=doc["siren"], document=doc, refresh=True)
        with self._verrou:
            self.generation += 1

    # --- état visible par l'interface ---

    def _perime(self, doc: dict) -> bool:
        consulte = datetime.fromisoformat(doc["consulte_le"])
        if doc["etat"] == "erreur":
            delai = timedelta(hours=self.reglages.get("reessayer_apres_heures", 6))
        else:
            delai = timedelta(days=self.reglages.get("redemander_apres_jours", 90))
        return self.horloge() - consulte > delai

    def etat(self, siren: str) -> dict:
        doc = self.lire(siren)
        with self._verrou:
            if siren == self._en_cours:
                attente = {"etat": "en_cours", "position": 0}
            elif siren in self._file:
                attente = {"etat": "en_attente", "position": list(self._file).index(siren) + 1}
            elif siren in self._fond:
                attente = {"etat": "en_attente",
                           "position": len(self._file) + list(self._fond).index(siren) + 1}
            else:
                attente = None
            pause = self._pause_jusqua
            # pistes encore à consulter pour remonter la chaîne de cette société
            remontee = sum(1 for x in [*self._fond, self._en_cours]
                           if x and x != siren and self._origine.get(x) == siren)
            suivi = [dict(p) for p in self._suivis.get(siren, {}).values()]
        intervalle = 60.0 / self.reglages.get("requetes_par_minute", 10)
        sortie = {"siren": siren, "actif": self.actif,
                  "consulte_le": doc["consulte_le"] if doc else None,
                  "etat_dernier": doc["etat"] if doc else None,
                  "erreur": doc.get("erreur") if doc else None,
                  "remontee": remontee, "suivi": suivi,
                  "compteur": lim.etat() if (lim := getattr(self.client, "limiteur", None)) else None}
        if attente:
            # par société : fiche, documents, puis quelques actes
            par_societe = 2 + self.reglages.get("actes_lus_max", 0)
            sortie.update(attente, attente_estimee_s=int((attente["position"] + 1) * par_societe * intervalle))
            if pause:
                sortie["pause_jusqua"] = pause.isoformat(timespec="seconds")
        elif not self.actif:
            sortie["etat"] = "indisponible"
        elif doc and not self._perime(doc):
            sortie["etat"] = doc["etat"]
        else:
            sortie["etat"] = "a_demander"
        return sortie

    def demander(self, siren: str) -> dict:
        """Met la société en file si elle n'a jamais été consultée ou si c'est ancien."""
        with self._verrou:
            if siren in self._fond:  # une piste ouverte par quelqu'un passe devant
                self._fond.remove(siren)
                self._file.append(siren)
        e = self.etat(siren)
        if e["etat"] == "a_demander":
            with self._verrou:
                if siren not in self._file and siren != self._en_cours:
                    self._file.append(siren)
                    self._profondeur[siren] = 0
                    self._origine[siren] = siren
                    self._ouvrir_suivi(siren)
                    self._verrou.notify()
            premiere = [{"siren": siren, "nom": None}]
            self._nommer(premiere)
            if premiere[0]["nom"]:
                self._noter(siren, siren, {"nom": premiere[0]["nom"]})
            self._demarrer()
            e = self.etat(siren)
        return e

    def _suivre_pistes(self, siren: str, resume: dict) -> None:
        """Met en file de fond les sociétés qui pourraient détenir `siren`."""
        r = self.reglages.get("remontee") or {}
        profondeur = self._profondeur.get(siren, 0) + 1
        if not r or profondeur > r.get("profondeur_max", 0):
            return
        trouvees = pistes.pistes_registre(resume, self.reglages)
        if profondeur > 1:
            # plus haut, les sociétés citées dans les mentions sont surtout des
            # filiales absorbées ou apportées : seules les dirigeantes sont suivies
            trouvees = [p for p in trouvees if p["motif"] != pistes.CITEE]
        if r.get("codes_holding") and resume.get("denomination"):
            try:
                trouvees += pistes.homonymes(self.es, f"{self.prefixe}entites", siren,
                                             resume["denomination"], r["codes_holding"],
                                             r.get("homonymes_max", 3))
            except Exception as e:  # sans index d'entités, on se contente du registre
                journal.warning("pistes par le nom : %s", type(e).__name__)
        uniques = list({p["siren"]: p for p in reversed(trouvees)}.values())[::-1]
        racine = self._origine.get(siren, siren)
        self._nommer(uniques)
        for p in uniques[: r.get("pistes_max", 5)]:
            piste = p["siren"]
            entree = {**p, "depuis": siren, "profondeur": profondeur, "etat": "en_attente",
                      "etape": None, "constat": None, "lien": False}
            e = self.etat(piste)
            if e["etat"] != "a_demander":
                # déjà consultée (ou en cours ailleurs) : on dit ce qu'on en sait
                doc = self.lire(piste)
                entree["etat"] = "deja" if e["etat"] in ("fait", "inconnu", "erreur") else e["etat"]
                self._noter(racine, piste, entree)
                if doc and doc.get("resume"):
                    self._noter(racine, piste, self._constat(piste, doc["resume"], racine))
                continue
            with self._verrou:
                if piste in self._file or piste in self._fond:
                    continue
                self._fond.append(piste)
                self._profondeur[piste] = profondeur
                self._origine[piste] = racine
                self._verrou.notify()
            self._noter(racine, piste, entree)

    # --- déroulé visible ---

    def _ouvrir_suivi(self, siren: str) -> None:
        """Appelé sous verrou."""
        self._suivis.pop(siren, None)
        self._suivis[siren] = OrderedDict({siren: {
            "siren": siren, "nom": None, "motif": OUVERTE, "depuis": None, "profondeur": 0,
            "etat": "en_attente", "etape": None, "constat": None, "lien": False}})
        while len(self._suivis) > SUIVIS_MAX:
            self._suivis.popitem(last=False)

    def _noter(self, racine: str, siren: str, maj: dict) -> None:
        with self._verrou:
            suivi = self._suivis.get(racine)
            if suivi is not None:
                suivi[siren] = {**suivi.get(siren, {}), **maj}

    def _etape(self, siren: str, texte: str | None, **plus) -> None:
        self._noter(self._origine.get(siren, siren), siren, {"etape": texte, **plus})

    def _nommer(self, liste: list[dict]) -> None:
        """Nom des pistes citées par leur seul SIREN, d'après la base."""
        sans = [p for p in liste if not p.get("nom")]
        if not sans:
            return
        try:
            r = self.es.mget(index=f"{self.prefixe}entites",
                             ids=[f"organisation:siren-{p['siren']}" for p in sans], source_includes=["nom"])
            for p, d in zip(sans, r["docs"]):
                if d.get("found"):
                    p["nom"] = d["_source"]["nom"]
        except Exception:
            pass

    def _constat(self, siren: str, resume: dict, racine: str) -> dict:
        """Ce que le registre de `siren` dit de ses liens avec les sociétés de la recherche."""
        suivi = self._suivis.get(racine, {})
        noms = {f"organisation:siren-{s}": (p.get("nom") or s) for s, p in suivi.items()}
        soi = f"organisation:siren-{siren}"
        m = registre.vers_modele(resume, self.reglages)
        noms_registre = {e.id: e.nom for e in m["entites"]}
        liens = list(m["liens"])
        # le lien peut être prouvé par le registre de la société d'où vient la piste
        # (ex. elle déclare cette piste associée unique)
        depuis = (suivi.get(siren) or {}).get("depuis")
        if depuis and (doc := self.lire(depuis)) and doc.get("resume"):
            liens += [l for l in registre.vers_modele(doc["resume"], self.reglages)["liens"]
                      if l.de == soi]

        def part(l) -> str:
            if l.part_min is None:
                return "une part non chiffrée"
            p = f"{l.part_min:g}".replace(".", ",") + "\u00a0%"
            return f"au moins {p}" if l.qualificatif == "au moins" else p

        trouves = []
        for l in {l.id: l for l in liens}.values():
            if l.de == soi and l.vers in noms:
                trouves.append(f"détient {part(l)} de {noms[l.vers]}")
            elif l.vers == soi:
                trouves.append(f"détenue à {part(l)} par {noms.get(l.de) or noms_registre.get(l.de, l.de)}")
        if trouves:
            return {"constat": " ; ".join(trouves), "lien": True, "nom": resume.get("denomination")}
        if depuis:
            texte = f"aucun lien de détention prouvé avec {noms.get(f'organisation:siren-{depuis}', depuis)}"
        else:
            texte = "le registre ne nomme pas ses détenteurs"
        return {"constat": texte, "lien": False, "nom": resume.get("denomination")}

    # --- traitement ---

    def _demarrer(self) -> None:
        if self._fil is None or not self._fil.is_alive():
            self._fil = threading.Thread(target=self._boucle, name="registre-inpi", daemon=True)
            self._fil.start()

    def _boucle(self) -> None:
        while True:
            with self._verrou:
                while not self._file and not self._fond:
                    self._verrou.wait()
            self.traiter_un()

    def traiter_un(self) -> str | None:
        """Consulte la première société de la file ; renvoie son SIREN."""
        with self._verrou:
            if self._pause_jusqua and self.horloge() < self._pause_jusqua:
                attente = (self._pause_jusqua - self.horloge()).total_seconds()
            else:
                attente = 0
                self._pause_jusqua = None
        if attente:
            threading.Event().wait(min(attente, 300))
            return None
        with self._verrou:
            if self._file:
                siren = self._file.popleft()
            elif self._fond:
                siren = self._fond.popleft()
            else:
                return None
            self._en_cours = siren
        racine = self._origine.get(siren, siren)
        self._etape(siren, "lecture de la fiche du registre", etat="en_cours")
        try:
            resume = self._consulter(siren)
            if resume:
                self._noter(racine, siren, {"etat": "fait", "etape": None,
                                            **self._constat(siren, resume, racine)})
                self._suivre_pistes(siren, resume)
            else:
                doc = self.lire(siren) or {}
                if doc.get("etat") in ("inconnu", "erreur"):
                    self._noter(racine, siren, {"etat": doc["etat"], "etape": None, "constat": (
                        "introuvable au registre" if doc["etat"] == "inconnu"
                        else "le registre n'a pas répondu ; nouvel essai plus tard")})
        finally:
            with self._verrou:
                self._en_cours = None
                if siren not in self._file and siren not in self._fond:
                    self._origine.pop(siren, None)
                    self._profondeur.pop(siren, None)
        return siren

    def _consulter(self, siren: str) -> dict | None:
        horodatage = self.horloge().isoformat(timespec="seconds")
        try:
            fiche = self.client.fiche(siren)
            self._etape(siren, "liste des documents déposés au greffe")
            documents = self.client.documents(siren)
        except QuotaDepasse:
            journal.warning("quota INPI dépassé : pause d'une heure")
            with self._verrou:
                self._pause_jusqua = self.horloge() + PAUSE_QUOTA
                self._file.appendleft(siren)
            return None
        except ErreurRegistre as e:
            if e.code == 404:
                self._ecrire({"siren": siren, "etat": "inconnu", "consulte_le": horodatage})
            else:
                journal.warning("registre, SIREN %s : %s", siren, e)
                self._ecrire({"siren": siren, "etat": "erreur", "consulte_le": horodatage,
                              "erreur": str(e)})
            return None
        resume = registre.resumer(siren, fiche, documents, self.reglages)
        resume["consulte_le"] = horodatage
        resume["lectures"], resume["lecture_incomplete"] = self._lire_actes(siren, resume["actes"])
        self._ecrire({"siren": siren, "etat": "fait", "consulte_le": horodatage, "resume": resume})
        return resume

    def _lire_actes(self, siren: str, liste: list[dict]) -> tuple[list[dict], bool]:
        """Télécharge et lit les actes les plus utiles ; le PDF reste en mémoire."""
        lectures = []
        choisis = actes.a_lire(liste, self.reglages.get("actes_lus_max", 0))
        for i, a in enumerate(choisis, 1):
            libelle = ", ".join(t["type"] for t in a["types"][:2]) or "acte"
            self._etape(siren, f"lecture de l'acte {i} sur {len(choisis)} ({libelle}, "
                               f"déposé le {'/'.join(reversed(a['date_depot'].split('-')))})")
            base = {"acte": a["id"], "date_depot": a["date_depot"],
                    "types": [t["type"] for t in a["types"]]}
            try:
                pdf = self.client.pdf_acte(a["id"])
            except QuotaDepasse:
                with self._verrou:
                    self._pause_jusqua = self.horloge() + PAUSE_QUOTA
                return lectures, True
            except ErreurRegistre as e:
                lectures.append({**base, "erreur": str(e)})
                continue
            try:
                lectures.append({**base, **actes.lire(pdf, siren)})
            except Exception as e:  # PDF illisible : on le note, on continue
                journal.warning("acte %s illisible : %s", a["id"], type(e).__name__)
                lectures.append({**base, "erreur": f"PDF illisible ({type(e).__name__})"})
            finally:
                del pdf
        return lectures, False
