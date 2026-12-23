"""Consultation du registre à la demande, mémoire partagée sur le serveur.

Ouvrir une fiche n'appelle jamais le registre. Un visiteur peut demander une
société (`demander`) : elle entre dans une liste d'attente plafonnée, sans
doublon, gardée dans l'index `registre-attente` (elle survit à un
redémarrage). Un fil d'exécution en arrière-plan la traite au rythme permis
par le limiteur du client, dans la limite d'un plafond de requêtes par jour.
Seul l'administrateur peut faire consulter une société tout de suite
(`consulter_maintenant`, hors plafond du jour mais jamais au-delà de la
limite par minute), retirer une société de la liste ou suspendre le
traitement. Décidé le 22/12/2026 (docs/PLAN.md).

File de nuit (23/12/2026, eticalsearch/inpi/nuit.py) : la plus basse, après
l'administrateur, les visiteurs et la remontée de la chaîne. Remplie
automatiquement avec les sociétés les plus utiles de la base jamais
consultées (ou trop anciennement), traitée seulement pendant la plage horaire
de `nuit` (config/inpi.yaml) et tant que le compte du jour reste sous
`requetes_par_jour - reserve` : la réserve reste aux visiteurs du matin. La
limite par minute est celle du client, commune à tout le site.

Le résultat (le résumé, sans données personnelles superflues) est gardé dans
l'index `registre`, que les imports ne touchent pas : la personne suivante le
voit tout de suite, sans nouvel appel à l'INPI.

Rien n'est enregistré sur qui demande : la liste ne contient que le SIREN, la
priorité, la date de la demande et le nombre de demandes.
"""

from __future__ import annotations

import logging
import threading
from collections import OrderedDict, deque
from datetime import datetime, timedelta, timezone

from elasticsearch import Elasticsearch, NotFoundError, helpers

from . import actes, comptes, mesure, nuit, ocr, pistes, registre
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

ATTENTE_MAPPING = {
    "dynamic": "strict",
    "properties": {
        "siren": {"type": "keyword"},
        "priorite": {"type": "keyword"},      # admin | demande | piste | nuit
        "demande_le": {"type": "date"},
        "profondeur": {"type": "integer"},    # 0 : société demandée ; 1, 2 : pistes de remontée
        "origine": {"type": "keyword"},       # société demandée dont la piste est issue
        "demandes": {"type": "integer"},      # nombre de demandes reçues (jamais qui)
        "motif": {"type": "keyword"},         # pour une piste : pourquoi elle est suivie
        "nom": {"type": "keyword", "index": False},
        "mesure": {"type": "boolean"},        # fait partie de la mesure (comptes lus en plus)
        "remonter": {"type": "boolean"},      # false : pas de remontée de la chaîne après
    },
}

HISTORIQUE_MAPPING = {
    "dynamic": "strict",
    "properties": {
        "siren": {"type": "keyword"},
        "nom": {"type": "keyword", "index": False},
        "priorite": {"type": "keyword"},      # admin | demande | piste
        "origine": {"type": "keyword"},
        "origine_nom": {"type": "keyword", "index": False},
        "profondeur": {"type": "integer"},
        "motif": {"type": "keyword"},
        "debut": {"type": "date"},
        "fin": {"type": "date"},
        "etat": {"type": "keyword"},          # fait | inconnu | erreur | quota
        "requetes": {"type": "integer"},
        "constat": {"type": "keyword", "index": False},
        "mesure": {"type": "boolean"},
    },
}

ADMIN, DEMANDE, PISTE, NUIT = "admin", "demande", "piste", "nuit"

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


    def lire(self, ident: str) -> dict | None:
        """Autre document du même index (ex. « admin » : traitement suspendu)."""
        try:
            return self.es.get(index=self.index, id=ident)["_source"]
        except NotFoundError:
            return None

    def ecrire(self, ident: str, doc: dict) -> None:
        if not self.es.indices.exists(index=self.index):
            self.es.indices.create(index=self.index, mappings={"enabled": False},
                                   settings={"number_of_shards": 1, "number_of_replicas": 0})
        self.es.index(index=self.index, id=ident, document=doc)


def assurer_index(es: Elasticsearch, nom: str, mappings: dict) -> None:
    """Crée l'index s'il manque et attend que son shard soit actif.

    L'index existe dès le début de sa création, avant que son shard soit
    prêt : une lecture à ce moment-là recevrait un 503. « yellow » ne suffit
    pas (un index neuf l'est avant d'avoir son shard) ; « green » est
    atteignable, l'index n'a pas de réplique."""
    if not es.indices.exists(index=nom):
        es.indices.create(index=nom, mappings=mappings,
                          settings={"number_of_shards": 1, "number_of_replicas": 0})
    else:  # champs ajoutés depuis la création de l'index (ajouter est permis)
        es.indices.put_mapping(index=nom, properties=mappings["properties"])
    es.cluster.health(index=nom, wait_for_status="green", timeout="30s")


