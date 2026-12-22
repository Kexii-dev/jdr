"""Capacités de soin des classes (SRD 5.2), avec leurs utilisations limitées.

Volontairement restreint aux soins : Second souffle (guerrier), Imposition des
mains (paladin), et les sorts Soins et Mot de guérison des lanceurs de sorts
qui les connaissent. Les sorts dépensent des emplacements de niveau 1, partagés.
Un repos court rend une utilisation du Second souffle ; un repos long rend tout.
"""

from dataclasses import dataclass
from typing import Literal

from jdr.rules.dnd5e.character import Character
from jdr.rules.dnd5e.combat.model import FEET_PER_CELL
from jdr.rules.dnd5e.data import srd

Timing = Literal["action", "bonus"]


@dataclass(frozen=True)
class HealFeature:
    feature_id: str
    label: str
    classes: frozenset[str]
    timing: Timing
    reach_feet: int  # 0 : soi-même seulement
    resource: str  # compteur d'utilisations dépensé
    help: str


FEATURES: dict[str, HealFeature] = {
    f.feature_id: f
    for f in (
        HealFeature(
            "second_wind",
            "Second souffle",
            frozenset({"fighter"}),
            "bonus",
            0,
            "second_wind",
            "Action bonus : tu reprends ton souffle et regagnes 1d10 + ton niveau en PV.",
        ),
        HealFeature(
            "lay_on_hands",
            "Imposition des mains",
            frozenset({"paladin"}),
            "bonus",
            FEET_PER_CELL,
            "lay_on_hands",
            "Action bonus, au contact : tu puises dans une réserve de 5 PV par niveau "
            "pour soigner jusqu'à 5 PV.",
        ),
        HealFeature(
            "cure_wounds",
            "Soins",
            frozenset({"bard", "cleric", "druid", "paladin", "ranger"}),
            "action",
            FEET_PER_CELL,
            "spell_slots",
            "Sort, une action, au contact : rend 2d8 + ta caractéristique d'incantation en PV. "
            "Dépense un emplacement de sort.",
        ),
        HealFeature(
            "healing_word",
            "Mot de guérison",
            frozenset({"bard", "cleric", "druid"}),
            "bonus",
            60,
            "spell_slots",
            "Sort, action bonus, jusqu'à 12 cases : rend 2d4 + ta caractéristique "
            "d'incantation en PV. Dépense un emplacement de sort.",
        ),
    )
}


@dataclass(frozen=True)
class Cantrip:
    """Sort mineur d'attaque : lancé à volonté, sur un jet d'attaque de sort."""

    spell_id: str
    die: int
    damage_type: str
    reach_feet: int

    def dice(self, level: int) -> str:
        """Un dé de plus aux niveaux 5, 11 et 17."""
        return f"{1 + sum(level >= step for step in (5, 11, 17))}d{self.die}"


# Seuls les sorts mineurs à jet d'attaque ; ceux à sauvegarde ne sont pas encore gérés.
CANTRIPS: dict[str, Cantrip] = {
    "druid": Cantrip("produce-flame", 8, "fire", 60),
    "sorcerer": Cantrip("fire-bolt", 10, "fire", 120),
    "warlock": Cantrip("eldritch-blast", 10, "force", 120),
    "wizard": Cantrip("fire-bolt", 10, "fire", 120),
}

LAY_ON_HANDS_CHUNK = 5
FULL_CASTERS = frozenset({"bard", "cleric", "druid", "sorcerer", "wizard"})


def spell_slots(c: Character) -> int:
    """Emplacements de sort de niveau 1 (tableaux des classes SRD 5.2)."""
    if c.class_id in FULL_CASTERS:
        return 2 if c.level == 1 else 3 if c.level == 2 else 4
    if c.class_id in ("paladin", "ranger"):
        return 2 if c.level <= 2 else 3 if c.level <= 4 else 4
    return 0


def capacity(c: Character, resource: str) -> int:
    if resource == "second_wind":
        return 2 if c.level < 4 else 3 if c.level < 10 else 4
    if resource == "lay_on_hands":
        return 5 * c.level
    if resource == "spell_slots":
        return spell_slots(c)
    return 0


def remaining(c: Character, resource: str) -> int:
    return max(0, capacity(c, resource) - c.spent.get(resource, 0))


def features_of(c: Character) -> list[HealFeature]:
    return [f for f in FEATURES.values() if c.class_id in f.classes]


def heal_cost(feature: HealFeature) -> int:
    return LAY_ON_HANDS_CHUNK if feature.feature_id == "lay_on_hands" else 1


def usable(c: Character, feature: HealFeature) -> bool:
    left = remaining(c, feature.resource)
    return left >= 1 if feature.feature_id == "lay_on_hands" else left >= heal_cost(feature)


def heal_dice(c: Character, feature: HealFeature) -> str | None:
    """Dés de soin ; None pour l'Imposition des mains (montant fixe tiré de la réserve)."""
    ability = srd().classes[c.class_id].spellcasting_ability
    mod = c.mod(ability) if ability else 0
    match feature.feature_id:
        case "second_wind":
            return f"1d10+{c.level}"
        case "cure_wounds":
            return f"2d8{mod:+d}"
        case "healing_word":
            return f"2d4{mod:+d}"
    return None


def uses_label(c: Character, feature: HealFeature) -> str:
    left = remaining(c, feature.resource)
    if feature.resource == "lay_on_hands":
        return f"réserve {left}/{capacity(c, feature.resource)} PV"
    if feature.resource == "spell_slots":
        return f"{left} emplacement{'s' if left > 1 else ''}"
    return f"{left} utilisation{'s' if left > 1 else ''}"
