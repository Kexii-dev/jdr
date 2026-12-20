"""Événements du système d100."""

from pydantic import Field

from jdr.core.events import Event, register_event


@register_event("d100.character_created")
class CharacterCreated(Event):
    character_id: str
    player_id: str | None
    name: str
    origin: str = Field(description="Origine (d'où vient le personnage)")
    vocation: str = Field(description="Vocation (ce qu'il fait de sa vie)")
    characteristics: dict[str, int]
    skills: dict[str, int] = Field(description="Palier de chaque compétence apprise (1 à 3)")
    wounds_max: int
    reprieve: int = Field(description="Points de sursis")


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


@register_event("d100.item_given")
class ItemGiven(Event):
    character_id: str
    item_id: str
    quantity: int = 1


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
