"""Application des événements de combat à l'état de la partie."""

from jdr.core.state import GameState, reducer
from jdr.rules.dnd5e.combat.events import (
    ActionTaken,
    ConditionChanged,
    DamageDealt,
    DeathSaveMade,
    EncounterEnded,
    EncounterStarted,
    Moved,
    PressureChanged,
    ReactionUsed,
    TurnStarted,
    WeaponJammed,
)
from jdr.rules.dnd5e.combat.model import Combatant, Encounter
from jdr.rules.dnd5e.state import system_state


def encounter(state: GameState) -> Encounter:
    enc = system_state(state).encounter
    if enc is None:
        raise ValueError("Aucune rencontre en cours.")
    return enc


def _set_encounter(state: GameState, enc: Encounter | None) -> GameState:
    sys = system_state(state)
    return state.model_copy(update={"system": sys.model_copy(update={"encounter": enc})})


def _update(state: GameState, combatant_id: str, **changes: object) -> GameState:
    enc = encounter(state)
    c = enc.combatants[combatant_id].model_copy(update=changes)
    return _set_encounter(
        state, enc.model_copy(update={"combatants": {**enc.combatants, combatant_id: c}})
    )


def _combatant(state: GameState, combatant_id: str) -> Combatant:
    return encounter(state).combatants[combatant_id]


@reducer(EncounterStarted)
def _started(e: EncounterStarted, state: GameState) -> GameState:
    enc = Encounter(
        width=e.width,
        height=e.height,
        walls=frozenset(e.walls),
        decor=tuple(e.decor),
        combatants={c.combatant_id: c for c in e.combatants},
        order=e.order,
    )
    return _set_encounter(state, enc)


@reducer(TurnStarted)
def _turn(e: TurnStarted, state: GameState) -> GameState:
    enc = encounter(state)
    enc = enc.model_copy(update={"turn": enc.order.index(e.combatant_id), "round": e.round})
    state = _set_encounter(state, enc)
    c = _combatant(state, e.combatant_id)
    return _update(
        state,
        e.combatant_id,
        movement_left=c.pace,
        action_used=False,
        bonus_used=False,
        reaction_used=False,
        shield=0,
        conditions=c.conditions - {"dodging", "disengaged"},
    )


@reducer(Moved)
def _moved(e: Moved, state: GameState) -> GameState:
    c = _combatant(state, e.combatant_id)
    return _update(state, e.combatant_id, pos=e.path[-1], movement_left=c.movement_left - e.cost)


@reducer(ActionTaken)
def _action(e: ActionTaken, state: GameState) -> GameState:
    c = _combatant(state, e.combatant_id)
    changes: dict[str, object] = {"action_used": True}
    if e.action == "dash":
        changes["movement_left"] = c.movement_left + c.pace
    elif e.action == "dodge":
        changes["conditions"] = c.conditions | {"dodging"}
    elif e.action == "disengage":
        changes["conditions"] = c.conditions | {"disengaged"}
    return _update(state, e.combatant_id, **changes)


@reducer(DamageDealt)
def _damage(e: DamageDealt, state: GameState) -> GameState:
    return _update(state, e.target_id, hp=e.hp_after)


@reducer(ConditionChanged)
def _condition(e: ConditionChanged, state: GameState) -> GameState:
    c = _combatant(state, e.combatant_id)
    conditions = c.conditions | {e.condition} if e.present else c.conditions - {e.condition}
    return _update(state, e.combatant_id, conditions=conditions)


@reducer(DeathSaveMade)
def _death_save(e: DeathSaveMade, state: GameState) -> GameState:
    return _update(state, e.combatant_id, death_successes=e.successes, death_failures=e.failures)


@reducer(ReactionUsed)
def _reaction(e: ReactionUsed, state: GameState) -> GameState:
    return _update(state, e.combatant_id, reaction_used=True)


@reducer(EncounterEnded)
def _ended(e: EncounterEnded, state: GameState) -> GameState:
    """Fin de rencontre : les PV des personnages sont reportés sur leur fiche."""
    enc = encounter(state)
    sys = system_state(state)
    characters = dict(sys.characters)
    for c in enc.combatants.values():
        if c.kind == "pc" and c.ref in characters:
            characters[c.ref] = characters[c.ref].model_copy(update={"hp": max(0, c.hp)})
    sys = sys.model_copy(
        update={"characters": characters, "encounter": enc.model_copy(update={"winner": e.winner})}
    )
    return state.model_copy(update={"system": sys})


@reducer(WeaponJammed)
def _jammed(e: WeaponJammed, state: GameState) -> GameState:
    c = _combatant(state, e.combatant_id)
    jammed = c.jammed | {e.weapon} if e.jammed else c.jammed - {e.weapon}
    return _update(state, e.combatant_id, jammed=jammed)


@reducer(PressureChanged)
def _pressure(e: PressureChanged, state: GameState) -> GameState:
    return _update(state, e.combatant_id, pressure=max(0, e.pressure))
