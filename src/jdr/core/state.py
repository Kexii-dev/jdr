"""État d'une partie, reconstruit en appliquant les événements dans l'ordre.

`apply` est une fonction pure : même journal, même état. C'est ce qui permet
la sauvegarde, la reprise après crash et le replay.
"""

from functools import singledispatch

from pydantic import BaseModel, ConfigDict, Field

from jdr.core.events import DiceRolled, Event, GameCreated, PlayerJoined, PlayerLeft


class Player(BaseModel):
    model_config = ConfigDict(frozen=True)

    player_id: str
    name: str


class GameState(BaseModel):
    model_config = ConfigDict(frozen=True)

    game_id: str
    version: int = Field(default=0, description="Numéro du dernier événement appliqué")
    created: bool = False
    name: str = ""
    seed: int = 0
    rules_system: str = ""
    players: dict[str, Player] = Field(default_factory=dict)
    dice_rolls: int = Field(default=0, description="Nombre de tirages déjà faits")
    last_roll: DiceRolled | None = None


@singledispatch
def _apply(event: Event, state: GameState) -> GameState:
    # Un événement inconnu du noyau (module de règles) ne change pas l'état du noyau.
    return state


@_apply.register
def _(event: GameCreated, state: GameState) -> GameState:
    return state.model_copy(
        update={
            "created": True,
            "name": event.name,
            "seed": event.seed,
            "rules_system": event.rules_system,
        }
    )


@_apply.register
def _(event: PlayerJoined, state: GameState) -> GameState:
    players = {**state.players, event.player_id: Player(player_id=event.player_id, name=event.name)}
    return state.model_copy(update={"players": players})


@_apply.register
def _(event: PlayerLeft, state: GameState) -> GameState:
    players = {k: v for k, v in state.players.items() if k != event.player_id}
    return state.model_copy(update={"players": players})


@_apply.register
def _(event: DiceRolled, state: GameState) -> GameState:
    return state.model_copy(update={"dice_rolls": state.dice_rolls + 1, "last_roll": event})


def apply(state: GameState, event: Event) -> GameState:
    """Applique un événement et avance la version de l'état."""
    new_state = _apply(event, state)
    return new_state.model_copy(update={"version": state.version + 1})


def replay(game_id: str, events: list[Event]) -> GameState:
    state = GameState(game_id=game_id)
    for event in events:
        state = apply(state, event)
    return state
