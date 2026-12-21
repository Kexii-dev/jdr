"""Gadgets : objets mécaniques qui consomment une cellule de vapeur et peuvent tomber en panne.

Commun à tous les systèmes de règles : le catalogue des gadgets vient des
données des extensions (`gadgets` dans `data/<système>.json`), l'état « en
panne » vit dans l'état de la partie. Chaque système applique l'effet
(dégâts, protection, soin) avec ses propres règles.

À chaque usage : une cellule de vapeur est brûlée, puis un d100 décide de la
panne (dé inférieur ou égal à `fault`). Un gadget en panne ne sert plus
jusqu'à sa réparation, qui demande un test d'artisanat (ou d'Intelligence).
"""

from collections.abc import Callable
from functools import cache
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict

from jdr.core.events import Event, register_event
from jdr.core.game import CommandError
from jdr.core.state import GameState, reducer
from jdr.ext import merged_data
from jdr.i18n import t

CELL = "steam-cell"
Effect = Literal["flame", "shield", "medic"]


class Gadget(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    effect: Effect
    power: str = ""  # dés de dégâts ou de soin
    range: int = 1  # en cases
    fault: int = 10  # chance de panne, en %
    dc: int = 13  # 5e : difficulté du jet de sauvegarde
    repair: int = 12  # 5e : difficulté de la réparation


@cache
def gadgets(system_id: str) -> dict[str, Gadget]:
    found: dict[str, Gadget] = {}
    for extra in merged_data(system_id):
        for gadget_id, raw in extra.get("gadgets", {}).items():
            found[gadget_id] = Gadget.model_validate(raw)
    return found


@register_event("gadget_used")
class GadgetUsed(Event):
    character_id: str
    item_id: str
    target_id: str | None = None
    fault_roll: int
    broke: bool = False


@register_event("gadget_repaired")
class GadgetRepaired(Event):
    character_id: str
    item_id: str
    success: bool


def broken(state: GameState, character_id: str, item_id: str) -> bool:
    return item_id in state.broken.get(character_id, ())


def check_usable(state: GameState, character_id: str, item_id: str, cells: int) -> Gadget:
    """Le gadget existe, n'est pas en panne et une cellule de vapeur est là. `cells` : en stock."""
    gadget = gadgets(state.rules_system).get(item_id)
    if gadget is None:
        raise CommandError("Ce n'est pas un gadget.")
    if broken(state, character_id, item_id):
        raise CommandError("Ce gadget est en panne : il faut d'abord le réparer.")
    if cells <= 0:
        raise CommandError("Plus de cellule de vapeur pour l'alimenter.")
    return gadget


# Ce que chaque système fait de plus quand un gadget sert (protection du bouclier…).
_ON_USE: dict[str, Callable[[GadgetUsed, Gadget, GameState], GameState]] = {}


def on_use(system_id: str) -> Callable[[Callable[..., GameState]], Callable[..., GameState]]:
    def register(fn: Callable[..., GameState]) -> Callable[..., GameState]:
        _ON_USE[system_id] = fn
        return fn

    return register


@reducer(GadgetUsed)
def _(e: GadgetUsed, state: GameState) -> GameState:
    hook = _ON_USE.get(state.rules_system)
    gadget = gadgets(state.rules_system).get(e.item_id)
    if hook is not None and gadget is not None:
        state = hook(e, gadget, state)
    if not e.broke:
        return state
    mine = sorted({*state.broken.get(e.character_id, ()), e.item_id})
    return state.model_copy(update={"broken": {**state.broken, e.character_id: mine}})


@reducer(GadgetRepaired)
def _(e: GadgetRepaired, state: GameState) -> GameState:
    if not e.success:
        return state
    mine = [i for i in state.broken.get(e.character_id, ()) if i != e.item_id]
    return state.model_copy(update={"broken": {**state.broken, e.character_id: mine}})


Option = dict[str, str]


def gadget_actions(
    state: GameState,
    character_id: str,
    item_id: str,
    can_use: bool,
    fighting: bool,
    allies: list[Option],
    foes_within: Callable[[int], list[Option]],
) -> list[dict[str, Any]]:
    """Ce que le téléphone propose pour un gadget : l'utiliser, ou le réparer s'il est en panne.

    `allies` : alliés à portée de soin ; `foes_within(n)` : ennemis à n cases ou moins.
    """
    gadget = gadgets(state.rules_system).get(item_id)
    if gadget is None:
        return []
    if broken(state, character_id, item_id):
        return [] if fighting else [{"op": "repair", "label": "Réparer"}]
    if not can_use:
        return []
    action: dict[str, Any] = {"op": "gadget", "label": "Utiliser"}
    if gadget.effect == "medic":
        action["targets"] = [{"value": character_id, "label": "Moi"}, *allies]
    elif gadget.effect == "flame" and fighting:
        action["targets"] = foes_within(gadget.range)
        if not action["targets"]:
            return []
    return [action]


def help_text(gadget: Gadget) -> str:
    what = t(f"gadgets.help.{gadget.effect}", range=gadget.range)
    return f"{what} {t('gadgets.help.common', fault=gadget.fault)}"


def story(e: GadgetUsed | GadgetRepaired, who: str, item: str) -> str:
    if isinstance(e, GadgetRepaired):
        if e.success:
            return f"{who} répare : {item}."
        return f"{who} n'arrive pas à réparer : {item}."
    if e.broke:
        return f"{who} utilise : {item}… qui crache de la vapeur et tombe en panne !"
    return f"{who} utilise : {item}."
