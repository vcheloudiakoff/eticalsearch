"""Client de l'API du registre national des entreprises (INPI).

Identifiants lus dans l'environnement (INPI_UTILISATEUR, INPI_MOT_DE_PASSE),
jamais écrits dans un journal. Toutes les requêtes passent par un limiteur
commun : au plus N par minute (CGU de data.inpi.fr, art. 6.1).
"""

from __future__ import annotations

import json
import os
import threading
import time
from collections import deque
from datetime import datetime, timezone
import urllib.error
import urllib.parse
import urllib.request

AGENT = "Eticalsearch/0.1 (logiciel libre, AGPL-3.0)"


class ErreurRegistre(Exception):
    """Réponse inattendue du registre ; `code` = statut HTTP (0 si réseau)."""

    def __init__(self, code: int, message: str):
        super().__init__(f"{code} : {message}" if code else message)
        self.code = code


class QuotaDepasse(ErreurRegistre):
    """Statut 429 : quota journalier de l'INPI dépassé."""


class Limiteur:
    """Compteur des requêtes envoyées au registre : jamais plus de `par_minute`
    sur une minute glissante, et un espacement régulier entre deux requêtes.

    Les heures des requêtes de la dernière minute et le compte du jour sont
    gardés par `memoire` (si elle est branchée) : un redémarrage du serveur ne
    remet pas le compteur à zéro. Rien d'autre n'est gardé (ni adresse, ni
    société demandée).
    """

    FENETRE = 60.0

    def __init__(self, par_minute: float, horloge=time.time, dormir=time.sleep, memoire=None):
        self.par_minute = int(par_minute)
        self.intervalle = 60.0 / par_minute
        self._horloge, self._dormir = horloge, dormir
        self._fenetre: deque[float] = deque()
        self._prochain = 0.0
        self._verrou = threading.Lock()
        self.jour, self.aujourd_hui, self.refus = self._jour(self._horloge()), 0, 0
        self.total = 0  # depuis le démarrage : sert à compter les requêtes d'une consultation
        self.memoire = None
        if memoire is not None:
            self.brancher(memoire)

    def _jour(self, t: float) -> str:
        return datetime.fromtimestamp(t, timezone.utc).date().isoformat()

    def brancher(self, memoire) -> None:
        """Reprend l'état gardé (requêtes de la dernière minute, compte du jour)."""
        self.memoire = memoire
        try:
            e = memoire.charger() or {}
        except Exception:
            e = {}
        maintenant = self._horloge()
        with self._verrou:
            self._fenetre = deque(t for t in sorted(e.get("fenetre") or []) if t > maintenant - self.FENETRE)
            if self._fenetre:
                self._prochain = self._fenetre[-1] + self.intervalle
            if e.get("jour") == self._jour(maintenant):
                self.jour, self.aujourd_hui, self.refus = e["jour"], e.get("aujourd_hui", 0), e.get("refus", 0)

    def _sauver(self) -> None:
        if self.memoire is not None:
            try:
                self.memoire.sauver({"fenetre": list(self._fenetre), "jour": self.jour,
                                     "aujourd_hui": self.aujourd_hui, "refus": self.refus})
            except Exception:
                pass  # le compteur en mémoire continue de protéger

    def _purger(self, maintenant: float) -> None:
        while self._fenetre and self._fenetre[0] <= maintenant - self.FENETRE:
            self._fenetre.popleft()
        jour = self._jour(maintenant)
        if jour != self.jour:
            self.jour, self.aujourd_hui, self.refus = jour, 0, 0

    def attendre(self) -> None:
        """Bloque jusqu'à ce qu'une requête soit permise, puis la compte."""
        with self._verrou:
            while True:
                maintenant = self._horloge()
                self._purger(maintenant)
                attente = self._prochain - maintenant
                if len(self._fenetre) >= self.par_minute:
                    attente = max(attente, self._fenetre[0] + self.FENETRE - maintenant)
                if attente <= 0:
                    break
                self._dormir(attente)
            self._fenetre.append(maintenant)
            self._prochain = maintenant + self.intervalle
            self.aujourd_hui += 1
            self.total += 1
            self._sauver()

    def noter_refus(self) -> None:
        with self._verrou:
            self.refus += 1
            self._sauver()

    def etat(self) -> dict:
        with self._verrou:
            self._purger(self._horloge())
            return {"derniere_minute": len(self._fenetre), "max_par_minute": self.par_minute,
                    "aujourd_hui": self.aujourd_hui, "refus_aujourd_hui": self.refus, "jour": self.jour}


