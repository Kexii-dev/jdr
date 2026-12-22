"""État 5e d'une partie et application des événements 5e."""

from typing import Self

from pydantic import Field

from jdr.core.identity import Gender
from jdr.core.state import GameState, SystemState, reducer, register_system
from jdr.rules.dnd5e.character import Character, InventoryItem
from jdr.rules.dnd5e.combat.model import Encounter
from jdr.rules.dnd5e.events import (
    AbilityUsed,
    CharacterClaimed,
    CharacterCreated,
    CharacterReleased,
    CheckMade,
    Healed,
    ItemEquipped,
    ItemGiven,
    ItemRemoved,
    ItemUnequipped,
    ItemUsed,
    LevelGained,
    Rested,
    XpGained,
)


class Dnd5eState(SystemState):
    characters: dict[str, Character] = Field(default_factory=dict)
    encounter: Encounter | None = None

    def with_identity(self, character_id: str, name: str, gender: Gender) -> Self:
        c = self.characters[character_id].model_copy(update={"name": name, "gender": gender})
        changes: dict[str, object] = {"characters": {**self.characters, character_id: c}}
        if (enc := self.encounter) is not None:
            combatants = {
                k: f.model_copy(update={"name": name})
                if f.kind == "pc" and f.ref == character_id
                else f
                for k, f in enc.combatants.items()
            }
            changes["encounter"] = enc.model_copy(update={"combatants": combatants})
        return self.model_copy(update=changes)


register_system("dnd5e", Dnd5eState)


def system_state(state: GameState) -> Dnd5eState:
    if not isinstance(state.system, Dnd5eState):
        raise TypeError("Cette partie n'utilise pas le système 5e.")
    return state.system


def _with_character(state: GameState, character: Character) -> GameState:
    sys = system_state(state)
    characters = {**sys.characters, character.character_id: character}
    return state.model_copy(update={"system": sys.model_copy(update={"characters": characters})})


def _character(state: GameState, character_id: str) -> Character:
    return system_state(state).characters[character_id]


@reducer(CharacterCreated)
def _created(event: CharacterCreated, state: GameState) -> GameState:
    character = Character(
        character_id=event.character_id,
        player_id=event.player_id,
        name=event.name,
        gender=event.gender,
        class_id=event.class_id,
        species_id=event.species_id,
        background_id=event.background_id,
        level=event.level,
        base_scores=event.base_scores,
        ability_bonus=event.ability_bonus,
        skills=frozenset(event.skills),
        hp_max=event.hp_max,
        hp=event.hp_max,
    )
    return _with_character(state, character)


@reducer(ItemGiven)
def _given(event: ItemGiven, state: GameState) -> GameState:
    c = _character(state, event.character_id)
    current = c.inventory.get(event.item_id)
    item = InventoryItem(
        item_id=event.item_id,
        quantity=(current.quantity if current else 0) + event.quantity,
        equipped=current.equipped if current else False,
    )
    return _with_character(
        state, c.model_copy(update={"inventory": {**c.inventory, event.item_id: item}})
    )


def _take(state: GameState, character_id: str, item_id: str, quantity: int) -> GameState:
    c = _character(state, character_id)
    inventory = dict(c.inventory)
    left = inventory[item_id].quantity - quantity
    if left > 0:
        inventory[item_id] = inventory[item_id].model_copy(update={"quantity": left})
    else:
        del inventory[item_id]
    return _with_character(state, c.model_copy(update={"inventory": inventory}))


@reducer(ItemRemoved)
def _removed(event: ItemRemoved, state: GameState) -> GameState:
    return _take(state, event.character_id, event.item_id, event.quantity)


def _with_combatant(state: GameState, combatant_id: str, **changes: object) -> GameState:
    """Met à jour un combattant de la rencontre en cours, s'il y en a un."""
    sys = system_state(state)
    enc = sys.encounter
    if enc is None or enc.over or combatant_id not in enc.combatants:
        return state
    fighter = enc.combatants[combatant_id].model_copy(update=changes)
    enc = enc.model_copy(update={"combatants": {**enc.combatants, combatant_id: fighter}})
    return state.model_copy(update={"system": sys.model_copy(update={"encounter": enc})})


