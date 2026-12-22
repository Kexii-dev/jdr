"""Vues du système 5e pour les écrans : la TV (publique) et le téléphone (privé).

Le téléphone n'a aucun écran codé en dur : il affiche des sections et des
actions décrites ici. Un autre système de règles fournira ses propres vues
dans le même format.
"""

from typing import Any

from jdr.core.state import GameState
from jdr.core.zones import zone
from jdr.i18n import t
from jdr.rules.dnd5e.character import Character
from jdr.rules.dnd5e.combat.engine import attack_profiles, in_reach, reachable
from jdr.rules.dnd5e.combat.model import (
    DEFLATED_SLOW,
    FEET_PER_CELL,
    Combatant,
    Encounter,
    distance,
)
from jdr.rules.dnd5e.data import gendered_label, label, srd
from jdr.rules.dnd5e.features import CANTRIPS, features_of, usable, uses_label
from jdr.rules.dnd5e.progression import next_threshold
from jdr.rules.dnd5e.rules import ABILITIES, SKILLS
from jdr.rules.dnd5e.state import system_state
from jdr.rules.gadgets import broken, gadget_actions, gadgets, help_text

View = dict[str, Any]


def _look(state: GameState, character_id: str) -> View | None:
    a = state.appearances.get(character_id)
    return a.model_dump() if a else None


def _token(c: Combatant, state: GameState | None) -> View:
    hero = state is not None and c.team == "party"
    pc = system_state(state).characters.get(c.ref) if state and hero else None
    return {
        "appearance": _look(state, c.combatant_id) if state and c.team == "party" else None,
        "gender": pc.gender if pc else None,
        # Classe du personnage : le plateau 3D choisit sa figurine d'après elle.
        "figure": pc.class_id if pc else None,
        "id": c.combatant_id,
        "name": c.name,
        "ref": c.ref,
        "team": c.team,
        "x": c.pos[0],
        "y": c.pos[1],
        "w": c.w,
        "h": c.h,
        "hp": c.hp,
        "hp_max": c.hp_max,
        "ac": c.ac,
        "down": c.down,
        "dead": c.dead,
        "conditions": conditions(c),
    }


def conditions(c: Combatant) -> list[str]:
    """États du combattant, puis ceux de son équipement à vapeur."""
    out = sorted(c.conditions)
    if c.pressure_max:
        out.append(f"Pression {c.pressure}/{c.pressure_max}" if c.pressure else "Armure à plat")
    if c.shield:
        out.append(f"Champ galvanique (+{c.shield} CA)")
    return out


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
                "class": gendered_label("classes", c.class_id, c.gender),
                "hp": c.hp,
                "hp_max": c.hp_max,
                "gender": c.gender,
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


def kind_label(c: Character) -> str:
    """Espèce et classe, accordées au genre du personnage."""
    species = gendered_label("species", c.species_id, c.gender)
    return f"{species} {gendered_label('classes', c.class_id, c.gender)}"


def _cantrip(c: Character) -> list[View]:
    """Le sort d'attaque du lanceur de sorts, s'il en a un."""
    cantrip = CANTRIPS.get(c.class_id)
    ability = srd().classes[c.class_id].spellcasting_ability
    if cantrip is None or ability is None:
        return []
    return [
        {
            "label": label("items", cantrip.spell_id),
            "value": f"{c.mod(ability) + c.proficiency:+d}, {cantrip.dice(c.level)}",
            "help": t(
                "dnd5e.help.cantrip",
                ability=label("abilities", ability),
                cells=cantrip.reach_feet // FEET_PER_CELL,
            ),
        }
    ]


def _sheet(c: Character, hp: int | None = None) -> list[View]:
    title = f"{kind_label(c)} niv. {c.level}"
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
                *_cantrip(c),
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
        extra = ""
        if weapon.ammo:
            extra += f", munitions : {label('items', weapon.ammo, weapon.ammo)}"
        if weapon.misfire:
            extra += ", s'enraye sur un 1"
        return f"Dégâts {weapon.damage}{extra}"
    if (gadget := gadgets("dnd5e").get(item_id)) is not None:
        return help_text(gadget)
    if (armor := data.armor.get(item_id)) is not None:
        note = f"CA +{armor.base_ac}" if armor.category == "shield" else f"CA {armor.base_ac}"
        if armor.pressure:
            note += (
                f", à vapeur : +{armor.boost} dégâts au contact pendant {armor.pressure} rounds"
                f" par cellule, -{DEFLATED_SLOW} pi à plat"
            )
        return note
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
    can_act = not fighting or (
        enc is not None
        and enc.active.combatant_id == c.character_id
        and enc.combatants[c.character_id].can_act
        and not enc.combatants[c.character_id].action_used
    )
    allies = drink_targets if fighting else []
    items: list[View] = []
    for i in c.inventory.values():
        info = data.item(i.item_id)
        actions: list[View] = gadget_actions(
            state,
            c.character_id,
            i.item_id,
            can_act and c.hp > 0,
            fighting,
            allies,
            lambda n: _foes_within(enc, c.character_id, n),
        )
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
                "note": "En panne"
                if broken(state, c.character_id, i.item_id)
                else _item_note(i.item_id),
                "actions": actions,
            }
        )
    items.sort(key=lambda v: (not v["equipped"], v["label"]))
    return items


