"""Gadgets de l'extension « Vapeur » en 5e : lance-flammes, bouclier, injecteur.

En combat, un gadget prend l'action. Le lance-flammes impose un jet de
sauvegarde de Dextérité (moitié des dégâts s'il réussit), le bouclier
ajoute sa valeur à la CA jusqu'au prochain tour, l'injecteur soigne.
Réparer un gadget : test d'Intelligence, hors combat.
"""

from jdr.core.draft import Draft
from jdr.core.events import Event
from jdr.core.game import CommandError, GameService, Roller
from jdr.core.state import GameState
from jdr.rules.dnd5e.combat.engine import apply_damage
from jdr.rules.dnd5e.combat.events import ActionTaken
from jdr.rules.dnd5e.combat.model import FEET_PER_CELL, distance
from jdr.rules.dnd5e.combat.reducers import _update
from jdr.rules.dnd5e.data import srd
from jdr.rules.dnd5e.events import CheckMade, Healed, ItemRemoved
from jdr.rules.dnd5e.rules import modifier
from jdr.rules.dnd5e.state import system_state
from jdr.rules.gadgets import (
    CELL,
    Gadget,
    GadgetRepaired,
    GadgetUsed,
    broken,
    check_usable,
    gadgets,
    on_use,
)


def spent_in_use(item_id: str) -> bool:
    """Munition ou cellule de vapeur : brûlée en servant, sans ligne au récit."""
    return item_id == CELL or any(w.ammo == item_id for w in srd().weapons.values())


@on_use("dnd5e")
def _shield(e: GadgetUsed, gadget: Gadget, state: GameState) -> GameState:
    enc = system_state(state).encounter
    if gadget.effect != "shield" or enc is None or e.character_id not in enc.combatants:
        return state
    return _update(state, e.character_id, shield=int(gadget.power or 0))


def use_gadget(service: GameService, game_id: str, cid: str, item_id: str, target_id: str) -> None:
    def decide(state: GameState, roller: Roller) -> list[Event]:
        _use(Draft(state, roller), cid, item_id, target_id or cid)
        return []

    service.execute(game_id, decide)


def _use(draft: Draft, cid: str, item_id: str, target_id: str) -> None:
    sys = system_state(draft.state)
    user = sys.characters.get(cid)
    if user is None or item_id not in user.inventory:
        raise CommandError("Tu n'as pas ce gadget.")
    cells = user.inventory[CELL].quantity if CELL in user.inventory else 0
    gadget = check_usable(draft.state, cid, item_id, cells)
    enc = sys.encounter
    fighting = enc is not None and not enc.over and cid in enc.combatants
    if fighting:
        assert enc is not None
        me = enc.combatants[cid]
        if enc.active.combatant_id != cid or not me.can_act:
            raise CommandError("Ce n'est pas ton tour.")
        if me.action_used:
            raise CommandError("L'action de ce tour est déjà utilisée.")
        target = enc.combatants.get(target_id)
        if gadget.effect == "flame":
            if target is None or target.team == me.team or target.dead:
                raise CommandError("Choisis un ennemi.")
            if distance(me.pos, target.pos) > gadget.range * FEET_PER_CELL:
                raise CommandError(f"{target.name} est trop loin ({gadget.range} cases au plus).")
        far = target is not None and distance(me.pos, target.pos) > FEET_PER_CELL
        if gadget.effect == "medic" and far:
            raise CommandError("Il faut être au contact pour soigner.")
    else:
        if user.hp <= 0:
            raise CommandError(f"{user.name} est hors de combat.")
        if gadget.effect == "flame":
            target_id = ""
    draft.emit(ItemRemoved(character_id=cid, item_id=CELL))
    if fighting:
        draft.emit(ActionTaken(combatant_id=cid, action="gadget"))
    fault = draft.roll(cid, "1d100", reason=f"panne ({item_id})").total
    draft.emit(
        GadgetUsed(
            character_id=cid,
            item_id=item_id,
            target_id=target_id or None,
            fault_roll=fault,
            broke=fault <= gadget.fault,
        )
    )
    if gadget.effect == "flame" and fighting:
        _flame(draft, cid, target_id, item_id, gadget)
    elif gadget.effect == "medic":
        _heal(draft, cid, target_id, item_id, gadget)


def _dex(draft: Draft, combatant_id: str) -> int:
    enc = system_state(draft.state).encounter
    assert enc is not None
    c = enc.combatants[combatant_id]
    if c.kind == "monster":
        return modifier(srd().monsters[c.ref].abilities["dex"])
    return int(system_state(draft.state).characters[c.ref].mod("dex"))


def _flame(draft: Draft, cid: str, target_id: str, item_id: str, gadget: Gadget) -> None:
    save = draft.roll(target_id, "1d20", reason="sauvegarde de Dextérité").total
    saved = save + _dex(draft, target_id) >= gadget.dc
    rolled = draft.roll(cid, gadget.power, reason=item_id).total
    apply_damage(draft, target_id, rolled // 2 if saved else rolled, "fire")


def _heal(draft: Draft, cid: str, target_id: str, item_id: str, gadget: Gadget) -> None:
    sys = system_state(draft.state)
    target = sys.characters.get(target_id)
    if target is None:
        raise CommandError("Personnage introuvable.")
    hp = target.hp
    if sys.encounter is not None and target_id in sys.encounter.combatants:
        hp = sys.encounter.combatants[target_id].hp
    rolled = draft.roll(cid, gadget.power, reason=item_id).total
    after = min(target.hp_max, max(0, hp) + rolled)
    draft.emit(
        Healed(
            character_id=target_id,
            amount=after - max(0, hp),
            hp_after=after,
            by_id=cid,
            source=item_id,
        )
    )


def repair(service: GameService, game_id: str, cid: str, item_id: str) -> None:
    """Réparer un gadget en panne : test d'Intelligence, hors combat."""

    def decide(state: GameState, roller: Roller) -> list[Event]:
        sys = system_state(state)
        user = sys.characters.get(cid)
        if user is None or item_id not in user.inventory:
            raise CommandError("Tu n'as pas ce gadget.")
        if not broken(state, cid, item_id):
            raise CommandError("Ce gadget n'est pas en panne.")
        if sys.encounter is not None and not sys.encounter.over:
            raise CommandError("Pas le temps de bricoler pendant un combat.")
        gadget = gadgets("dnd5e")[item_id]
        draft = Draft(state, roller)
        natural = draft.roll(cid, "1d20", reason="réparation").total
        bonus = user.mod("int")
        total = natural + bonus
        success = total >= gadget.repair
        draft.emit(
            CheckMade(
                character_id=cid,
                kind="ability",
                ability="int",
                bonus=bonus,
                total=total,
                dc=gadget.repair,
                success=success,
                natural=natural,
            )
        )
        draft.emit(GadgetRepaired(character_id=cid, item_id=item_id, success=success))
        return []

    service.execute(game_id, decide)
