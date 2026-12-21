"""Données du système d100 : origines, vocations, armes, armures, matériel.

Les fichiers JSON de `data/` ne contiennent que des identifiants et des
nombres ; les noms et descriptions sont dans `locales/<langue>.json`.
"""

import json
from functools import cache
from importlib import resources
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict

from jdr.ext import merged_data

Location = Literal["head", "torso", "arms", "legs"]


class _Data(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class Origin(_Data):
    bonus: dict[str, int]
    skills: list[str]


class Vocation(_Data):
    skills: dict[str, int]
    kit: list[tuple[str, int]]
    equip: list[str]


class Weapon(_Data):
    damage: int
    reach: int  # en cases ; 1 = corps à corps
    skill: Literal["melee", "ranged"]
    qualities: list[str]
    ammo: str | None = None


class Armor(_Data):
    protection: int
    covers: list[Location]
    pressure: int = 0  # armure à vapeur : rounds de pression d'une cellule
    boost: int = 0  # bonus de Force tant qu'elle est sous pression


class Creature(_Data):
    """Adversaire : valeurs déjà calculées, pas de fiche complète."""

    melee: int
    ranged: int
    dodge: int
    str_bonus: int  # bonus de Force (dizaines)
    toughness: int  # bonus d'Endurance (dizaines)
    wounds: int
    armor: int  # partout
    weapon: str
    speed: int  # cases par déplacement
    agi: int
    xp: int = 0  # expérience rapportée à chaque survivant
    size: tuple[int, int] = (1, 1)  # cases occupées (grandes machines, véhicules)


class Consumable(_Data):
    """Effet d'un objet à usage unique : soin sur un test, soin aux dés, ou apaisement."""

    skill: str | None = None
    heal: str | None = None
    calm: int = 0


class Catalog(_Data):
    origins: dict[str, Origin]
    vocations: dict[str, Vocation]
    weapons: dict[str, Weapon]
    armor: dict[str, Armor]
    gear: list[str]
    consumables: dict[str, Consumable]
    prices: dict[str, int]
    creatures: dict[str, Creature]

    def is_item(self, item_id: str) -> bool:
        return item_id in self.weapons or item_id in self.armor or item_id in self.gear


def _load(name: str) -> object:
    path = resources.files("jdr.rules.d100").joinpath("data", name)
    return json.loads(path.read_text(encoding="utf-8"))


@cache
def catalog() -> Catalog:
    """Données du jeu, complétées par celles des extensions (toujours chargées)."""
    items = _load("items.json")
    assert isinstance(items, dict)
    raw: dict[str, Any] = {
        "origins": _load("origins.json"),
        "vocations": _load("vocations.json"),
        "creatures": _load("creatures.json"),
        **items,
    }
    for extra in merged_data("d100"):
        for key, value in extra.items():
            if key not in raw:
                continue  # données lues ailleurs (gadgets…)
            if isinstance(value, list):
                raw[key] = [*raw[key], *(v for v in value if v not in raw[key])]
            else:
                raw[key] = {**raw[key], **value}
    return Catalog.model_validate(raw)