def _foes_within(enc: Encounter | None, cid: str, cells: int) -> list[dict[str, str]]:
    if enc is None or cid not in enc.combatants:
        return []
    me = enc.combatants[cid]
    return [
        {"value": o.combatant_id, "label": o.name}
        for o in enc.enemies_of(me)
        if me.feet_to(o) <= cells * FEET_PER_CELL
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
        if me.pressure_max and me.pressure < me.pressure_max:
            actions.append({"id": "pressurize", "label": "Remettre la pression (1 cellule)"})
        if me.jammed:
            names = ", ".join(label("items", w, w) for w in sorted(me.jammed))
            actions.append({"id": "clear", "label": f"Désenrayer : {names}"})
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


def attack_radius(enc: Encounter, me: Combatant, state: GameState) -> int:
    """Portée maximale des attaques du combattant, en cases."""
    feet = 0
    for p in attack_profiles(enc, me, system_state(state)):
        far = p.reach if p.kind == "melee" else 0
        if p.long_range is not None:
            far = max(far, p.long_range)
        feet = max(feet, far)
    return feet // FEET_PER_CELL


def heal_sources(state: GameState, enc: Encounter, me: Combatant) -> list[View]:
    """Ce qui permet de soigner en combat ce tour-ci : objets au contact, capacités de classe."""
    data = srd()
    sys = system_state(state)
    c = sys.characters.get(me.ref)
    if c is None:
        return []
    allies = [
        o for o in enc.combatants.values() if o.team == me.team and o.kind == "pc" and not o.dead
    ]

    def in_range(feet: int) -> list[str]:
        if feet == 0:
            return [me.combatant_id]
        return [o.combatant_id for o in allies if distance(me.pos, o.pos) <= feet]

    def cells(feet: int) -> list[list[int]]:
        if feet == 0:
            return [list(me.pos)]
        around = zone(me.pos, feet // FEET_PER_CELL, enc.width, enc.height, enc.walls)
        return [list(me.pos), *around]

    sources: list[View] = []
    if not me.bonus_used:
        sources += [
            {
                "value": f"item:{i.item_id}",
                "label": label("items", i.item_id, data.consumables[i.item_id].name),
                "zone": cells(FEET_PER_CELL),
                "targets": in_range(FEET_PER_CELL),
            }
            for i in c.inventory.values()
            if i.item_id in data.consumables
        ]
    for f in features_of(c):
        spent = me.bonus_used if f.timing == "bonus" else me.action_used
        if spent or not usable(c, f):
            continue
        sources.append(
            {
                "value": f"ability:{f.feature_id}",
                "label": f"{f.label} ({uses_label(c, f)})",
                "zone": cells(f.reach_feet),
                "targets": in_range(f.reach_feet),
            }
        )
    return sources


def abilities_view(state: GameState, c: Character) -> list[View]:
    """Les capacités de soin au téléphone (même forme que l'inventaire).

    Hors combat, on les utilise d'ici ; en combat, elles passent par l'action Soigner.
    """
    sys = system_state(state)
    enc = sys.encounter
    fighting = enc is not None and not enc.over and c.character_id in enc.combatants
    everyone = [{"value": c.character_id, "label": "Moi"}] + [
        {"value": o.character_id, "label": o.name}
        for o in sys.characters.values()
        if o.character_id != c.character_id
    ]
    items: list[View] = []
    for f in features_of(c):
        actions: list[View] = []
        if not fighting and usable(c, f):
            targets = everyone if f.reach_feet else everyone[:1]
            actions.append({"op": "heal", "label": "Utiliser", "targets": targets})
        items.append(
            {
                "id": f"ability:{f.feature_id}",
                "label": f.label,
                "quantity": 1,
                "equipped": False,
                "note": f"{uses_label(c, f).capitalize()}. {f.help}",
                "actions": actions,
            }
        )
    return items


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
            status = {"hp": me.hp, "hp_max": me.hp_max, "conditions": conditions(me)}
            if enc.active.combatant_id == me.combatant_id and me.can_act:
                actions = _combat_actions(state, enc, me)
                radius = attack_radius(enc, me, state)
                status["attack_zone"] = zone(me.pos, radius, enc.width, enc.height, enc.walls)
                if sources := heal_sources(state, enc, me):
                    actions.insert(
                        -1,
                        {"id": "heal", "label": "Soigner", "param": "target", "sources": sources},
                    )
        characters.append(
            {
                "id": c.character_id,
                "name": c.name,
                "gender": c.gender,
                "appearance": _look(state, c.character_id),
                "sections": _sheet(c),
                "inventory": inventory_view(state, c),
                "abilities": abilities_view(state, c),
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
            {
                "id": c.character_id,
                "name": c.name,
                "gender": c.gender,
                "class": gendered_label("classes", c.class_id, c.gender),
            }
            for c in free
        ],
        "encounter": encounter_view(enc, state),
    }
