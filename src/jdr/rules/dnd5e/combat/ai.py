"""IA des monstres, à base de règles simples (sans LLM).

Le monstre vise l'ennemi debout le plus proche (le plus blessé en cas
d'égalité). S'il a une arme à distance et personne au contact, il tire sans
bouger ; sinon il s'approche par le plus court chemin et frappe au contact.
"""

from jdr.core.draft import Draft
from jdr.rules.dnd5e.combat.engine import find_path, move, profiles, resolve_attack
from jdr.rules.dnd5e.combat.events import ActionTaken
from jdr.rules.dnd5e.combat.model import FEET_PER_CELL, distance
from jdr.rules.dnd5e.combat.reducers import encounter


def monster_turn(draft: Draft, combatant_id: str) -> None:
    enc = encounter(draft.state)
    me = enc.combatants[combatant_id]
    targets = enc.enemies_of(me)
    if not targets:
        return
    target = min(targets, key=lambda t: (distance(me.pos, t.pos), t.hp, t.combatant_id))
    options = profiles(draft, me)
    melee = next((p for p in options if p.kind == "melee"), None)
    ranged = next((p for p in options if p.kind == "ranged"), None)
    engaged = any(distance(me.pos, e.pos) <= FEET_PER_CELL for e in targets)

    if ranged and not engaged and distance(me.pos, target.pos) <= (ranged.normal_range or 0):
        draft.emit(ActionTaken(combatant_id=combatant_id, action="attack"))
        resolve_attack(draft, combatant_id, target.combatant_id, ranged)
        return
    if melee is None:
        return
    if distance(me.pos, target.pos) > melee.reach:
        path = find_path(enc, me, lambda cell: distance(cell, target.pos) <= melee.reach)
        if path:
            steps = me.movement_left // FEET_PER_CELL
            path = path[:steps]
            # Ne pas finir sur une case occupée par un allié.
            while path and encounter(draft.state).at(path[-1]) is not None:
                path.pop()
            if path:
                move(draft, combatant_id, path)
    me = encounter(draft.state).combatants[combatant_id]
    if me.down or encounter(draft.state).over:
        return
    target = encounter(draft.state).combatants[target.combatant_id]
    if not target.dead and distance(me.pos, target.pos) <= melee.reach:
        draft.emit(ActionTaken(combatant_id=combatant_id, action="attack"))
        resolve_attack(draft, combatant_id, target.combatant_id, melee)
    elif ranged and distance(me.pos, target.pos) <= (ranged.long_range or 0):
        draft.emit(ActionTaken(combatant_id=combatant_id, action="attack"))
        resolve_attack(draft, combatant_id, target.combatant_id, ranged)
