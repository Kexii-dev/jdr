"""Application des événements de combat d100 à l'état de la partie."""

from typing import Any

from jdr.core.state import GameState, reducer
from jdr.rules.d100.combat.events import (
    AttackResolved,
    EncounterEnded,
    EncounterStarted,
    FighterDown,
    Moved,
    PressureChanged,
    StanceTaken,
    TurnStarted,
    WeaponDrawn,
)
from jdr.rules.d100.combat.model import Encounter, Fighter
from jdr.rules.d100.data import catalog
from jdr.rules.d100.state import system_state


def encounter(state: GameState) -> Encounter:
    enc = system_state(state).encounter
    if enc is None:
        raise ValueError("Aucun combat en cours.")
    return enc


def _set(state: GameState, enc: Encounter, characters: Any = None) -> GameState:
    sys = system_state(state)
    update: dict[str, Any] = {"encounter": enc}
    if characters is not None:
        update["characters"] = characters
    return state.model_copy(update={"system": sys.model_copy(update=update)})


def _fighter(state: GameState, fid: str, **changes: Any) -> GameState:
    enc = encounter(state)
    f = enc.fighters[fid].model_copy(update=changes)
    return _set(state, enc.model_copy(update={"fighters": {**enc.fighters, fid: f}}))


@reducer(EncounterStarted)
def _(e: EncounterStarted, state: GameState) -> GameState:
    enc = Encounter(
        width=e.width,
        height=e.height,
        walls=frozenset(e.walls),
        decor=tuple(e.decor),
        fighters={f.fighter_id: f for f in e.fighters},
        order=e.order,
    )
    return _set(state, enc)


@reducer(TurnStarted)
def _(e: TurnStarted, state: GameState) -> GameState:
    enc = encounter(state)
    fighters = dict(enc.fighters)
    if e.round != enc.round:  # nouveau round : chacun peut de nouveau se défendre
        fighters = {k: f.model_copy(update={"defended": False}) for k, f in fighters.items()}
    f = fighters[e.fighter_id]
    fighters[e.fighter_id] = f.model_copy(
        update={"moved": 0, "action_used": False, "defending": False, "shield": 0}
    )
    return _set(
        state, enc.model_copy(update={"fighters": fighters, "turn": e.turn, "round": e.round})
    )


@reducer(Moved)
def _(e: Moved, state: GameState) -> GameState:
    f = encounter(state).fighters[e.fighter_id]
    return _fighter(state, e.fighter_id, pos=e.path[-1], moved=f.moved + len(e.path))


@reducer(StanceTaken)
def _(e: StanceTaken, state: GameState) -> GameState:
    f = encounter(state).fighters[e.fighter_id]
    changes: dict[str, Any] = {"action_used": True}
    if e.stance == "aim":
        changes["aiming"] = True
    elif e.stance == "defend":
        changes["defending"] = True
    elif e.stance == "pressurize":
        pass  # la pression revient avec PressureChanged
    elif e.stance == "reload":
        changes["unloaded"] = [w for w in f.unloaded if w != f.weapon]
        changes["jammed"] = [w for w in f.jammed if w != f.weapon]
    else:
        changes["moved"] = f.moved - f.pace  # une seconde fois sa vitesse
    return _fighter(state, e.fighter_id, **changes)


@reducer(AttackResolved)
def _(e: AttackResolved, state: GameState) -> GameState:
    enc = encounter(state)
    fighters = dict(enc.fighters)
    a = fighters[e.attacker_id]
    after_shot: dict[str, Any] = {"action_used": True, "aiming": False}
    weapon = catalog().weapons.get(e.weapon)
    if weapon is not None and "reload" in weapon.qualities:
        after_shot["unloaded"] = sorted({*a.unloaded, e.weapon})
    if e.jammed:
        after_shot["jammed"] = sorted({*a.jammed, e.weapon})
    fighters[e.attacker_id] = a.model_copy(update=after_shot)
    t = fighters[e.target_id]
    if e.defence != "none":
        t = t.model_copy(update={"defended": True})
    characters = None
    if e.wounds_after is not None:
        t = t.model_copy(update={"wounds": e.wounds_after})
        sys = system_state(state)
        if t.kind == "pc" and t.ref in sys.characters:
            c = sys.characters[t.ref].model_copy(update={"wounds": max(0, e.wounds_after)})
            characters = {**sys.characters, t.ref: c}
    fighters[e.target_id] = t
    return _set(state, enc.model_copy(update={"fighters": fighters}), characters)


@reducer(FighterDown)
def _(e: FighterDown, state: GameState) -> GameState:
    f: Fighter = encounter(state).fighters[e.fighter_id]
    injuries = [*f.injuries, e.injury] if e.injury else f.injuries
    state = _fighter(state, e.fighter_id, down=True, dead=e.dead, injuries=injuries)
    sys = system_state(state)
    if f.kind == "pc" and e.injury and f.ref in sys.characters:
        c = sys.characters[f.ref]
        c = c.model_copy(update={"injuries": [*c.injuries, e.injury]})
        state = _set(state, encounter(state), {**sys.characters, f.ref: c})
    return state


@reducer(EncounterEnded)
def _(e: EncounterEnded, state: GameState) -> GameState:
    return _set(state, encounter(state).model_copy(update={"winner": e.winner}))


@reducer(WeaponDrawn)
def _(e: WeaponDrawn, state: GameState) -> GameState:
    return _fighter(state, e.fighter_id, weapon=e.weapon)


@reducer(PressureChanged)
def _(e: PressureChanged, state: GameState) -> GameState:
    return _fighter(state, e.fighter_id, pressure=max(0, e.pressure))
