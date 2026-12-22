"""Événements du système 5e."""

from typing import Literal

from pydantic import Field

from jdr.core.events import Event, register_event
from jdr.core.identity import Gender


@register_event("dnd5e.character_created")
class CharacterCreated(Event):
    character_id: str
    player_id: str | None
    name: str
    gender: Gender | None = None
    class_id: str
    species_id: str
    background_id: str
    level: int = 1
    base_scores: dict[str, int]
    ability_bonus: dict[str, int] = Field(description="Bonus de l'historique (+2/+1 ou +1/+1/+1)")
    skills: list[str]
    hp_max: int


@register_event("dnd5e.item_given")
class ItemGiven(Event):
    character_id: str
    item_id: str
    quantity: int = 1
    starting: bool = Field(default=False, description="Équipement de départ, tu dans le récit")


@register_event("dnd5e.item_removed")
class ItemRemoved(Event):
    character_id: str
    item_id: str
    quantity: int = 1


@register_event("dnd5e.item_equipped")
class ItemEquipped(Event):
    character_id: str
    item_id: str


@register_event("dnd5e.item_unequipped")
class ItemUnequipped(Event):
    character_id: str
    item_id: str


@register_event("dnd5e.check_made")
class CheckMade(Event):
    """Jet de caractéristique, de compétence ou de sauvegarde, avec son résultat."""

    character_id: str
    kind: Literal["ability", "skill", "save"]
    ability: str
    skill: str | None = None
    bonus: int
    total: int
    dc: int | None = None
    success: bool | None = None
    natural: int = Field(description="Le d20 retenu")


@register_event("dnd5e.character_released")
class CharacterReleased(Event):
    """Un joueur rend son personnage : un prétiré redevient libre, un personnage créé s'efface."""

    character_id: str
    removed: bool


@register_event("dnd5e.character_claimed")
class CharacterClaimed(Event):
    """Un joueur prend le contrôle d'un personnage (prétiré ou libéré)."""

    character_id: str
    player_id: str


@register_event("dnd5e.item_used")
class ItemUsed(Event):
    """Un objet à usage unique est consommé ; en combat, il prend l'action bonus."""

    character_id: str
    item_id: str
    target_id: str


@register_event("dnd5e.healed")
class Healed(Event):
    character_id: str
    amount: int
    hp_after: int
    by_id: str
    source: str = Field(description="Objet ou effet qui soigne")


@register_event("dnd5e.xp_gained")
class XpGained(Event):
    character_id: str
    amount: int
    total: int
    reason: str = ""


@register_event("dnd5e.level_gained")
class LevelGained(Event):
    character_id: str
    level: int
    hp_gain: int


@register_event("dnd5e.ability_used")
class AbilityUsed(Event):
    """Une capacité limitée est utilisée (soins de classe)."""

    character_id: str
    feature_id: str
    target_id: str
    resource: str
    cost: int
    timing: Literal["action", "bonus"]


@register_event("dnd5e.rested")
class Rested(Event):
    """Repos du groupe : court (Second souffle) ou long (tout, et PV au maximum)."""

    kind: Literal["short", "long"]
