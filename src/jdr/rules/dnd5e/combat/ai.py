"""IA des monstres, à base de règles simples (sans LLM).

Le monstre vise l'ennemi debout le plus proche (le plus blessé en cas
d'égalité). S'il a une arme à distance et personne au contact, il tire sans
bouger ; sinon il s'approche par le plus court chemin et frappe au contact.
"""

from jdr.core.draft import Draft
from jdr.core.grid import rect_gap
from jdr.rules.dnd5e.combat.engine import find_path, move, profiles, resolve_attack
from jdr.rules.dnd5e.combat.engine import free_at as free
from jdr.rules.dnd5e.combat.events import ActionTaken
from jdr.rules.dnd5e.combat.model import FEET_PER_CELL
from jdr.rules.dnd5e.combat.reducers import encounter


def monster_turn(draft: Draft, combatant_id: str) -> None:
    enc = encounter(draft.state)
    me = enc.combatants[combatant_id]
    targets = enc.enemies_of(me)
    if not targets:
        return
    target = min(targets, key=lambda t: (me.feet_to(t), t.hp, t.combatant_id))
    options = profiles(draft, me)
    melee = next((p for p in options if p.kind == "melee"), None)
    ranged = next((p for p in options if p.kind == "ranged"), None)
    engaged = any(me.feet_to(e) <= FEET_PER_CELL for e in targets)

    if ranged and not engaged and me.feet_to(target) <= (ranged.normal_range or 0):
        draft.emit(ActionTaken(combatant_id=combatant_id, action="attack"))
        resolve_attack(draft, combatant_id, target.combatant_id, ranged)
        return
    if melee is None:
        return
    if me.feet_to(target) > melee.reach:
        reach = melee.reach // FEET_PER_CELL
        path = find_path(
            enc, me, lambda cell: rect_gap(cell, me.size, target.pos, target.size) <= reach
        )
        if path:
            steps = me.movement_left // FEET_PER_CELL
            path = path[:steps]
            # Ne pas finir sur une case occupée par un allié.
            while path and not free(encounter(draft.state), combatant_id, path[-1]):
                path.pop()
            if path:
                move(draft, combatant_id, path)
    me = encounter(draft.state).combatants[combatant_id]
    if me.down or encounter(draft.state).over:
        return
    target = encounter(draft.state).combatants[target.combatant_id]
    if not target.dead and me.feet_to(target) <= melee.reach:
        draft.emit(ActionTaken(combatant_id=combatant_id, action="attack"))
        resolve_attack(draft, combatant_id, target.combatant_id, melee)
    elif ranged and me.feet_to(target) <= (ranged.long_range or 0):
        draft.emit(ActionTaken(combatant_id=combatant_id, action="attack"))
        resolve_attack(draft, combatant_id, target.combatant_id, ranged)