@reducer(ItemUsed)
def _used(event: ItemUsed, state: GameState) -> GameState:
    state = _take(state, event.character_id, event.item_id, 1)
    return _with_combatant(state, event.character_id, bonus_used=True)


@reducer(Healed)
def _healed(event: Healed, state: GameState) -> GameState:
    c = _character(state, event.character_id)
    state = _with_character(state, c.model_copy(update={"hp": event.hp_after}))
    sys = system_state(state)
    enc = sys.encounter
    if enc is None or enc.over or event.character_id not in enc.combatants:
        return state
    fighter = enc.combatants[event.character_id]
    return _with_combatant(
        state,
        event.character_id,
        hp=event.hp_after,
        conditions=fighter.conditions - {"unconscious", "stable"},
        death_successes=0,
        death_failures=0,
    )


def _set_equipped(state: GameState, character_id: str, item_id: str, value: bool) -> GameState:
    c = _character(state, character_id)
    item = c.inventory[item_id].model_copy(update={"equipped": value})
    return _with_character(
        state, c.model_copy(update={"inventory": {**c.inventory, item_id: item}})
    )


@reducer(ItemEquipped)
def _equipped(event: ItemEquipped, state: GameState) -> GameState:
    return _set_equipped(state, event.character_id, event.item_id, True)


@reducer(ItemUnequipped)
def _unequipped(event: ItemUnequipped, state: GameState) -> GameState:
    return _set_equipped(state, event.character_id, event.item_id, False)


@reducer(CheckMade)
def _check(event: CheckMade, state: GameState) -> GameState:
    return state


@reducer(CharacterClaimed)
def _claimed(event: CharacterClaimed, state: GameState) -> GameState:
    c = _character(state, event.character_id)
    return _with_character(state, c.model_copy(update={"player_id": event.player_id}))


@reducer(CharacterReleased)
def _released(event: CharacterReleased, state: GameState) -> GameState:
    if not event.removed:
        c = _character(state, event.character_id)
        return _with_character(state, c.model_copy(update={"player_id": None}))
    sys = system_state(state)
    characters = {k: c for k, c in sys.characters.items() if k != event.character_id}
    return state.model_copy(update={"system": sys.model_copy(update={"characters": characters})})


@reducer(XpGained)
def _xp(event: XpGained, state: GameState) -> GameState:
    c = _character(state, event.character_id)
    return _with_character(state, c.model_copy(update={"xp": event.total}))


@reducer(LevelGained)
def _level(event: LevelGained, state: GameState) -> GameState:
    c = _character(state, event.character_id)
    changes = {
        "level": event.level,
        "hp_max": c.hp_max + event.hp_gain,
        "hp": c.hp + event.hp_gain,
    }
    return _with_character(state, c.model_copy(update=changes))


@reducer(AbilityUsed)
def _ability(event: AbilityUsed, state: GameState) -> GameState:
    c = _character(state, event.character_id)
    spent = {**c.spent, event.resource: c.spent.get(event.resource, 0) + event.cost}
    state = _with_character(state, c.model_copy(update={"spent": spent}))
    used = "bonus_used" if event.timing == "bonus" else "action_used"
    return _with_combatant(state, event.character_id, **{used: True})


@reducer(Rested)
def _rested(event: Rested, state: GameState) -> GameState:
    sys = system_state(state)
    characters = {}
    for cid, c in sys.characters.items():
        if event.kind == "long":
            c = c.model_copy(update={"spent": {}, "hp": c.hp_max})
        elif c.spent.get("second_wind", 0) > 0:
            spent = {**c.spent, "second_wind": c.spent["second_wind"] - 1}
            c = c.model_copy(update={"spent": {k: v for k, v in spent.items() if v}})
        characters[cid] = c
    return state.model_copy(update={"system": sys.model_copy(update={"characters": characters})})
