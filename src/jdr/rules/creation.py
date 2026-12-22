"""Création libre d'un personnage : ce que le téléphone affiche et ce qu'il renvoie.

Chaque système de règles décrit ses choix dans un même format (`CreationForm`) ;
le téléphone les présente étape par étape sans connaître les règles, puis renvoie
un `HeroDraft` que le système valide entièrement avant de créer le personnage.
"""

from collections.abc import Iterable, Mapping
from typing import Protocol

from pydantic import BaseModel, ConfigDict, Field, field_validator

from jdr.core.appearance import Appearance
from jdr.core.game import CommandError
from jdr.core.identity import Gender, clean_name

HERO_PREFIX = "hero"
MAX_PARTY = 6  # personnages joués dans une même partie
STARTING_PURSE = "bourse de départ"


class _Model(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


# --- Ce que le téléphone affiche ------------------------------------------------


class SkillInfo(_Model):
    label: str
    help: str


class Picks(_Model):
    """Compétences à choisir, les plus conseillées d'abord."""

    title: str
    count: int
    options: list[str]


class Suggestion(_Model):
    """Réglages conseillés quand on prend cette option."""

    choices: dict[str, str] = {}
    stats: dict[str, int] = {}


class Option(_Model):
    id: str
    labels: dict[Gender, str]
    detail: str = Field(default="", description="Résumé chiffré, sous le nom")
    help: str = ""
    grants: list[str] = Field(default=[], description="Compétences données d'office")
    picks: Picks | None = None
    bonuses: list[dict[str, int]] = Field(
        default=[], description="Répartitions possibles du bonus de caractéristiques"
    )
    suggested: Suggestion = Suggestion()


class Step(_Model):
    key: str
    title: str
    hint: str
    options: list[Option]


class StatRow(_Model):
    id: str
    label: str
    help: str


class Stats(_Model):
    """Caractéristiques réparties par achat de points."""

    hint: str
    rows: list[StatRow]
    step: int
    costs: dict[int, int] = Field(description="Points que coûte chaque valeur permise")
    budget: int
    notes: dict[int, str] = Field(default={}, description="Précision par valeur finale (« +3 »)")


class CreationForm(_Model):
    steps: list[Step]
    stats: Stats
    skills: dict[str, SkillInfo]


# --- Ce que le téléphone renvoie ------------------------------------------------


class HeroDraft(_Model):
    name: str
    gender: Gender
    appearance: Appearance | None = None
    choices: dict[str, str]
    stats: dict[str, int]
    bonus: dict[str, int] = {}
    skills: dict[str, list[str]] = Field(default={}, description="Compétences prises, par étape")

    @field_validator("name")
    @classmethod
    def _clean(cls, name: str) -> str:
        return clean_name(name)

    def choice(self, key: str) -> str:
        try:
            return self.choices[key]
        except KeyError as exc:
            raise CommandError("Il manque un choix pour créer ce personnage.") from exc


# --- Aides ------------------------------------------------------------------------


class _Owned(Protocol):
    @property
    def player_id(self) -> str | None: ...


def in_play[C: _Owned](characters: Iterable[C]) -> list[C]:
    """Les personnages de l'histoire : ceux qu'un joueur a pris.

    Les prétirés restés libres attendent en coulisse. Si personne n'a encore pris de
    personnage (démo lancée depuis l'écran commun), tous comptent.
    """
    everyone = list(characters)
    return [c for c in everyone if c.player_id is not None] or everyone


def new_hero_id(characters: Mapping[str, object], purses: Mapping[str, int]) -> str:
    """Identifiant neuf, jamais celui d'un personnage abandonné (sa bourse en garde trace)."""
    n = 1
    while f"{HERO_PREFIX}{n}" in characters or f"{HERO_PREFIX}{n}" in purses:
        n += 1
    return f"{HERO_PREFIX}{n}"


def is_created(character_id: str) -> bool:
    """Personnage créé par un joueur (et non prétiré)."""
    return character_id.startswith(HERO_PREFIX)
