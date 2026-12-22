"""Événements du système d100."""

from typing import Literal

from pydantic import Field

from jdr.core.events import Event, register_event
from jdr.core.identity import Gender


@register_event("d100.character_created")
class CharacterCreated(Event):
    character_id: str
    player_id: str | None
    name: str
    gender: Gender | None = None
    origin: str = Field(description="Origine (d'où vient le personnage)")
    vocation: str = Field(description="Vocation (ce qu'il fait de sa vie)")
    characteristics: dict[str, int]
    skills: dict[str, int] = Field(description="Palier de chaque compétence apprise (1 à 3)")
    wounds_max: int
    reprieve: int = Field(description="Points de sursis")


@register_event("d100.character_released")
class CharacterReleased(Event):
    """Un joueur rend son personnage : un prétiré redevient libre, un personnage créé s'efface."""

    character_id: str
    removed: bool


@register_event("d100.character_claimed")
class CharacterClaimed(Event):
    character_id: str
    player_id: str


@register_event("d100.test_made")
class TestMade(Event):
    """Un test au d100 et son résultat."""

    __test__ = False  # pas un test pytest

    character_id: str
    characteristic: str
    skill: str | None = None
    difficulty: str = "normal"
    target: int
    roll: int
    success: bool
    margin: int
    double: bool = False
    reroll: bool = Field(default=False, description="Relance payée d'un point de sursis")


@register_event("d100.item_given")
class ItemGiven(Event):
    character_id: str
    item_id: str
    quantity: int = 1
    starting: bool = Field(default=False, description="Équipement de départ, tu dans le récit")


@register_event("d100.item_removed")
class ItemRemoved(Event):
    character_id: str
    item_id: str
    quantity: int = 1


@register_event("d100.item_equipped")
class ItemEquipped(Event):
    character_id: str
    item_id: str
    equipped: bool = True


@register_event("d100.dread_gained")
class DreadGained(Event):
    """L'horreur ronge le personnage ; au seuil, elle laisse un trouble durable."""

    character_id: str
    amount: int
    total: int
    trouble: str | None = None


@register_event("d100.taint_gained")
class TaintGained(Event):
    """Les ténèbres marquent le personnage ; tous les 5 points, un stigmate."""

    character_id: str
    amount: int
    total: int
    stigma: str | None = None


@register_event("d100.reprieve_spent")
class ReprieveSpent(Event):
    character_id: str
    reason: Literal["death", "reroll"]


@register_event("d100.item_used")
class ItemUsed(Event):
    """Un objet à usage unique est consommé ; en combat, il prend l'action."""

    character_id: str
    item_id: str
    target_id: str


@register_event("d100.healed")
class Healed(Event):
    character_id: str
    amount: int
    wounds_after: int
    by_id: str
    source: str


@register_event("d100.dread_eased")
class DreadEased(Event):
    character_id: str
    amount: int
    dread_after: int
    by_id: str
    source: str


@register_event("d100.talent_used")
class TalentUsed(Event):
    """Un talent de vocation est utilisé ; en combat, il prend l'action."""

    character_id: str
    talent_id: str
    target_id: str


@register_event("d100.rested")
class Rested(Event):
    """Repos du groupe : les talents reviennent ; une nuit rend aussi des Blessures."""

    kind: Literal["short", "long"]


@register_event("d100.xp_gained")
class XpGained(Event):
    character_id: str
    amount: int
    reason: str = ""


@register_event("d100.advanced")
class Advanced(Event):
    """Expérience dépensée : un rang de compétence ou +5 à une caractéristique."""

    character_id: str
    kind: Literal["skill", "characteristic"]
    key: str
    cost: int
    wounds_gain: int = 0
