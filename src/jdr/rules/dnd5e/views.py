"""Vues du système 5e pour les écrans : la TV (publique) et le téléphone (privé).

Le téléphone n'a aucun écran codé en dur : il affiche des sections et des
actions décrites ici. Un autre système de règles fournira ses propres vues
dans le même format.
"""

from typing import Any

from jdr.core.state import GameState
from jdr.i18n import t
from jdr.rules.dnd5e.character import Character
from jdr.rules.dnd5e.combat.engine import attack_profiles, in_reach, reachable
from jdr.rules.dnd5e.combat.model import FEET_PER_CELL, Combatant, Encounter, distance
from jdr.rules.dnd5e.data import label, srd
from jdr.rules.dnd5e.progression import next_threshold
from jdr.rules.dnd5e.rules import ABILITIES, SKILLS
from jdr.rules.dnd5e.state import system_state

View = dict[str, Any]


def _look(state: GameState, character_id: str) -> View | None:
    a = state.appearances.get(character_id)
    return a.model_dump() if a else None


def _token(c: Combatant, state: GameState | None) -> View:
    return {
        "appearance": _look(state, c.combatant_id) if state and c.team == "party" else None,
        "id": c.combatant_id,
        "name": c.name,
        "ref": c.ref,
        "team": c.team,
        "x": c.pos[0],
        "y": c.pos[1],
        "hp": c.hp,
        "hp_max": c.hp_max,
        "ac": c.ac,
        "down": c.down,
        "dead": c.dead,
        "conditions": sorted(c.conditions),
    }


def encounter_view(enc: Encounter | None, state: GameState | None = None) -> View | None:
    if enc is None:
        return None
    return {
        "width": enc.width,
        "height": enc.height,
        "walls": [list(w) for w in sorted(enc.walls)],
        "decor": [{"kind": d.kind, "x": d.at[0], "y": d.at[1]} for d in enc.decor],
        "tokens": [_token(c, state) for c in enc.combatants.values()],
        "order": enc.order,
        "active": enc.active.combatant_id if enc.order else None,
        "round": enc.round,
        "winner": enc.winner,
    }


def tv_view(state: GameState, log: list[str]) -> View:
    sys = system_state(state)
    return {
        "game": {"id": state.game_id, "name": state.name},
        "players": [{"id": p.player_id, "name": p.name} for p in state.players.values()],
        "characters": [
            {
                "id": c.character_id,
                "name": c.name,
                "player_id": c.player_id,
                "class": label("classes", c.class_id),
                "hp": c.hp,
                "hp_max": c.hp_max,
                "appearance": _look(state, c.character_id),
            }
            for c in sys.characters.values()
        ],
        "encounter": encounter_view(sys.encounter, state),
        "log": log[-40:],
    }


def _ability_help(a: str) -> str:
    return t("dnd5e.help.ability", name=label("abilities", a), what=t(f"dnd5e.help.abilities.{a}"))


def _skill_help(s: str) -> str:
    return t(
        "dnd5e.help.skill",
        name=label("skills", s),
        ability=label("abilities", SKILLS[s]),
        what=t(f"dnd5e.help.skills.{s}"),
    )


def _sheet(c: Character, hp: int | None = None) -> list[View]:
    title = f"{label('species', c.species_id)} {label('classes', c.class_id)} niv. {c.level}"
    return [
        {
            "title": title,
            "fields": [
                {
                    "label": "PV",
                    "value": f"{c.hp if hp is None else hp}/{c.hp_max}",
                    "help": t("dnd5e.help.hp"),
                },
                {"label": "CA", "value": c.armor_class, "help": t("dnd5e.help.ac")},
                {"label": "Vitesse", "value": f"{c.speed} pi", "help": t("dnd5e.help.speed")},
                {
                    "label": "Maîtrise",
                    "value": f"+{c.proficiency}",
                    "help": t("dnd5e.help.proficiency"),
                },
                {"label": "Expérience", "value": _xp_value(c), "help": t("dnd5e.help.xp")},
            ],
        },
        {
            "title": "Caractéristiques",
            "fields": [
                {
                    "label": label("abilities", a),
                    "value": f"{c.score(a)} ({c.mod(a):+d})",
                    "help": _ability_help(a),
                }
                for a in ABILITIES
            ],
        },
        {
            "title": "Compétences",
            "fields": [
                {
                    "label": label("skills", s),
                    "value": f"{c.skill_bonus(s):+d}",
                    "help": _skill_help(s),
                }
                for s in sorted(c.skills)
            ],
        },
    ]


def _xp_value(c: Character) -> str:
    goal = next_threshold(c.level)
    return f"{c.xp} XP" if goal is None else f"{c.xp} / {goal} XP"


