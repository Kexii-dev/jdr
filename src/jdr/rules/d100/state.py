"""État d100 d'une partie et application des événements d100."""

from pydantic import Field

from jdr.core.state import GameState, SystemState, reducer, register_system
from jdr.rules.d100.character import Character
from jdr.rules.d100.events import CharacterClaimed, CharacterCreated


class D100State(SystemState):
    characters: dict[str, Character] = Field(default_factory=dict)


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
