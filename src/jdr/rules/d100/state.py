"""État d100 d'une partie et application des événements d100."""

from typing import Self

from pydantic import Field

from jdr.core.identity import Gender
from jdr.core.state import GameState, SystemState, reducer, register_system
from jdr.rules.d100.abilities import rest_wounds
from jdr.rules.d100.character import Character, InventoryItem
from jdr.rules.d100.combat.model import Encounter
from jdr.rules.d100.events import (
    Advanced,
    CharacterClaimed,
    CharacterCreated,
    CharacterReleased,
    DreadEased,
    DreadGained,
    Healed,
    ItemEquipped,
    ItemGiven,
    ItemRemoved,
    ItemUsed,
    ReprieveSpent,
    Rested,
    TaintGained,
    TalentUsed,
    TestMade,
    XpGained,
)
from jdr.rules.d100.progression import CHARACTERISTIC_STEP


class D100State(SystemState):
    characters: dict[str, Character] = Field(default_factory=dict)
    encounter: Encounter | None = None
    last_test: TestMade | None = None

    def with_identity(self, character_id: str, name: str, gender: Gender) -> Self:
        c = self.characters[character_id].model_copy(update={"name": name, "gender": gender})
        changes: dict[str, object] = {"characters": {**self.characters, character_id: c}}
        if (enc := self.encounter) is not None:
            fighters = {
                k: f.model_copy(update={"name": name})
                if f.kind == "pc" and f.ref == character_id
                else f
                for k, f in enc.fighters.items()
            }
            changes["encounter"] = enc.model_copy(update={"fighters": fighters})
        return self.model_copy(update=changes)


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
            gender=event.gender,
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


@reducer(CharacterReleased)
def _(event: CharacterReleased, state: GameState) -> GameState:
    sys = system_state(state)
    if not event.removed:
        c = sys.characters[event.character_id]
        return _with(state, c.model_copy(update={"player_id": None}))
    characters = {k: c for k, c in sys.characters.items() if k != event.character_id}
    return state.model_copy(update={"system": sys.model_copy(update={"characters": characters})})


def _inventory(state: GameState, cid: str, inventory: dict[str, InventoryItem]) -> GameState:
    c = system_state(state).characters[cid]
    return _with(state, c.model_copy(update={"inventory": inventory}))


@reducer(ItemGiven)
def _(event: ItemGiven, state: GameState) -> GameState:
    c = system_state(state).characters[event.character_id]
    have = c.inventory.get(event.item_id, InventoryItem(item_id=event.item_id, quantity=0))
    item = have.model_copy(update={"quantity": have.quantity + event.quantity})
    return _inventory(state, c.character_id, {**c.inventory, event.item_id: item})


def _take(state: GameState, character_id: str, item_id: str, quantity: int) -> GameState:
    c = system_state(state).characters[character_id]
    inventory = dict(c.inventory)
    left = inventory[item_id].quantity - quantity
    if left > 0:
        inventory[item_id] = inventory[item_id].model_copy(update={"quantity": left})
    else:
        del inventory[item_id]
    return _inventory(state, c.character_id, inventory)


@reducer(ItemRemoved)
def _(event: ItemRemoved, state: GameState) -> GameState:
    return _take(state, event.character_id, event.item_id, event.quantity)


def _with_fighter(state: GameState, fighter_id: str, **changes: object) -> GameState:
    """Met à jour un combattant de la rencontre en cours, s'il y en a un."""
    sys = system_state(state)
    enc = sys.encounter
    if enc is None or enc.over or fighter_id not in enc.fighters:
        return state
    fighter = enc.fighters[fighter_id].model_copy(update=changes)
    enc = enc.model_copy(update={"fighters": {**enc.fighters, fighter_id: fighter}})
    return state.model_copy(update={"system": sys.model_copy(update={"encounter": enc})})


@reducer(ItemUsed)
def _(event: ItemUsed, state: GameState) -> GameState:
    state = _take(state, event.character_id, event.item_id, 1)
    return _with_fighter(state, event.character_id, action_used=True)


@reducer(Healed)
def _(event: Healed, state: GameState) -> GameState:
    c = system_state(state).characters[event.character_id]
    state = _with(state, c.model_copy(update={"wounds": event.wounds_after}))
    return _with_fighter(state, event.character_id, wounds=event.wounds_after, down=False)


@reducer(TalentUsed)
def _(event: TalentUsed, state: GameState) -> GameState:
    c = system_state(state).characters[event.character_id]
    spent = {**c.spent, event.talent_id: c.spent.get(event.talent_id, 0) + 1}
    state = _with(state, c.model_copy(update={"spent": spent}))
    return _with_fighter(state, event.character_id, action_used=True)


@reducer(Rested)
def _(event: Rested, state: GameState) -> GameState:
    for c in list(system_state(state).characters.values()):
        changes: dict[str, object] = {"spent": {}}
        if event.kind == "long":
            changes["wounds"] = min(c.wounds_max, max(0, c.wounds) + rest_wounds(c))
        state = _with(state, c.model_copy(update=changes))
    return state


@reducer(DreadEased)
def _(event: DreadEased, state: GameState) -> GameState:
    c = system_state(state).characters[event.character_id]
    return _with(state, c.model_copy(update={"dread": event.dread_after}))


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


@reducer(XpGained)
def _(event: XpGained, state: GameState) -> GameState:
    c = system_state(state).characters[event.character_id]
    changes = {"xp": c.xp + event.amount, "xp_total": c.xp_total + event.amount}
    return _with(state, c.model_copy(update=changes))


@reducer(Advanced)
def _(event: Advanced, state: GameState) -> GameState:
    c = system_state(state).characters[event.character_id]
    changes: dict[str, object] = {"xp": c.xp - event.cost}
    if event.kind == "skill":
        changes["skills"] = {**c.skills, event.key: c.skills.get(event.key, 0) + 1}
    else:
        value = c.characteristics[event.key] + CHARACTERISTIC_STEP
        changes["characteristics"] = {**c.characteristics, event.key: value}
        changes["advances"] = {**c.advances, event.key: c.advances.get(event.key, 0) + 1}
        changes["wounds_max"] = c.wounds_max + event.wounds_gain
        changes["wounds"] = c.wounds + event.wounds_gain
    return _with(state, c.model_copy(update=changes))
