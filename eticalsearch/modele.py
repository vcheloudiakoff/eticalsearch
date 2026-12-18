"""Modèle de données d'Eticalsearch.

Quatre objets, sans plus : Entite, Lien, Fait, Source. Chaque Lien et chaque
Fait porte l'identifiant de sa source et la date des données ; aucune valeur
n'est inventée quand la source ne la donne pas (champ à None).

Voir docs/modele-de-donnees.md pour le détail et les choix.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field

GENRES = ("media", "organisation", "personne", "marque", "produit")

# Natures de lien. « contrôle » et « participation » n'ont en général pas de
# pourcentage : la part reste inconnue (None), jamais 100 % par défaut.
NATURES = ("capital", "controle", "participation", "marque")

THEMES = ("capital", "origine", "social", "environnement", "sanitaire", "juridique")


@dataclass
class Source:
    id: str                    # ex. "mdiplo"
    nom: str
    producteur: str
    url: str                   # page de présentation du jeu de données
    licence: str               # ex. "ODC-By-1.0"
    licence_url: str
    attribution: str           # texte à afficher avec chaque donnée
    date_donnees: str          # date de la version des données (ISO 8601)
    date_consultation: str     # date et heure du téléchargement (ISO 8601)
    version: str               # commit, empreinte SHA-256 du fichier…
    url_telechargement: str
    note: str | None = None    # précision factuelle sur la date ou le contenu

    def vers_dict(self) -> dict:
        return asdict(self)


@dataclass
class Entite:
    id: str                    # "<genre>:<slug du nom>", stable d'un import à l'autre
    nom: str
    genre: str
    alias: list[str] = field(default_factory=list)
    identifiants: dict[str, str] = field(default_factory=dict)  # qid, siren, lei, ean
    attributs: dict[str, dict] = field(default_factory=dict)    # {source: {clé: valeur}}
    sources: list[str] = field(default_factory=list)

    def __post_init__(self) -> None:
        if self.genre not in GENRES:
            raise ValueError(f"genre inconnu : {self.genre!r}")

    def vers_dict(self) -> dict:
        return asdict(self)


@dataclass
class Lien:
    """« de » détient ou contrôle « vers ».

    La part est un intervalle [part_min, part_max] en pourcentage :
    « égal à 40 % » → [40, 40], « supérieur à 50 % » → [50, 100],
    « inférieur à 10 % » → [0, 10], part non chiffrée → [None, None].
    Le texte d'origine est conservé (qualificatif, valeur_brute).
    """

    id: str
    de: str
    vers: str
    nature: str
    part_min: float | None
    part_max: float | None
    qualificatif: str          # tel qu'écrit dans la source
    valeur_brute: str          # tel qu'écrit dans la source
    date: str                  # date des données de la source
    source: str
    ids_source: list[str] = field(default_factory=list)  # identifiants de ligne d'origine
    # part plausible au-delà de la part prouvée, sous une condition dite dans
    # `remarque` (ex. « si aucun titre n'a été cédé depuis ») ; jamais utilisée
    # dans les calculs de chaîne
    part_possible: float | None = None
    remarque: str | None = None    # écart ou réserve à afficher avec le lien

    def __post_init__(self) -> None:
        if self.nature not in NATURES:
            raise ValueError(f"nature inconnue : {self.nature!r}")
        if (self.part_min is None) != (self.part_max is None):
            raise ValueError("part_min et part_max sont soit tous deux connus, soit tous deux inconnus")
        if self.part_min is not None:
            if not 0 <= self.part_min <= self.part_max <= 100:
                raise ValueError(f"part hors de [0, 100] : {self.part_min}–{self.part_max}")

    def vers_dict(self) -> dict:
        return asdict(self)


@dataclass
class Fait:
    """Une affirmation datée et sourcée sur une entité, conservée telle quelle.

    `references` liste les entités que le texte désigne, d'après
    config/rapprochements.yaml (relu à la main) ; un libellé sans
    correspondance reste avec entite=None.
    """

    id: str
    entite: str
    theme: str
    nature: str                # ex. "proprietaire_final"
    date: str
    texte: str
    source: str
    references: list[dict] = field(default_factory=list)  # [{"libelle": ..., "entites": [...]}]
    url: str | None = None     # lien vers le document source (ex. annonce BODACC)

    def __post_init__(self) -> None:
        if self.theme not in THEMES:
            raise ValueError(f"thème inconnu : {self.theme!r}")

    def vers_dict(self) -> dict:
        return asdict(self)
