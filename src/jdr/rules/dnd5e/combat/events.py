"""Événements du combat."""

from typing import Literal

from pydantic import Field

from jdr.core.events import Event, register_event
from jdr.rules.dnd5e.combat.model import Cell, Combatant, Decor, Team


@register_event("dnd5e.encounter_started")
class EncounterStarted(Event):
    width: int
    height: int
    walls: list[Cell]
    combatants: list[Combatant]
    order: list[str]
    decor: list[Decor] = Field(default_factory=list)


@register_event("dnd5e.turn_started")
class TurnStarted(Event):
    combatant_id: str
    round: int


@register_event("dnd5e.moved")
class Moved(Event):
    combatant_id: str
    path: list[Cell]
    cost: int


@register_event("dnd5e.action_taken")
class ActionTaken(Event):
    combatant_id: str
    action: Literal["attack", "dash", "dodge", "disengage", "clear", "gadget", "pressurize"]


@register_event("dnd5e.attack_made")
class AttackMade(Event):
    attacker_id: str
    target_id: str
    weapon: str
    natural: int
    bonus: int
    total: int
    target_ac: int
    hit: bool
    critical: bool
    opportunity: bool = False


@register_event("dnd5e.weapon_jammed")
class WeaponJammed(Event):
    """Une arme s'enraye (1 naturel) ; `jammed=False` : elle est remise en état."""

    combatant_id: str
    weapon: str
    jammed: bool = True


@register_event("dnd5e.damage_dealt")
class DamageDealt(Event):
    target_id: str
    amount: int
    damage_type: str | None
    hp_after: int


@register_event("dnd5e.condition_changed")
class ConditionChanged(Event):
    combatant_id: str
    condition: str
    present: bool


@register_event("dnd5e.death_save_made")
class DeathSaveMade(Event):
    combatant_id: str
    natural: int
    successes: int
    failures: int


@register_event("dnd5e.reaction_used")
class ReactionUsed(Event):
    combatant_id: str


@register_event("dnd5e.encounter_ended")
class EncounterEnded(Event):
    winner: Team


@register_event("dnd5e.pressure_changed")
class PressureChanged(Event):
    """Pression d'une armure à vapeur : baisse à chaque tour, surchauffe, recharge."""

    combatant_id: str
    pressure: int
    reason: Literal["tick", "overheat", "refill"] = "tick"
