"""Événements de partie.

Tout changement d'état est un événement immuable. L'état d'une partie n'est
jamais stocké : il se reconstruit en rejouant son journal d'événements.

Chaque type d'événement est une classe pydantic enregistrée sous un nom
stable (`type`), qui sert de clé dans la base. Les modules de règles
ajouteront leurs propres événements avec `@register_event`.
"""

from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any, ClassVar, TypeVar

from pydantic import BaseModel, ConfigDict, Field

from jdr.core.appearance import Appearance
from jdr.core.identity import Gender


class Event(BaseModel):
    """Classe de base de tous les événements."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    type: ClassVar[str]


E = TypeVar("E", bound=type[Event])

_REGISTRY: dict[str, type[Event]] = {}


def register_event(name: str) -> Callable[[E], E]:
    """Enregistre une classe d'événement sous un nom stable."""

    def decorator(cls: E) -> E:
        if name in _REGISTRY and _REGISTRY[name] is not cls:
            raise ValueError(f"Type d'événement déjà enregistré : {name}")
        cls.type = name
        _REGISTRY[name] = cls
        return cls

    return decorator


def event_class(name: str) -> type[Event]:
    try:
        return _REGISTRY[name]
    except KeyError as exc:
        raise KeyError(f"Type d'événement inconnu : {name}") from exc


class StoredEvent(BaseModel):
    """Un événement tel qu'il est rangé dans le journal d'une partie."""

    model_config = ConfigDict(frozen=True)

    game_id: str
    seq: int = Field(ge=1, description="Position dans le journal, à partir de 1")
    event: Event
    recorded_at: datetime = Field(default_factory=lambda: datetime.now(UTC))

    def to_row(self) -> dict[str, Any]:
        return {
            "game_id": self.game_id,
            "seq": self.seq,
            "type": self.event.type,
            "payload": self.event.model_dump(mode="json"),
            "recorded_at": self.recorded_at,
        }

    @classmethod
    def from_row(
        cls, game_id: str, seq: int, type_: str, payload: dict[str, Any], recorded_at: datetime
    ) -> "StoredEvent":
        event = event_class(type_).model_validate(payload)
        return cls(game_id=game_id, seq=seq, event=event, recorded_at=recorded_at)


# --- Événements du noyau -------------------------------------------------


@register_event("game_created")
class GameCreated(Event):
    name: str
    seed: int = Field(description="Graine des dés : même graine, mêmes tirages")
    rules_system: str = "dnd5e"
    extensions: list[str] = Field(default_factory=list, description="Extensions cochées")


@register_event("player_joined")
class PlayerJoined(Event):
    player_id: str
    name: str


@register_event("player_left")
class PlayerLeft(Event):
    player_id: str


@register_event("dice_rolled")
class DiceRolled(Event):
    roller: str
    expression: str
    rolls: list[int]
    modifier: int
    total: int
    reason: str = ""


@register_event("appearance_set")
class AppearanceSet(Event):
    """Un joueur choisit le portrait d'un personnage."""

    character_id: str
    appearance: Appearance


@register_event("identity_set")
class IdentitySet(Event):
    """Un joueur choisit le nom et le genre d'un personnage."""

    character_id: str
    name: str
    gender: Gender
    previous_name: str = Field(description="Nom d'avant, pour le signaler dans le récit")


# --- Argent et boutiques (communs à tous les systèmes de règles) ---------------


class ShopItem(BaseModel):
    model_config = ConfigDict(frozen=True)

    item_id: str
    price: int = Field(ge=0, description="Prix d'achat, dans l'unité de monnaie du système")


class Shop(BaseModel):
    model_config = ConfigDict(frozen=True)

    name: str
    items: list[ShopItem]


@register_event("money_changed")
class MoneyChanged(Event):
    character_id: str
    amount: int = Field(description="Gain (positif) ou dépense (négatif)")
    reason: str = ""


@register_event("shop_opened")
class ShopOpened(Event):
    shop: Shop


@register_event("shop_closed")
class ShopClosed(Event):
    pass
