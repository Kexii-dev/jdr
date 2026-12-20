"""Vues du système 5e pour les écrans : la TV (publique) et le téléphone (privé).

Le téléphone n'a aucun écran codé en dur : il affiche des sections et des
actions décrites ici. Un autre système de règles fournira ses propres vues
dans le même format.
"""

from typing import Any

from jdr.core.state import GameState
from jdr.rules.dnd5e.character import Character
from jdr.rules.dnd5e.combat.engine import attack_profiles, in_reach, reachable
from jdr.rules.dnd5e.combat.model import FEET_PER_CELL, Combatant, Encounter
from jdr.rules.dnd5e.data import label, srd
from jdr.rules.dnd5e.rules import ABILITIES
from jdr.rules.dnd5e.state import system_state

View = dict[str, Any]


def _token(c: Combatant) -> View:
    return {
        "id": c.combatant_id,
        "name": c.name,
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


def encounter_view(enc: Encounter | None) -> View | None:
    if enc is None:
        return None
    return {
        "width": enc.width,
        "height": enc.height,
        "walls": [list(w) for w in sorted(enc.walls)],
        "tokens": [_token(c) for c in enc.combatants.values()],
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
            }
            for c in sys.characters.values()
        ],
        "encounter": encounter_view(sys.encounter),
        "log": log[-40:],
    }


def _sheet(c: Character, hp: int | None = None) -> list[View]:
    data = srd()
    title = f"{label('species', c.species_id)} {label('classes', c.class_id)} niv. {c.level}"
    return [
        {
            "title": title,
            "fields": [
                {"label": "PV", "value": f"{c.hp if hp is None else hp}/{c.hp_max}"},
                {"label": "CA", "value": c.armor_class},
                {"label": "Vitesse", "value": f"{c.speed} pi"},
                {"label": "Maîtrise", "value": f"+{c.proficiency}"},
            ],
        },
        {
            "title": "Caractéristiques",
            "fields": [
                {"label": label("abilities", a), "value": f"{c.score(a)} ({c.mod(a):+d})"}
                for a in ABILITIES
            ],
        },
        {
            "title": "Compétences",
            "fields": [
                {"label": label("skills", s), "value": f"{c.skill_bonus(s):+d}"}
                for s in sorted(c.skills)
            ],
        },
        {
            "title": "Inventaire",
            "fields": [
                {
                    "label": label("items", i.item_id, (data.item(i.item_id) or c).name),
                    "value": ("équipé" if i.equipped else "")
                    + (f" x{i.quantity}" if i.quantity > 1 else ""),
                }
                for i in c.inventory.values()
            ],
        },
    ]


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
                "sections": _sheet(c),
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
        "encounter": encounter_view(enc),
    }
