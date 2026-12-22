"""Accès administrateur, décidé le 22/12/2026 (docs/PLAN.md).

Un mot de passe que seul l'administrateur connaît, distinct de celui qui
protège le site. Le serveur n'en garde que l'empreinte (scrypt, avec sel),
lue dans l'environnement : ADMIN_EMPREINTE. Sans elle, l'administration est
fermée.

Générer l'empreinte (le mot de passe est demandé, jamais affiché) :

    python -m eticalsearch.admin

puis copier la ligne affichée dans `.env` (jamais dans le dépôt).

Après connexion, une session tirée au hasard, gardée en mémoire seulement :
un redémarrage oblige à se reconnecter. Trop de mauvais mots de passe en
peu de temps : connexion refusée un moment, pour tout le monde (aucune
adresse n'est enregistrée).
"""

from __future__ import annotations

import base64
import getpass
import hashlib
import hmac
import secrets
import sys
import threading
import time
from collections import deque

# 16 Mio de mémoire par calcul (128 × n × r) : lent à deviner, rapide à vérifier
N, R, P = 2**14, 8, 1


def _b64(x: bytes) -> str:
    return base64.urlsafe_b64encode(x).decode().rstrip("=")


def _de_b64(x: str) -> bytes:
    return base64.urlsafe_b64decode(x + "=" * (-len(x) % 4))


def empreinte(mot_de_passe: str, sel: bytes | None = None) -> str:
    """« scrypt:n:r:p:sel:empreinte ». Ni « $ » ni espace : la ligne se copie
    telle quelle dans `.env` (docker compose y interprète les « $ »)."""
    sel = sel or secrets.token_bytes(16)
    h = hashlib.scrypt(mot_de_passe.encode(), salt=sel, n=N, r=R, p=P, dklen=32)
    return f"scrypt:{N}:{R}:{P}:{_b64(sel)}:{_b64(h)}"


def verifier(mot_de_passe: str, emp: str) -> bool:
    try:
        algo, n, r, p, sel, h = emp.strip().split(":")
        if algo != "scrypt":
            return False
        calcul = hashlib.scrypt(mot_de_passe.encode(), salt=_de_b64(sel), n=int(n), r=int(r), p=int(p),
                                dklen=len(_de_b64(h)), maxmem=256 * 1024 * 1024)
        return hmac.compare_digest(calcul, _de_b64(h))
    except (ValueError, TypeError):
        return False


class TropDEssais(Exception):
    def __init__(self, attendre_s: int):
        super().__init__(f"trop d'essais : réessayer dans {attendre_s} s")
        self.attendre_s = attendre_s


class Acces:
    DUREE_S = 12 * 3600      # durée d'une session
    ESSAIS = 5               # mauvais mots de passe permis…
    FENETRE_S = 15 * 60      # … sur cette durée

    def __init__(self, emp: str | None, horloge=time.monotonic):
        self.empreinte = (emp or "").strip() or None
        self._horloge = horloge
        self._sessions: dict[str, float] = {}   # jeton → fin de validité
        self._echecs: deque[float] = deque()
        self._verrou = threading.Lock()

    @property
    def ouvert(self) -> bool:
        return self.empreinte is not None

    def connecter(self, mot_de_passe: str) -> str | None:
        """Jeton de session, ou None si le mot de passe est faux."""
        if not self.ouvert:
            return None
        with self._verrou:
            t = self._horloge()
            while self._echecs and self._echecs[0] <= t - self.FENETRE_S:
                self._echecs.popleft()
            if len(self._echecs) >= self.ESSAIS:
                raise TropDEssais(int(self._echecs[0] + self.FENETRE_S - t) + 1)
        if not verifier(mot_de_passe, self.empreinte):
            with self._verrou:
                self._echecs.append(self._horloge())
            return None
        jeton = secrets.token_urlsafe(32)
        with self._verrou:
            t = self._horloge()
            self._sessions = {j: fin for j, fin in self._sessions.items() if fin > t}
            self._sessions[jeton] = t + self.DUREE_S
        return jeton

    def valide(self, jeton: str | None) -> bool:
        if not self.ouvert or not jeton:
            return False
        with self._verrou:
            fin = self._sessions.get(jeton)
            if fin is None:
                return False
            if fin <= self._horloge():
                del self._sessions[jeton]
                return False
            return True

    def deconnecter(self, jeton: str | None) -> None:
        with self._verrou:
            self._sessions.pop(jeton or "", None)


def main() -> int:
    mdp = getpass.getpass("Mot de passe administrateur : ")
    if len(mdp) < 12:
        print("Au moins 12 caractères.", file=sys.stderr)
        return 1
    if getpass.getpass("Encore une fois : ") != mdp:
        print("Les deux saisies diffèrent.", file=sys.stderr)
        return 1
    print("Ligne à ajouter dans .env (jamais dans le dépôt) :")
    print(f"ADMIN_EMPREINTE={empreinte(mdp)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
