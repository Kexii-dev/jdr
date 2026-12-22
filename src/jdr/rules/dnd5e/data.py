"""Données du SRD 5.2.1, lues depuis `data/srd52/*.json`.

Ces fichiers sont générés par `scripts/import_srd.py`. Les noms y sont en
anglais ; les noms français viennent des fichiers de traduction (`label`).
"""

import json
from functools import cache
from importlib import resources
from typing import Any

from pydantic import BaseModel, ConfigDict

from jdr.core.identity import Gender
from jdr.ext import merged_data
from jdr.i18n import gendered, t


class _Data(BaseModel):
    model_config = ConfigDict(frozen=True)

    id: str
    name: str


class ClassData(_Data):
    hit_die: int
    saving_throws: list[str]
    armor: list[str]
    weapons: list[str]
    skill_choices: list[str]
    skill_count: int
    spellcasting_ability: str | None


class SpeciesData(_Data):
    size: str
    speed: int
    traits: list[str]


class BackgroundData(_Data):
    ability_options: list[str]
    skills: list[str]
    feat: str | None


class WeaponData(_Data):
    category: str
    kind: str
    damage: str | None
    damage_type: str | None
    versatile_damage: str | None
    normal_range: int | None
    long_range: int | None
    properties: list[str]
    mastery: str | None
    weight: float
    cost_gp: float
    ammo: str | None = None  # munition consommée à chaque tir (armes à feu)
    misfire: bool = False  # s'enraye sur un 1 naturel


class ArmorData(_Data):
    category: str
    base_ac: int
    add_dex: bool
    max_dex: int | None
    strength: int | None
    stealth_disadvantage: bool
    weight: float
    cost_gp: float
    pressure: int = 0  # armure à vapeur : rounds de pression d'une cellule
    boost: int = 0  # dégâts en plus au corps à corps tant qu'elle est sous pression


class GearData(_Data):
    category: str
    weight: float
    cost_gp: float


class ConsumableData(_Data):
    """Objet qui s'utilise une fois (potions de soins du SRD 5.2)."""

    category: str
    dice: str
    cost_gp: float


class SpellData(_Data):
    level: int
    school: str | None
    classes: list[str]
    casting_time: str | None
    range_kind: str | None
    range: int | None
    components: list[str]
    concentration: bool
    ritual: bool
    duration: str | None
    description: str


class MonsterAction(BaseModel):
    model_config = ConfigDict(frozen=True)

    id: str
    name: str
    kind: str
    attack: str | None
    to_hit: int | None
    reach: int | None
    normal_range: int | None
    long_range: int | None
    damage: str | None
    damage_type: str | None
    description: str


class MonsterData(_Data):
    size: str | None
    creature_type: str | None
    ac: int | None
    hp: int | None
    hit_dice: str | None
    speed: int | None
    abilities: dict[str, int]
    initiative: int | None
    cr: float | None
    xp: int | None
    actions: list[MonsterAction]
    footprint: tuple[int, int] | None = None  # cases occupées (machines, véhicules)


def _load[D: _Data](name: str, model: type[D], folder: str = "srd52") -> dict[str, D]:
    base = resources.files("jdr.rules.dnd5e").joinpath("data")
    raw = (base.joinpath(folder) if folder else base).joinpath(f"{name}.json")
    rows = [model.model_validate(r) for r in json.loads(raw.read_text("utf-8"))]
    return {r.id: r for r in rows}


class Srd(BaseModel):
    model_config = ConfigDict(frozen=True)

    classes: dict[str, ClassData]
    species: dict[str, SpeciesData]
    backgrounds: dict[str, BackgroundData]
    weapons: dict[str, WeaponData]
    armor: dict[str, ArmorData]
    gear: dict[str, GearData]
    consumables: dict[str, ConsumableData]
    spells: dict[str, SpellData]
    monsters: dict[str, MonsterData]

    def item(self, item_id: str) -> WeaponData | ArmorData | GearData | ConsumableData | None:
        return (
            self.weapons.get(item_id)
            or self.armor.get(item_id)
            or self.gear.get(item_id)
            or self.consumables.get(item_id)
        )


_EXTRA: dict[str, type[_Data]] = {
    "weapons": WeaponData,
    "armor": ArmorData,
    "gear": GearData,
    "consumables": ConsumableData,
    "monsters": MonsterData,
}


@cache
def srd() -> Srd:
    """Données du SRD, complétées par celles des extensions (toujours chargées)."""
    tables: dict[str, dict[str, Any]] = {
        "classes": _load("classes", ClassData),
        "species": _load("species", SpeciesData),
        "backgrounds": _load("backgrounds", BackgroundData),
        "weapons": _load("weapons", WeaponData),
        "armor": _load("armor", ArmorData),
        "gear": _load("gear", GearData),
        "consumables": _load("consumables", ConsumableData, folder=""),
        "spells": _load("spells", SpellData),
        "monsters": _load("monsters", MonsterData),
    }
    for extra in merged_data("dnd5e"):
        for key, model in _EXTRA.items():
            rows = [model.model_validate(r) for r in extra.get(key, [])]
            tables[key] = {**tables[key], **{r.id: r for r in rows}}
        # Règles ajoutées à des armes du SRD (munitions, enrayement des armes à feu).
        for weapon_id, rules in extra.get("weapon_rules", {}).items():
            tables["weapons"][weapon_id] = tables["weapons"][weapon_id].model_copy(update=rules)
    return Srd(**tables)


def gendered_label(kind: str, item_id: str, gender: Gender | None) -> str:
    """Nom accordé au genre du personnage (« Guerrière », « Naine »)."""
    return gendered(f"dnd5e.{kind}.{item_id}", gender)


def label(kind: str, item_id: str, fallback: str | None = None, locale: str = "fr") -> str:
    """Nom affiché : la traduction si elle existe, sinon le nom anglais du SRD."""
    key = f"dnd5e.{kind}.{item_id}"
    text = t(key, locale)
    return (fallback or item_id) if text == key else text