class MemoireAttente:
    """Liste d'attente gardée dans l'index `registre-attente`, un document par
    SIREN. Ne contient rien sur qui demande."""

    def __init__(self, es: Elasticsearch, prefixe: str):
        self.es, self.index = es, f"{prefixe}registre-attente"
        self._pret = False

    def charger(self) -> list[dict]:
        if not self.es.indices.exists(index=self.index):
            return []
        self._assurer()
        docs = [h["_source"] for h in helpers.scan(self.es, index=self.index)]
        return sorted(docs, key=lambda d: d["demande_le"])

    def _assurer(self) -> None:
        if not self._pret:
            assurer_index(self.es, self.index, ATTENTE_MAPPING)
            self._pret = True

    def ecrire(self, doc: dict) -> None:
        self._assurer()
        # visible tout de suite d'une relecture (redémarrage juste après)
        self.es.index(index=self.index, id=doc["siren"], document=doc, refresh=True)

    def effacer(self, siren: str) -> None:
        try:
            self.es.delete(index=self.index, id=siren, refresh=True)
        except NotFoundError:
            pass


class MemoireHistorique:
    """Une ligne par consultation : quelle société, pour quelle raison
    (demande, administrateur, piste), quand, combien de requêtes, résultat.
    Rien sur qui a demandé."""

    def __init__(self, es: Elasticsearch, prefixe: str):
        self.es, self.index = es, f"{prefixe}registre-historique"
        self._pret = False

    def _assurer(self) -> None:
        if not self._pret:
            assurer_index(self.es, self.index, HISTORIQUE_MAPPING)
            self._pret = True

    def ecrire(self, doc: dict) -> None:
        self._assurer()
        self.es.index(index=self.index, document=doc, refresh=True)

    def dernieres(self, taille: int = 100) -> list[dict]:
        if not self.es.indices.exists(index=self.index):
            return []
        self._assurer()  # peut être en cours de création par le fil de traitement
        r = self.es.search(index=self.index, size=taille, sort=[{"debut": "desc"}])
        return [h["_source"] for h in r["hits"]["hits"]]


class MemoireMesures:
    """Une ligne par société mesurée (eticalsearch/inpi/mesure.py)."""

    def __init__(self, es: Elasticsearch, prefixe: str):
        self.es, self.index = es, f"{prefixe}registre-mesures"
        self._pret = False

    def ecrire(self, ligne: dict) -> None:
        if not self._pret:
            assurer_index(self.es, self.index, {"dynamic": False, "properties": {
                "siren": {"type": "keyword"}, "mesure_le": {"type": "date"}, "etat": {"type": "keyword"}}})
            self._pret = True
        self.es.index(index=self.index, id=ligne["siren"], document=ligne, refresh=True)

    def toutes(self) -> dict[str, dict]:
        if not self.es.indices.exists(index=self.index):
            return {}
        if not self._pret:
            self.es.cluster.health(index=self.index, wait_for_status="green", timeout="30s")
        return {h["_id"]: h["_source"] for h in helpers.scan(self.es, index=self.index)}


def _roles_controle(reglages: dict) -> set[str]:
    """Codes des rôles de contrôle (commissaires aux comptes), config/inpi.yaml."""
    return {code for code, r in (reglages.get("roles") or {}).items() if (r or {}).get("controle")}


def maintenant() -> datetime:
    return datetime.now(timezone.utc)


