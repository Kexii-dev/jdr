"""Gadgets de l'extension « Vapeur » en d100 : lance-flammes, bouclier, injecteur.

En combat, un gadget prend l'action du tour. Le lance-flammes ignore
l'armure (seule l'Endurance encaisse) et ne s'esquive pas.
"""

from jdr.core.draft import Draft
from jdr.core.events import Event
from jdr.core.game import CommandError, GameService, Roller
from jdr.core.state import GameState
from jdr.rules.d100.combat import engine
from jdr.rules.d100.combat.events import AttackResolved, StanceTaken
from jdr.rules.d100.combat.model import cells_between
from jdr.rules.d100.combat.reducers import _fighter, encounter
from jdr.rules.d100.data import catalog
from jdr.rules.d100.events import Healed, ItemUsed, TestMade
from jdr.rules.d100.rules import SKILLS, resolve
from jdr.rules.d100.state import system_state
from jdr.rules.gadgets import CELL, Gadget, GadgetRepaired, GadgetUsed, broken, check_usable, on_use


def spent_in_use(item_id: str) -> bool:
    """Munition ou cellule de vapeur : brûlée en servant, sans ligne au récit."""
    return item_id == CELL or any(w.ammo == item_id for w in catalog().weapons.values())


@on_use("d100")
def _shield(e: GadgetUsed, gadget: Gadget, state: GameState) -> GameState:
    enc = system_state(state).encounter
    if gadget.effect != "shield" or enc is None or e.character_id not in enc.fighters:
        return state
    return _fighter(state, e.character_id, shield=int(gadget.power or 0))


def use_gadget(service: GameService, game_id: str, cid: str, item_id: str, target_id: str) -> None:
    def decide(state: GameState, roller: Roller) -> list[Event]:
        draft = Draft(state, roller)
        _use(draft, cid, item_id, target_id or cid)
        return []

    service.execute(game_id, decide)


def _use(draft: Draft, cid: str, item_id: str, target_id: str) -> None:
    sys = system_state(draft.state)
    user = sys.characters.get(cid)
    if user is None or item_id not in user.inventory:
        raise CommandError("Tu n'as pas ce gadget.")
    if not user.alive:
        raise CommandError(f"{user.name} est hors de combat.")
    cells = user.inventory[CELL].quantity if CELL in user.inventory else 0
    gadget = check_usable(draft.state, cid, item_id, cells)
    enc = sys.encounter
    fighting = enc is not None and not enc.over and cid in enc.fighters
    if fighting:
        assert enc is not None
        me = enc.fighters[cid]
        if enc.active.fighter_id != cid or not me.can_act:
            raise CommandError("Ce n'est pas ton tour.")
        if me.action_used:
            raise CommandError("Tu as déjà agi ce tour-ci.")
        target = enc.fighters.get(target_id)
        if gadget.effect == "flame":
            if target is None or target.team == me.team or target.dead:
                raise CommandError("Choisis un ennemi.")
            if cells_between(me.pos, target.pos) > gadget.range:
                raise CommandError(f"{target.name} est trop loin ({gadget.range} cases au plus).")
        far = target is not None and cells_between(me.pos, target.pos) > 1
        if gadget.effect == "medic" and target is not None and far:
            raise CommandError(f"{target.name} est trop loin : il faut être au contact.")
    elif gadget.effect == "flame":
        target_id = ""
    # La cellule brûle (et l'action du tour avec), puis le d100 de la panne.
    draft.emit(ItemUsed(character_id=cid, item_id=CELL, target_id=cid))
    fault = draft.roll(cid, "1d100", reason=f"panne ({item_id})").total
    broke = fault <= gadget.fault
    draft.emit(
        GadgetUsed(
            character_id=cid,
            item_id=item_id,
            target_id=target_id or None,
            fault_roll=fault,
            broke=broke,
        )
    )
    if gadget.effect == "flame" and fighting:
        _flame(draft, cid, target_id, item_id, gadget)
    elif gadget.effect == "shield" and fighting:
        draft.emit(StanceTaken(fighter_id=cid, stance="defend"))
    elif gadget.effect == "medic":
        _heal(draft, cid, target_id, item_id, gadget)
    if fighting:
        engine.check_end(draft)


def _flame(draft: Draft, cid: str, target_id: str, item_id: str, gadget: Gadget) -> None:
    enc = encounter(draft.state)
    d = enc.fighters[target_id]
    rolled = draft.roll(cid, gadget.power, reason=item_id).total
    damage = max(0, rolled - d.toughness)
    after = d.wounds - damage
    draft.emit(
        AttackResolved(
            attacker_id=cid,
            target_id=target_id,
            weapon=item_id,
            roll=rolled,
            target_value=0,
            success=True,
            margin=0,
            hit=True,
            location="torso",
            damage=damage,
            wounds_after=after,
        )
    )
    if after <= 0 and damage > 0:
        engine.collapse(draft, d, "torso", after)


def _heal(draft: Draft, cid: str, target_id: str, item_id: str, gadget: Gadget) -> None:
    sys = system_state(draft.state)
    target = sys.characters.get(target_id)
    if target is None:
        raise CommandError("Personnage introuvable.")
    wounds = target.wounds
    if sys.encounter is not None and target_id in sys.encounter.fighters:
        wounds = sys.encounter.fighters[target_id].wounds
    rolled = draft.roll(cid, gadget.power, reason=item_id).total
    after = min(target.wounds_max, max(0, wounds) + rolled)
    if after > max(0, wounds):
        draft.emit(
            Healed(
                character_id=target_id,
                amount=after - max(0, wounds),
                wounds_after=after,
                by_id=cid,
                source=item_id,
            )
        )


def repair(service: GameService, game_id: str, cid: str, item_id: str) -> None:
    """Réparer un gadget en panne : test d'artisanat, hors combat."""

    def decide(state: GameState, roller: Roller) -> list[Event]:
        sys = system_state(state)
        user = sys.characters.get(cid)
        if user is None or item_id not in user.inventory:
            raise CommandError("Tu n'as pas ce gadget.")
        if not broken(state, cid, item_id):
            raise CommandError("Ce gadget n'est pas en panne.")
        if sys.encounter is not None and not sys.encounter.over:
            raise CommandError("Pas le temps de bricoler pendant un combat.")
        draft = Draft(state, roller)
        value = user.target(SKILLS["craft"], "craft", "normal")
        roll = draft.roll(cid, "1d100", reason="réparation").total
        out = resolve(roll, value)
        draft.emit(
            TestMade(
                character_id=cid,
                characteristic=SKILLS["craft"],
                skill="craft",
                difficulty="normal",
                roll=out.roll,
                target=out.target,
                success=out.success,
                margin=out.margin,
                double=out.double,
            )
        )
        draft.emit(GadgetRepaired(character_id=cid, item_id=item_id, success=out.success))
        return []

    service.execute(game_id, decide)