def _item_note(item_id: str) -> str:
    data = srd()
    if (potion := data.consumables.get(item_id)) is not None:
        return f"Rend {potion.dice} PV"
    if (weapon := data.weapons.get(item_id)) is not None and weapon.damage:
        return f"Dégâts {weapon.damage}"
    if (armor := data.armor.get(item_id)) is not None:
        return f"CA +{armor.base_ac}" if armor.category == "shield" else f"CA {armor.base_ac}"
    return ""


def inventory_view(state: GameState, c: Character) -> list[View]:
    """L'inventaire au téléphone, avec ce qu'on peut faire de chaque objet maintenant."""
    data = srd()
    sys = system_state(state)
    enc = sys.encounter
    fighting = enc is not None and not enc.over and c.character_id in enc.combatants
    others = [o for o in sys.characters.values() if o.character_id != c.character_id]
    drink_targets: list[View] = []
    can_drink = True
    if fighting:
        assert enc is not None
        me = enc.combatants[c.character_id]
        can_drink = enc.active.combatant_id == me.combatant_id and me.can_act and not me.bonus_used
        near = [
            o
            for o in others
            if (f := enc.combatants.get(o.character_id)) is not None
            and not f.dead
            and distance(me.pos, f.pos) <= FEET_PER_CELL
        ]
        drink_targets = [{"value": o.character_id, "label": o.name} for o in near]
    else:
        drink_targets = [{"value": o.character_id, "label": o.name} for o in others]
    items: list[View] = []
    for i in c.inventory.values():
        info = data.item(i.item_id)
        actions: list[View] = []
        if i.item_id in data.consumables and can_drink:
            targets = [{"value": c.character_id, "label": "Moi"}, *drink_targets]
            actions.append({"op": "use", "label": "Boire", "targets": targets})
        if not fighting:
            if i.item_id in data.weapons or i.item_id in data.armor:
                op = "unequip" if i.equipped else "equip"
                actions.append({"op": op, "label": "Ranger" if i.equipped else "Équiper"})
            if others:
                give = [{"value": o.character_id, "label": o.name} for o in others]
                actions.append({"op": "give", "label": "Donner", "targets": give})
        items.append(
            {
                "id": i.item_id,
                "label": label("items", i.item_id, info.name if info else i.item_id),
                "quantity": i.quantity,
                "equipped": i.equipped,
                "note": _item_note(i.item_id),
                "actions": actions,
            }
        )
    items.sort(key=lambda v: (not v["equipped"], v["label"]))
    return items


def _combat_actions(state: GameState, enc: Encounter, me: Combatant) -> list[View]:
    actions: list[View] = []
    if not me.action_used:
        sys = system_state(state)
        targets = [
            {"value": t.combatant_id, "label": f"{t.name} ({t.hp}/{t.hp_max} PV)"}
            for t in enc.enemies_of(me)
            if any(in_reach(me, t, p) for p in attack_profiles(enc, me, sys))
        ]
        if targets:
            actions.append(
                {"id": "attack", "label": "Attaquer", "param": "target", "options": targets}
            )
        actions += [
            {"id": "dash", "label": "Foncer"},
            {"id": "dodge", "label": "Esquiver"},
            {"id": "disengage", "label": "Se désengager"},
        ]
    if me.movement_left >= FEET_PER_CELL:
        cells = [list(c) for c in reachable(enc, me)]
        if cells:
            actions.append(
                {
                    "id": "move",
                    "label": f"Se déplacer ({me.movement_left} pi)",
                    "param": "cell",
                    "cells": cells,
                }
            )
    actions.append({"id": "end_turn", "label": "Finir le tour"})
    return actions


def player_view(state: GameState, player_id: str) -> View:
    sys = system_state(state)
    mine = [c for c in sys.characters.values() if c.player_id == player_id]
    free = [c for c in sys.characters.values() if c.player_id is None]
    enc = sys.encounter
    characters = []
    for c in mine:
        actions: list[View] = []
        status = None
        if enc is not None and not enc.over and c.character_id in enc.combatants:
            me = enc.combatants[c.character_id]
            status = {"hp": me.hp, "hp_max": me.hp_max, "conditions": sorted(me.conditions)}
            if enc.active.combatant_id == me.combatant_id and me.can_act:
                actions = _combat_actions(state, enc, me)
        characters.append(
            {
                "id": c.character_id,
                "name": c.name,
                "appearance": _look(state, c.character_id),
                "sections": _sheet(c),
                "inventory": inventory_view(state, c),
                "combat": status,
                "your_turn": bool(actions),
                "actions": actions,
            }
        )
    characters.sort(key=lambda v: not v["your_turn"])
    return {
        "player": {"id": player_id, "name": state.players[player_id].name},
        "characters": characters,
        "claimable": [
            {"id": c.character_id, "name": c.name, "class": label("classes", c.class_id)}
            for c in free
        ],
        "encounter": encounter_view(enc, state),
    }