class Client:
    def __init__(self, base: str, utilisateur: str, mot_de_passe: str, limiteur: Limiteur,
                 delai: float = 60.0):
        self.base = base.rstrip("/")
        self._identifiants = {"username": utilisateur, "password": mot_de_passe}
        self.limiteur = limiteur
        self.delai = delai
        self._jeton: str | None = None

    @classmethod
    def depuis_environnement(cls, base: str, par_minute: float) -> "Client | None":
        """None si les identifiants ne sont pas configurés."""
        u, m = os.environ.get("INPI_UTILISATEUR"), os.environ.get("INPI_MOT_DE_PASSE")
        if not u or not m:
            return None
        return cls(base, u, m, Limiteur(par_minute))

    def _requete(self, methode: str, chemin: str, corps: dict | None = None,
                 jeton: bool = True) -> tuple[bytes, str]:
        self.limiteur.attendre()
        entetes = {"User-Agent": AGENT, "Accept": "application/json, application/pdf"}
        donnees = None
        if corps is not None:
            donnees = json.dumps(corps).encode()
            entetes["Content-Type"] = "application/json"
        if jeton:
            entetes["Authorization"] = f"Bearer {self._jeton}"
        r = urllib.request.Request(self.base + chemin, data=donnees, method=methode, headers=entetes)
        try:
            with urllib.request.urlopen(r, timeout=self.delai) as rep:
                return rep.read(), rep.headers.get("Content-Type", "")
        except urllib.error.HTTPError as e:
            # le corps peut citer la requête : on ne garde que le statut
            if e.code == 429:
                self.limiteur.noter_refus()
                raise QuotaDepasse(429, "quota journalier de l'INPI dépassé") from None
            raise ErreurRegistre(e.code, f"réponse du registre pour {chemin.split('?')[0]}") from None
        except (urllib.error.URLError, TimeoutError, OSError) as e:
            raise ErreurRegistre(0, f"registre injoignable ({type(e).__name__})") from None

    def _connecter(self) -> None:
        corps, _ = self._requete("POST", "/sso/login", self._identifiants, jeton=False)
        jeton = json.loads(corps or b"{}").get("token")
        if not jeton:
            raise ErreurRegistre(0, "connexion au registre refusée (pas de jeton)")
        self._jeton = jeton

    def _appel(self, chemin: str) -> tuple[bytes, str]:
        if not self._jeton:
            self._connecter()
        try:
            return self._requete("GET", chemin)
        except ErreurRegistre as e:
            if e.code != 401:
                raise
            self._connecter()  # jeton expiré
            return self._requete("GET", chemin)

    def json(self, chemin: str):
        corps, _ = self._appel(chemin)
        return json.loads(corps)

    def octets(self, chemin: str) -> bytes:
        corps, _ = self._appel(chemin)
        return corps

    # --- points d'accès utilisés ---

    def fiche(self, siren: str) -> dict:
        return self.json(f"/companies/{urllib.parse.quote(siren)}")

    def documents(self, siren: str) -> dict:
        return self.json(f"/companies/{urllib.parse.quote(siren)}/attachments")

    def pdf_acte(self, identifiant: str) -> bytes:
        return self.octets(f"/actes/{urllib.parse.quote(identifiant)}/download")

    def pdf_bilan(self, identifiant: str) -> bytes:
        return self.octets(f"/bilans/{urllib.parse.quote(identifiant)}/download")