class Registre:
    def __init__(self, es: Elasticsearch, prefixe: str, client: Client | None, reglages: dict,
                 horloge=maintenant):
        self.es, self.index, self.prefixe = es, f"{prefixe}registre", prefixe
        self.client, self.reglages, self.horloge = client, reglages, horloge
        self._admin: deque[str] = deque()  # consultations immédiates, avant tout
        self._file: deque[str] = deque()   # demandes des visiteurs, ensuite
        self._fond: deque[str] = deque()   # remontée de la chaîne, ensuite
        self._nuit: deque[str] = deque()   # file de nuit, enfin (pendant la plage horaire)
        self.nuit_suspendue = False        # par l'administrateur : la file de nuit attend
        self._nuit_rempli_le: datetime | None = None
        self._profondeur: dict[str, int] = {}
        self._origine: dict[str, str] = {}  # piste → société ouverte qui l'a fait naître
        self._priorite: dict[str, str] = {}
        self._demandes: dict[str, int] = {}
        self._demande_le: dict[str, str] = {}
        self._motif: dict[str, str] = {}
        self._nom: dict[str, str] = {}
        self._debut: str | None = None   # début de la consultation en cours
        self.attente = MemoireAttente(es, prefixe)
        self.historique = MemoireHistorique(es, prefixe)
        self.mesures = MemoireMesures(es, prefixe)
        self._mesure: set[str] = set()         # comptes lus en plus, ligne de mesure écrite
        self._sans_remontee: set[str] = set()  # pas de remontée de la chaîne après
        self._memoire_admin = MemoireCompteur(es, prefixe)
        self.suspendu = False   # par l'administrateur : seules ses consultations passent
        self._charge = False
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
            assurer_index(self.es, self.index, MAPPING)
            self._index_pret = True

    # --- liste d'attente ---

    def _assurer_charge(self) -> None:
        """Reprend la liste d'attente et la pause gardées (une fois)."""
        if self._charge:
            return
        docs = self.attente.charger()
        admin = self._memoire_admin.lire("admin") or {}
        with self._verrou:
            if self._charge:
                return
            for d in docs:
                siren = d["siren"]
                if siren in self._priorite:
                    continue
                self._priorite[siren], self._demande_le[siren] = d["priorite"], d["demande_le"]
                self._profondeur[siren], self._origine[siren] = d.get("profondeur", 0), d.get("origine") or siren
                self._demandes[siren] = d.get("demandes", 0)
                if d.get("motif"):
                    self._motif[siren] = d["motif"]
                if d.get("nom"):
                    self._nom[siren] = d["nom"]
                if d.get("mesure"):
                    self._mesure.add(siren)
                if d.get("remonter") is False:
                    self._sans_remontee.add(siren)
                self._file_de(siren).append(siren)
            self.suspendu = bool(admin.get("suspendu"))
            self.nuit_suspendue = bool(admin.get("nuit_suspendue"))
            self._charge = True

    def reprendre(self) -> None:
        """Au démarrage : reprend la liste gardée et relance son traitement."""
        self._assurer_charge()
        if self.actif and (self._admin or self._file or self._fond or self._nuit or self._nuit_active()):
            self._demarrer()

    def _file_de(self, siren: str) -> deque[str]:
        return {ADMIN: self._admin, DEMANDE: self._file, PISTE: self._fond,
                NUIT: self._nuit}[self._priorite[siren]]

    def _en_liste(self, siren: str) -> bool:
        return siren in self._admin or siren in self._file or siren in self._fond or siren in self._nuit

    def _garder(self, siren: str) -> None:
        """Écrit l'entrée de la liste (appelé sous verrou)."""
        self.attente.ecrire({
            "siren": siren, "priorite": self._priorite[siren], "demande_le": self._demande_le[siren],
            "profondeur": self._profondeur.get(siren, 0), "origine": self._origine.get(siren, siren),
            "demandes": self._demandes.get(siren, 0), "motif": self._motif.get(siren),
            "nom": self._nom.get(siren), "mesure": siren in self._mesure,
            "remonter": siren not in self._sans_remontee})

    def _enfiler(self, siren: str, priorite: str, profondeur: int, origine: str, demandes: int,
                 motif: str | None = None, nom: str | None = None, devant: bool = False) -> None:
        """Appelé sous verrou, la société n'étant dans aucune file."""
        self._priorite[siren], self._profondeur[siren], self._origine[siren] = priorite, profondeur, origine
        self._demandes[siren] = demandes
        if motif:
            self._motif[siren] = motif
        if nom:
            self._nom[siren] = nom
        self._demande_le[siren] = self.horloge().isoformat(timespec="seconds")
        if devant:
            self._file_de(siren).appendleft(siren)
        else:
            self._file_de(siren).append(siren)
        self._garder(siren)
        self._verrou.notify()

    def _sortir(self, siren: str) -> None:
        """Retire la société de toutes les files (appelé sous verrou)."""
        for f in (self._admin, self._file, self._fond, self._nuit):
            if siren in f:
                f.remove(siren)

    def _oublier(self, siren: str) -> None:
        """Appelé sous verrou, la société n'étant plus dans aucune file."""
        for d in (self._origine, self._profondeur, self._priorite, self._demandes, self._demande_le,
                  self._motif, self._nom):
            d.pop(siren, None)
        self._mesure.discard(siren)
        self._sans_remontee.discard(siren)
        self.attente.effacer(siren)

    def _par_societe(self) -> int:
        # fiche, documents, quelques actes, les derniers comptes
        return 2 + self.reglages.get("actes_lus_max", 0) + self.reglages.get("comptes_lus_max", 0)

    def _compteur(self) -> dict | None:
        lim = getattr(self.client, "limiteur", None)
        return lim.etat() if lim else None

    def _plafond_atteint(self, compteur: dict | None) -> bool:
        """Vrai si consulter une société de plus risquerait de dépasser le
        plafond du jour (les consultations de l'administrateur n'en tiennent pas compte)."""
        plafond = self.reglages.get("requetes_par_jour")
        if not plafond or not compteur:
            return False
        return compteur["aujourd_hui"] + self._par_societe() > plafond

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
        self._assurer_index()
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
        self._assurer_charge()
        doc = self.lire(siren)
        compteur = self._compteur()  # hors verrou : le limiteur peut faire attendre
        atteint = self._plafond_atteint(compteur)
        with self._verrou:
            ordre = [*self._admin, *self._file, *self._fond, *self._nuit]
            if siren == self._en_cours:
                attente = {"etat": "en_cours", "position": 0}
            elif siren in ordre:
                attente = {"etat": "en_attente", "position": ordre.index(siren) + 1,
                           "priorite": self._priorite.get(siren)}
                if self._priorite.get(siren) != ADMIN and (self.suspendu or atteint):
                    attente["bloque"] = "suspendu" if self.suspendu else "plafond"
                elif self._priorite.get(siren) == NUIT and not self._nuit_ouverte(compteur):
                    attente["bloque"] = "nuit"
            else:
                attente = None
            demandes = self._demandes.get(siren, 0) if attente else 0
            liste = {"demandes": len(self._file), "pistes": len(self._fond), "nuit": len(self._nuit),
                     "max": self.reglages.get("liste_max")}
            pause = self._pause_jusqua
            # pistes encore à consulter pour remonter la chaîne de cette société
            remontee = sum(1 for x in [*self._fond, *self._nuit, self._en_cours]
                           if x and x != siren and self._origine.get(x) == siren)
            suivi = [dict(p) for p in self._suivis.get(siren, {}).values()]
        intervalle = 60.0 / self.reglages.get("requetes_par_minute", 10)
        sortie = {"siren": siren, "actif": self.actif,
                  "consulte_le": doc["consulte_le"] if doc else None,
                  "etat_dernier": doc["etat"] if doc else None,
                  "erreur": doc.get("erreur") if doc else None,
                  "remontee": remontee, "suivi": suivi, "compteur": compteur,
                  "demandes": demandes, "liste": liste,
                  "plafond_jour": {"max": self.reglages.get("requetes_par_jour"), "atteint": atteint},
                  "suspendu": self.suspendu}
        if attente:
            sortie.update(attente, attente_estimee_s=int(
                (attente["position"] + 1) * self._par_societe() * intervalle))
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
        """Demande d'un visiteur : met la société en liste si elle n'a jamais été
        consultée ou si c'est ancien ; déjà en liste, compte une demande de plus.
        Liste pleine : `refus` = "liste_pleine", rien n'est ajouté."""
        self._assurer_charge()
        with self._verrou:
            if siren in self._fond or siren in self._nuit:  # demandée par quelqu'un : passe devant
                self._sortir(siren)
                self._priorite[siren] = DEMANDE
                self._file.append(siren)
                self._demandes[siren] = 1
                self._garder(siren)
                self._verrou.notify()
            elif siren in self._file or siren in self._admin:
                self._demandes[siren] = self._demandes.get(siren, 0) + 1
                self._garder(siren)
        e = self.etat(siren)
        refus = None
        if e["etat"] == "a_demander":
            with self._verrou:
                if not self._en_liste(siren) and siren != self._en_cours:
                    if len(self._file) >= self.reglages.get("liste_max", float("inf")):
                        refus = "liste_pleine"
                    else:
                        self._enfiler(siren, DEMANDE, 0, siren, 1)
                        self._ouvrir_suivi(siren)
            if not refus:
                self._nommer_racine(siren)
                self._demarrer()
                e = self.etat(siren)
        if refus:
            e["refus"] = refus
        return e

    def consulter_maintenant(self, siren: str) -> dict:
        """Administrateur : la société passe en tête, même déjà consultée ;
        hors plafond du jour et hors pause, jamais au-delà de la limite par minute."""
        self._assurer_charge()
        with self._verrou:
            if siren != self._en_cours:
                demandes = self._demandes.get(siren, 0)
                self._sortir(siren)
                self._enfiler(siren, ADMIN, 0, siren, demandes)
                self._ouvrir_suivi(siren)
        self._nommer_racine(siren)
        self._demarrer()
        return self.etat(siren)

    def lancer_mesure(self, echantillon: list[dict], remontee: bool = False) -> dict:
        """Administrateur : met l'échantillon en tête de liste (priorité de
        l'administrateur : hors plafond du jour, 10 requêtes par minute au plus).
        Une société déjà en liste ou en cours n'est pas ajoutée deux fois."""
        self._assurer_charge()
        ajoutees, deja = [], []
        with self._verrou:
            for e in echantillon:
                siren = e["siren"]
                if siren == self._en_cours or (self._en_liste(siren) and siren in self._mesure):
                    deja.append(siren)
                    continue
                self._sortir(siren)
                self._mesure.add(siren)
                if not remontee:
                    self._sans_remontee.add(siren)
                self._enfiler(siren, ADMIN, 0, siren, self._demandes.get(siren, 0), nom=e.get("nom"))
                self._ouvrir_suivi(siren)
                ajoutees.append(siren)
        if ajoutees:
            self._demarrer()
        return {"ajoutees": len(ajoutees), "deja": len(deja)}

    def retirer(self, siren: str) -> bool:
        """Administrateur : retire la société de la liste."""
        self._assurer_charge()
        with self._verrou:
            if not self._en_liste(siren):
                return False
            self._sortir(siren)
            self._oublier(siren)
            return True

    def suspendre(self, oui: bool) -> None:
        """Administrateur : bloque ou reprend le traitement de la liste. La
        société en cours se termine ; ses propres consultations passent toujours."""
        self._assurer_charge()
        self._memoire_admin.ecrire("admin", {"suspendu": oui, "nuit_suspendue": self.nuit_suspendue})
        with self._verrou:
            self.suspendu = oui
            self._verrou.notify()

    # --- file de nuit (23/12/2026) ---

    NUIT_REMPLIR_TOUTES_LES = timedelta(minutes=30)  # file vide : nouvel essai de remplissage

    def _reglages_nuit(self) -> dict:
        return self.reglages.get("nuit") or {}

    def _nuit_active(self) -> bool:
        """File de nuit prévue par la configuration (`nuit.actif`)."""
        return bool(self._reglages_nuit().get("actif"))

    def plage_nuit(self) -> dict:
        """Plage horaire en cours ou prochaine : {en_plage, debut, fin}."""
        r = self._reglages_nuit()
        return nuit.plage(self.horloge(), r.get("debut", "01:00"), r.get("fin", "06:00"),
                          nuit.fuseau(r.get("fuseau", "Europe/Paris")))

    def _limite_nuit(self) -> int | None:
        """Compte du jour au-delà duquel la nuit ne commence plus de société :
        le plafond du jour moins la réserve laissée aux visiteurs."""
        plafond = self.reglages.get("requetes_par_jour")
        if not plafond:
            return None
        return max(0, plafond - int(self._reglages_nuit().get("reserve", 0)))

    def _budget_nuit(self, compteur: dict | None) -> bool:
        limite = self._limite_nuit()
        if limite is None or not compteur:
            return True
        return compteur["aujourd_hui"] + self._par_societe() <= limite

    def _nuit_ouverte(self, compteur: dict | None) -> bool:
        """La file de nuit peut-elle avancer maintenant ? Plage horaire, pas de
        suspension, et une société de plus tient sous plafond − réserve."""
        return (self._nuit_active() and not self.suspendu and not self.nuit_suspendue
                and self.plage_nuit()["en_plage"] and self._budget_nuit(compteur))

    def entretenir_nuit(self) -> int:
        """Pendant la plage, file de nuit vide : la remplit (au plus une fois
        toutes les 30 minutes). Appelé par le fil de traitement, hors verrou."""
        if not (self.actif and self._nuit_active()):
            return 0
        with self._verrou:
            vide = not self._nuit and not (self._en_cours and self._priorite.get(self._en_cours) == NUIT)
            recent = (self._nuit_rempli_le is not None
                      and self.horloge() - self._nuit_rempli_le < self.NUIT_REMPLIR_TOUTES_LES)
        if not vide or recent or not self._nuit_ouverte(self._compteur()):
            return 0
        return self.remplir_nuit()["ajoutees"]

    def _a_consulter(self, sirens: list[str]) -> set[str]:
        """Parmi `sirens`, ceux jamais consultés, ou consultés il y a plus de
        `redemander_apres_jours` (erreur : `reessayer_apres_heures`)."""
        if not sirens:
            return set()
        if not self.es.indices.exists(index=self.index):
            return set(sirens)
        self._assurer_index()
        r = self.es.mget(index=self.index, ids=sirens, source_includes=["etat", "consulte_le"])
        return {s for s, d in zip(sirens, r["docs"]) if not d.get("found") or self._perime(d["_source"])}

    def remplir_nuit(self) -> dict:
        """Complète la file de nuit jusqu'à `nuit.file_max` sociétés, dans
        l'ordre de eticalsearch/inpi/nuit.py. Ne coûte aucune requête au
        registre (lecture de la base seulement)."""
        self._assurer_charge()
        maximum = int(self._reglages_nuit().get("file_max", 50))
        with self._verrou:
            place = maximum - len(self._nuit)
            self._nuit_rempli_le = self.horloge()
        ajoutees, lot = 0, []

        def vider(lot: list[dict]) -> int:
            n = 0
            garder = self._a_consulter([c["siren"] for c in lot])
            with self._verrou:
                for c in lot:
                    if n >= place - ajoutees:
                        break
                    s = c["siren"]
                    if s not in garder or self._en_liste(s) or s == self._en_cours:
                        continue
                    self._enfiler(s, NUIT, 0, s, 0, c["motif"], c.get("nom"))
                    self._ouvrir_suivi(s)
                    n += 1
            return n

        if place > 0:
            for c in nuit.candidats(self.es, self.prefixe):
                lot.append(c)
                if len(lot) >= 200:
                    ajoutees += vider(lot)
                    lot = []
                    if ajoutees >= place:
                        break
            if lot and ajoutees < place:
                ajoutees += vider(lot)
        if ajoutees:
            journal.info("file de nuit : %d sociétés ajoutées", ajoutees)
        return {"ajoutees": ajoutees, "file": len(self._nuit)}

    def suspendre_nuit(self, oui: bool) -> None:
        """Administrateur : suspend ou reprend la seule file de nuit (gardé au redémarrage)."""
        self._assurer_charge()
        self._memoire_admin.ecrire("admin", {"suspendu": self.suspendu, "nuit_suspendue": oui})
        with self._verrou:
            self.nuit_suspendue = oui
            self._verrou.notify()
        if oui is False and self.actif and self._nuit_active():
            self._demarrer()

    def vider_nuit(self) -> int:
        """Administrateur : retire toute la file de nuit. Elle ne se remplit de
        nouveau qu'une demi-heure plus tard au plus tôt, pendant la plage."""
        self._assurer_charge()
        with self._verrou:
            sirens = list(self._nuit)
            for s in sirens:
                self._sortir(s)
                self._oublier(s)
            self._nuit_rempli_le = self.horloge()
        return len(sirens)

    def nuit_etat(self) -> dict:
        """Administrateur : file de nuit, plage horaire, budget."""
        self._assurer_charge()
        r = self._reglages_nuit()
        compteur = self._compteur()
        p = self.plage_nuit()
        limite = self._limite_nuit()
        with self._verrou:
            premieres = [{"siren": s, "nom": self._nom.get(s), "motif": self._motif.get(s),
                          "profondeur": self._profondeur.get(s, 0), "origine": self._origine.get(s)}
                         for s in list(self._nuit)[:20]]
            motifs: dict[str, int] = {}
            for s in self._nuit:
                m = self._motif.get(s) if self._profondeur.get(s, 0) == 0 else "piste de remontée"
                motifs[m or "?"] = motifs.get(m or "?", 0) + 1
            taille, rempli = len(self._nuit), self._nuit_rempli_le
        self._nommer(premieres)
        return {"actif": self._nuit_active(), "suspendue": self.nuit_suspendue, "file": taille,
                "file_max": r.get("file_max", 50), "motifs": motifs, "premieres": premieres,
                "en_plage": p["en_plage"], "debut": p["debut"].isoformat(timespec="minutes"),
                "fin": p["fin"].isoformat(timespec="minutes"),
                "plage": f"{r.get('debut', '01:00')}–{r.get('fin', '06:00')}",
                "fuseau": r.get("fuseau", "Europe/Paris"), "reserve": r.get("reserve", 0),
                "limite": limite,
                "restant": None if limite is None or not compteur else max(0, limite - compteur["aujourd_hui"]),
                "ouverte": self._nuit_ouverte(compteur),
                "rempli_le": rempli.isoformat(timespec="seconds") if rempli else None}

    def liste(self) -> list[dict]:
        """Administrateur : la liste dans l'ordre de traitement."""
        return self.tableau()["liste"]

    def tableau(self) -> dict:
        """Administrateur : société en cours, liste dans l'ordre de passage avec
        une prévision (requêtes au plus, heure de début estimée, ou après le
        plafond du jour), et les totaux."""
        self._assurer_charge()
        compteur = self._compteur()
        with self._verrou:
            ordre = [*self._admin, *self._file, *self._fond]  # file de nuit : à part (nuit_etat)
            lignes = [{"siren": s, "nom": self._nom.get(s), "priorite": self._priorite.get(s),
                       "demande_le": self._demande_le.get(s), "demandes": self._demandes.get(s, 0),
                       "profondeur": self._profondeur.get(s, 0), "origine": self._origine.get(s),
                       "motif": self._motif.get(s), "mesure": s in self._mesure,
                       "remonter": s not in self._sans_remontee} for s in ordre]
            en_cours = None
            if self._en_cours:
                s = self._en_cours
                racine = self._origine.get(s, s)
                pas = (self._suivis.get(racine) or {}).get(s) or {}
                en_cours = {"siren": s, "nom": self._nom.get(s) or pas.get("nom"),
                            "priorite": self._priorite.get(s), "origine": racine,
                            "motif": self._motif.get(s), "etape": pas.get("etape"), "debut": self._debut,
                            "mesure": s in self._mesure}
            suspendu = self.suspendu
        self._nommer(lignes + ([en_cours] if en_cours and not en_cours["nom"] else []))
        noms = {l["siren"]: l["nom"] for l in lignes}
        origines = [{"siren": l["origine"], "nom": None} for l in lignes if l["origine"] not in noms]
        self._nommer(origines)
        noms.update({o["siren"]: o["nom"] for o in origines})
        if en_cours:
            noms.setdefault(en_cours["siren"], en_cours["nom"])

        # prévision : au plus `par` requêtes par société, à `intervalle` secondes
        par = self._par_societe()
        intervalle = 60.0 / self.reglages.get("requetes_par_minute", 10)
        plafond = self.reglages.get("requetes_par_jour")
        mesure = 2 + (self.reglages.get("actes_lus_max", 0) if self.actes_mesure else 0) + self.comptes_mesure
        cout_en_cours = (mesure if en_cours["mesure"] else par) if en_cours else 0
        jour = (compteur or {}).get("aujourd_hui", 0) + cout_en_cours
        t = self.horloge() + timedelta(seconds=cout_en_cours * intervalle)
        for l in lignes:
            l["origine_nom"] = noms.get(l["origine"])
            l["requetes_max"] = mesure if l["mesure"] else par
            if l["priorite"] != ADMIN and suspendu:
                l["prevu"] = "bloque"
            elif l["priorite"] != ADMIN and plafond and compteur and jour + par > plafond:
                l["prevu"] = "apres_plafond"
            else:
                l["prevu"] = "aujourdhui"
                l["debut_estime"] = t.isoformat(timespec="seconds")
                t += timedelta(seconds=l["requetes_max"] * intervalle)
                jour += l["requetes_max"]
        prevues = [l for l in lignes if l["prevu"] == "aujourdhui"]
        return {"en_cours": en_cours, "liste": lignes, "totaux": {
            "societes": len(lignes), "requetes_max": sum(l["requetes_max"] for l in lignes),
            "aujourdhui": len(prevues),
            "fin_estimee": t.isoformat(timespec="seconds") if prevues else None}}

    def echeances(self) -> list[dict]:
        """Administrateur : sociétés consultées dont le délai de `redemander_apres_jours`
        est dépassé ou le sera dans `bientot_jours`, les plus anciennes d'abord."""
        if not self.es.indices.exists(index=self.index):
            return []
        self._assurer_index()  # peut être en cours de création par le fil de traitement
        delai = self.reglages.get("redemander_apres_jours", 90)
        bientot = self.reglages.get("bientot_jours", 15)
        limite = self.horloge() - timedelta(days=delai - bientot)
        r = self.es.search(index=self.index, size=500, sort=[{"consulte_le": "asc"}],
                           _source=["siren", "consulte_le", "resume.denomination"],
                           query={"bool": {"filter": [
                               {"term": {"etat": "fait"}},
                               {"range": {"consulte_le": {"lte": limite.isoformat()}}}]}})
        with self._verrou:
            en_liste = {*self._admin, *self._file, *self._fond, *self._nuit, self._en_cours}
        sortie = []
        for h in r["hits"]["hits"]:
            d = h["_source"]
            echeance = datetime.fromisoformat(d["consulte_le"]) + timedelta(days=delai)
            sortie.append({"siren": d["siren"], "nom": (d.get("resume") or {}).get("denomination"),
                           "consulte_le": d["consulte_le"], "echeance": echeance.isoformat(timespec="seconds"),
                           "depasse": echeance <= self.horloge(), "en_liste": d["siren"] in en_liste})
        return sortie

    def _nommer_racine(self, siren: str) -> None:
        premiere = [{"siren": siren, "nom": None}]
        self._nommer(premiere)
        if premiere[0]["nom"]:
            self._noter(siren, siren, {"nom": premiere[0]["nom"]})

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
        # remontée d'une société de la file de nuit : ses pistes restent dans
        # cette file (en tête, pour finir sa chaîne), jamais dans la journée
        de_nuit = self._priorite.get(siren) == NUIT
        if de_nuit and not (self.reglages.get("nuit") or {}).get("remontee", True):
            return
        self._nommer(uniques)
        nouvelles = []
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
                if self._en_liste(piste):
                    continue
                if de_nuit:
                    nouvelles.append((piste, p))
                else:
                    self._enfiler(piste, PISTE, profondeur, racine, 0, p.get("motif"), p.get("nom"))
            self._noter(racine, piste, entree)
        with self._verrou:
            for piste, p in reversed(nouvelles):  # en tête de la file de nuit, dans l'ordre trouvé
                if not self._en_liste(piste):
                    self._enfiler(piste, NUIT, profondeur, racine, 0, p.get("motif"), p.get("nom"), devant=True)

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

    def _traitable(self) -> bool:
        """Appelé sous verrou, par le seul fil de traitement."""
        if self._admin:
            return True
        if self.suspendu:
            return False
        compteur = self._compteur()
        if (self._file or self._fond) and not self._plafond_atteint(compteur):
            return True
        return bool(self._nuit) and self._nuit_ouverte(compteur)

    def _boucle(self) -> None:
        while True:
            try:
                self.entretenir_nuit()
            except Exception:
                journal.exception("file de nuit non remplie")
            with self._verrou:
                # revérifié chaque minute : le plafond du jour se lève à minuit
                # (UTC), la plage de nuit s'ouvre et se ferme à l'heure dite
                if not self._traitable():
                    self._verrou.wait(60)
                    continue
            try:
                self.traiter_un()
            except Exception:
                # réponse inattendue du registre : la société sort de la liste
                # (notée « erreur » dans l'historique), le fil continue
                journal.exception("consultation interrompue par une erreur inattendue")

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
        compteur = self._compteur()
        with self._verrou:
            if self._admin:
                siren = self._admin.popleft()
            elif self.suspendu:
                return None
            elif (self._file or self._fond) and not self._plafond_atteint(compteur):
                siren = (self._file or self._fond).popleft()
            elif self._nuit and self._nuit_ouverte(compteur):
                siren = self._nuit.popleft()
            else:
                return None
            self._en_cours = siren
            self._debut = self.horloge().isoformat(timespec="seconds")
            trace = {"siren": siren, "nom": self._nom.get(siren), "priorite": self._priorite.get(siren),
                     "origine": self._origine.get(siren, siren), "profondeur": self._profondeur.get(siren, 0),
                     "motif": self._motif.get(siren), "debut": self._debut, "mesure": siren in self._mesure}
            remonter = siren not in self._sans_remontee
        lim = getattr(self.client, "limiteur", None)
        avant = lim.total if lim else None
        racine = self._origine.get(siren, siren)
        self._etape(siren, "lecture de la fiche du registre", etat="en_cours")
        resume = None
        try:
            resume = self._consulter(siren, comptes_lus_max=self.comptes_mesure if trace["mesure"]
                                     else self.reglages.get("comptes_lus_max", 0),
                                     relire_actes=self.actes_mesure or not trace["mesure"])
            if resume:
                self._noter(racine, siren, {"etat": "fait", "etape": None,
                                            **self._constat(siren, resume, racine)})
                if remonter:
                    self._suivre_pistes(siren, resume)
            else:
                doc = self.lire(siren) or {}
                if doc.get("etat") in ("inconnu", "erreur"):
                    self._noter(racine, siren, {"etat": doc["etat"], "etape": None, "constat": (
                        "introuvable au registre" if doc["etat"] == "inconnu"
                        else "le registre n'a pas répondu ; nouvel essai plus tard")})
        finally:
            with self._verrou:
                self._en_cours = self._debut = None
                remise = self._en_liste(siren)  # remise en file après un refus de quota : gardée
                if not remise:
                    self._oublier(siren)
            self._tracer(trace, resume, remise, (lim.total - avant) if lim else None)
        return siren

    def _tracer(self, trace: dict, resume: dict | None, remise: bool, requetes: int | None) -> None:
        """Ajoute la consultation à l'historique ; une panne n'arrête rien."""
        siren = trace["siren"]
        doc = None if resume else self.lire(siren)
        etat = "quota" if remise else "fait" if resume else (doc or {}).get("etat", "erreur")
        racine = trace["origine"]
        suivi = (self._suivis.get(racine) or {})
        noms = [{"siren": racine, "nom": (suivi.get(racine) or {}).get("nom")}]
        if not noms[0]["nom"]:
            self._nommer(noms)
        try:
            self.historique.ecrire({
                **trace, "nom": trace["nom"] or (resume or {}).get("denomination") or (suivi.get(siren) or {}).get("nom"),
                "origine_nom": noms[0]["nom"], "fin": self.horloge().isoformat(timespec="seconds"),
                "etat": etat, "requetes": requetes, "constat": (suivi.get(siren) or {}).get("constat")})
        except Exception as e:
            journal.warning("historique non écrit : %s", type(e).__name__)
        if trace.get("mesure") and not remise:
            try:
                self.mesures.ecrire(mesure.construire(
                    siren, resume, etat, requetes, self.horloge().isoformat(timespec="seconds"),
                    controle=_roles_controle(self.reglages)))
            except Exception as e:
                journal.warning("mesure non écrite : %s", type(e).__name__)

    comptes_mesure = 2  # comptes lus par société mesurée (config/mesure.yaml : comptes_lus_max)
    actes_mesure = True  # relire les actes pendant la mesure (config/mesure.yaml : actes)

    def _consulter(self, siren: str, comptes_lus_max: int = 0, relire_actes: bool = True) -> dict | None:
        horodatage = self.horloge().isoformat(timespec="seconds")
        try:
            fiche = self.client.fiche(siren)
            self._etape(siren, "liste des documents déposés au greffe")
            documents = self.client.documents(siren)
        except QuotaDepasse:
            journal.warning("quota INPI dépassé : pause d'une heure")
            with self._verrou:
                self._pause_jusqua = self.horloge() + PAUSE_QUOTA
                self._file_de(siren).appendleft(siren)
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
        if relire_actes:
            resume["lectures"], resume["lecture_incomplete"] = self._lire_actes(siren, resume["actes"])
        else:  # mesure sur les comptes seulement : on garde les actes déjà lus
            ancien = (self.lire(siren) or {}).get("resume") or {}
            resume["lectures"], resume["lecture_incomplete"] = ancien.get("lectures") or [], False
        if comptes_lus_max and not resume["lecture_incomplete"]:
            resume["comptes_lus"], incomplet = self._lire_comptes(siren, resume["bilans"], comptes_lus_max,
                                                                  resume.get("denomination"))
            resume["lecture_incomplete"] = incomplet
            self._identifier_meres(siren, resume["comptes_lus"])
        self._ecrire({"siren": siren, "etat": "fait", "consulte_le": horodatage, "resume": resume})
        return resume

    def _identifier_meres(self, siren: str, lus: list[dict]) -> None:
        """Mère nommée sans SIREN : celui de la seule société de la base qui
        porte exactement ce nom (aucun s'il y en a plusieurs)."""
        for c in lus:
            for m in c.get("meres") or []:
                if m.get("siren") or "siren_nom" in m:
                    continue
                try:
                    m["siren_nom"] = pistes.siren_par_nom(self.es, f"{self.prefixe}entites", m["nom"], siren)
                except Exception as e:  # sans index, la mère reste sans SIREN
                    journal.warning("mère par le nom : %s", type(e).__name__)

    def _ocr(self) -> ocr.Reglages:
        """Bornes de la reconnaissance de texte des pages scannées (config/inpi.yaml)."""
        return ocr.Reglages.depuis(self.reglages)

    def _lire_comptes(self, siren: str, bilans: list[dict], nombre: int,
                      nom: str | None = None) -> tuple[list[dict], bool]:
        """Télécharge et lit les derniers comptes (mesure) ; le PDF reste en mémoire."""
        lus = []
        choisis = comptes.a_lire(bilans, nombre)
        for i, b in enumerate(choisis, 1):
            genre = comptes.TYPES.get(b.get("type") or "", "comptes")
            self._etape(siren, f"lecture des comptes {i} sur {len(choisis)} ({genre}, "
                               f"clos le {'/'.join(reversed(b['date_cloture'].split('-')))})")
            base = {"bilan": b["id"], "type": b.get("type"), "date_cloture": b["date_cloture"]}
            try:
                pdf = self.client.pdf_bilan(b["id"])
            except QuotaDepasse:
                with self._verrou:
                    self._pause_jusqua = self.horloge() + PAUSE_QUOTA
                return lus, True
            except ErreurRegistre as e:
                lus.append({**base, "erreur": str(e)})
                continue
            try:
                lus.append({**base, **comptes.lire(pdf, siren, nom, ocr=self._ocr())})
            except Exception as e:  # PDF illisible : on le note, on continue
                journal.warning("comptes %s illisibles : %s", b["id"], type(e).__name__)
                lus.append({**base, "erreur": f"PDF illisible ({type(e).__name__})"})
            finally:
                del pdf
        return lus, False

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
                lectures.append({**base, **actes.lire(pdf, siren, ocr=self._ocr())})
            except Exception as e:  # PDF illisible : on le note, on continue
                journal.warning("acte %s illisible : %s", a["id"], type(e).__name__)
                lectures.append({**base, "erreur": f"PDF illisible ({type(e).__name__})"})
            finally:
                del pdf
        return lectures, False
