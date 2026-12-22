"""État d'une partie, reconstruit en appliquant les événements dans l'ordre.

`apply` est une fonction pure : même journal, même état. C'est ce qui permet
la sauvegarde, la reprise après crash et le replay.
"""

from collections.abc import Callable
from functools import singledispatch
from typing import Any, Self

from pydantic import BaseModel, ConfigDict, Field, SerializeAsAny

from jdr.core.appearance import Appearance
from jdr.core.events import (
    AppearanceSet,
    DiceRolled,
    Event,
    GameCreated,
    IdentitySet,
    MoneyChanged,
    PlayerJoined,
    PlayerLeft,
    Shop,
    ShopClosed,
    ShopOpened,
)
from jdr.core.identity import Gender


class Player(BaseModel):
    model_config = ConfigDict(frozen=True)

    player_id: str
    name: str


class SystemState(BaseModel):
    """État propre à un système de règles (fiches, inventaires…).

    Chaque système de règles en dérive sa propre classe ; le noyau ne connaît
    que cette base.
    """

    model_config = ConfigDict(frozen=True)

    def with_identity(self, character_id: str, name: str, gender: Gender) -> Self:
        """Change le nom et le genre d'un personnage, combat en cours compris."""
        return self


_SYSTEMS: dict[str, Callable[[], SystemState]] = {}


def register_system(name: str, factory: Callable[[], SystemState]) -> None:
    """Déclare un système de règles et la fabrique de son état initial."""
    _SYSTEMS[name] = factory


class GameState(BaseModel):
    model_config = ConfigDict(frozen=True)

    game_id: str
    version: int = Field(default=0, description="Numéro du dernier événement appliqué")
    created: bool = False
    name: str = ""
    seed: int = 0
    rules_system: str = ""
    extensions: tuple[str, ...] = ()
    players: dict[str, Player] = Field(default_factory=dict)
    dice_rolls: int = Field(default=0, description="Nombre de tirages déjà faits")
    last_roll: DiceRolled | None = None
    system: SerializeAsAny[SystemState] | None = None
    appearances: dict[str, Appearance] = Field(
        default_factory=dict, description="Portrait choisi pour chaque personnage"
    )
    purses: dict[str, int] = Field(
        default_factory=dict, description="Bourse de chaque personnage, unité du système"
    )
    shop: Shop | None = Field(default=None, description="Boutique ouverte par le MJ")
    broken: dict[str, list[str]] = Field(
        default_factory=dict, description="Gadgets en panne de chaque personnage"
    )


@singledispatch
def _apply(event: Event, state: GameState) -> GameState:
    # Un événement sans réducteur ne change pas l'état.
    return state


def reducer(event_cls: type[Event]) -> Callable[[Any], Any]:
    """Enregistre la fonction qui applique `event_cls` à l'état d'une partie.

    Les systèmes de règles l'utilisent pour leurs propres événements.
    """
    return _apply.register(event_cls)


@_apply.register
def _(event: GameCreated, state: GameState) -> GameState:
    return state.model_copy(
        update={
            "created": True,
            "name": event.name,
            "seed": event.seed,
            "rules_system": event.rules_system,
            "extensions": tuple(event.extensions),
            "system": _SYSTEMS[event.rules_system]() if event.rules_system in _SYSTEMS else None,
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


@_apply.register
def _(event: AppearanceSet, state: GameState) -> GameState:
    appearances = {**state.appearances, event.character_id: event.appearance}
    return state.model_copy(update={"appearances": appearances})


@reducer(IdentitySet)
def _(event: IdentitySet, state: GameState) -> GameState:
    if state.system is None:
        return state
    system = state.system.with_identity(event.character_id, event.name, event.gender)
    return state.model_copy(update={"system": system})


@reducer(MoneyChanged)
def _(event: MoneyChanged, state: GameState) -> GameState:
    purse = state.purses.get(event.character_id, 0) + event.amount
    return state.model_copy(update={"purses": {**state.purses, event.character_id: purse}})


@reducer(ShopOpened)
def _(event: ShopOpened, state: GameState) -> GameState:
    return state.model_copy(update={"shop": event.shop})


@reducer(ShopClosed)
def _(event: ShopClosed, state: GameState) -> GameState:
    return state.model_copy(update={"shop": None})


def apply(state: GameState, event: Event) -> GameState:
    """Applique un événement et avance la version de l'état."""
    new_state = _apply(event, state)
    return new_state.model_copy(update={"version": state.version + 1})


def replay(game_id: str, events: list[Event]) -> GameState:
    state = GameState(game_id=game_id)
    for event in events:
        state = apply(state, event)
    return state
