"""État d100 d'une partie et application des événements d100."""

from pydantic import Field

from jdr.core.state import GameState, SystemState, reducer, register_system
from jdr.rules.d100.character import Character, InventoryItem
from jdr.rules.d100.combat.model import Encounter
from jdr.rules.d100.events import (
    CharacterClaimed,
    CharacterCreated,
    DreadGained,
    ItemEquipped,
    ItemGiven,
    ItemRemoved,
    ReprieveSpent,
    TaintGained,
    TestMade,
)


class D100State(SystemState):
    characters: dict[str, Character] = Field(default_factory=dict)
    encounter: Encounter | None = None
    last_test: TestMade | None = None


register_system("d100", D100State)


def system_state(state: GameState) -> D100State:
    if not isinstance(state.system, D100State):
        raise TypeError("Cette partie n'utilise pas le système d100.")
    return state.system


def _with(state: GameState, character: Character) -> GameState:
    sys = system_state(state)
    characters = {**sys.characters, character.character_id: character}
    return state.model_copy(update={"system": sys.model_copy(update={"characters": characters})})


@reducer(CharacterCreated)
def _(event: CharacterCreated, state: GameState) -> GameState:
    return _with(
        state,
        Character(
            character_id=event.character_id,
            player_id=event.player_id,
            name=event.name,
            origin=event.origin,
            vocation=event.vocation,
            characteristics=event.characteristics,
            skills=event.skills,
            wounds_max=event.wounds_max,
            wounds=event.wounds_max,
            reprieve=event.reprieve,
        ),
    )


@reducer(CharacterClaimed)
def _(event: CharacterClaimed, state: GameState) -> GameState:
    c = system_state(state).characters[event.character_id]
    return _with(state, c.model_copy(update={"player_id": event.player_id}))


def _inventory(state: GameState, cid: str, inventory: dict[str, InventoryItem]) -> GameState:
    c = system_state(state).characters[cid]
    return _with(state, c.model_copy(update={"inventory": inventory}))


@reducer(ItemGiven)
def _(event: ItemGiven, state: GameState) -> GameState:
    c = system_state(state).characters[event.character_id]
    have = c.inventory.get(event.item_id, InventoryItem(item_id=event.item_id, quantity=0))
    item = have.model_copy(update={"quantity": have.quantity + event.quantity})
    return _inventory(state, c.character_id, {**c.inventory, event.item_id: item})


@reducer(ItemRemoved)
def _(event: ItemRemoved, state: GameState) -> GameState:
    c = system_state(state).characters[event.character_id]
    inventory = dict(c.inventory)
    left = inventory[event.item_id].quantity - event.quantity
    if left > 0:
        inventory[event.item_id] = inventory[event.item_id].model_copy(update={"quantity": left})
    else:
        del inventory[event.item_id]
    return _inventory(state, c.character_id, inventory)


@reducer(ItemEquipped)
def _(event: ItemEquipped, state: GameState) -> GameState:
    c = system_state(state).characters[event.character_id]
    item = c.inventory[event.item_id].model_copy(update={"equipped": event.equipped})
    return _inventory(state, c.character_id, {**c.inventory, event.item_id: item})


@reducer(DreadGained)
def _(event: DreadGained, state: GameState) -> GameState:
    c = system_state(state).characters[event.character_id]
    troubles = [*c.troubles, event.trouble] if event.trouble else c.troubles
    return _with(state, c.model_copy(update={"dread": event.total, "troubles": troubles}))


@reducer(TaintGained)
def _(event: TaintGained, state: GameState) -> GameState:
    c = system_state(state).characters[event.character_id]
    stigmas = [*c.stigmas, event.stigma] if event.stigma else c.stigmas
    return _with(state, c.model_copy(update={"taint": event.total, "stigmas": stigmas}))


@reducer(ReprieveSpent)
def _(event: ReprieveSpent, state: GameState) -> GameState:
    c = system_state(state).characters[event.character_id]
    return _with(state, c.model_copy(update={"reprieve": c.reprieve - 1}))


@reducer(TestMade)
def _(event: TestMade, state: GameState) -> GameState:
    sys = system_state(state)
    return state.model_copy(update={"system": sys.model_copy(update={"last_test": event})})
