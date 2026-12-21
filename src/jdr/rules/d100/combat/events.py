"""Événements du combat d100."""

from typing import Literal

from pydantic import Field

from jdr.core.events import Event, register_event
from jdr.core.grid import Cell, Decor
from jdr.rules.d100.combat.model import Fighter, Injury, Team


@register_event("d100.encounter_started")
class EncounterStarted(Event):
    width: int
    height: int
    walls: list[Cell]
    fighters: list[Fighter]
    order: list[str]
    decor: list[Decor] = Field(default_factory=list)


@register_event("d100.turn_started")
class TurnStarted(Event):
    fighter_id: str
    round: int
    turn: int


@register_event("d100.moved")
class Moved(Event):
    fighter_id: str
    path: list[Cell]


@register_event("d100.stance_taken")
class StanceTaken(Event):
    """Action sans attaque : viser, se défendre, courir."""

    fighter_id: str
    stance: Literal["aim", "defend", "run", "reload", "pressurize"]


@register_event("d100.attack_resolved")
class AttackResolved(Event):
    attacker_id: str
    target_id: str
    weapon: str
    roll: int
    target_value: int
    success: bool
    margin: int
    defence: Literal["dodge", "parry", "none"] = "none"
    defence_roll: int | None = None
    defence_value: int | None = None
    defence_success: bool | None = None
    hit: bool
    location: str | None = None
    damage: int = 0
    wounds_after: int | None = None
    jammed: bool = Field(default=False, description="L'arme s'enraye (fiasco)")


@register_event("d100.fighter_down")
class FighterDown(Event):
    fighter_id: str
    dead: bool = False
    injury: Injury | None = None


@register_event("d100.encounter_ended")
class EncounterEnded(Event):
    winner: Team


@register_event("d100.weapon_drawn")
class WeaponDrawn(Event):
    """Le combattant prend une autre de ses armes en main (sans action)."""

    fighter_id: str
    weapon: str


@register_event("d100.pressure_changed")
class PressureChanged(Event):
    """Pression d'une armure à vapeur : baisse à chaque tour, surchauffe, recharge."""

    fighter_id: str
    pressure: int
    reason: Literal["tick", "overheat", "refill"] = "tick"
