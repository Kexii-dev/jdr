"""Vues du système d100 pour les écrans : la TV (publique) et le téléphone (privé).

Même format que les vues 5e : le téléphone affiche des sections et des actions.
"""

from typing import Any

from jdr.core.identity import Gender
from jdr.core.state import GameState
from jdr.core.zones import zone
from jdr.i18n import gendered, t
from jdr.rules.d100.abilities import remaining, talents_of, uses_label
from jdr.rules.d100.character import Character, InventoryItem
from jdr.rules.d100.combat.engine import ammo_left, reachable, targets, weapon_of
from jdr.rules.d100.combat.model import DEFLATED_SLOW, Encounter, Fighter, cells_between
from jdr.rules.d100.data import catalog
from jdr.rules.d100.events import TestMade
from jdr.rules.d100.progression import CHARACTERISTIC_STEP, characteristic_cost, skill_cost
from jdr.rules.d100.rules import CHARACTERISTICS, RANK_BONUS, SKILLS, UNTRAINED
from jdr.rules.d100.state import system_state
from jdr.rules.gadgets import broken, gadget_actions, gadgets, help_text

View = dict[str, Any]


def label(kind: str, key: str) -> str:
    """Nom traduit (`d100.<kind>.<key>`), ou la clé elle-même s'il manque."""
    full = f"d100.{kind}.{key}"
    text = t(full)
    return key if text == full else text


def gendered_label(kind: str, key: str, gender: Gender | None) -> str:
    """Nom accordé au genre du personnage (« Inquisitrice », « Rebouteux »)."""
    return gendered(f"d100.{kind}.{key}", gender)


def _look(state: GameState, character_id: str) -> View | None:
    a = state.appearances.get(character_id)
    return a.model_dump() if a else None


def _token(f: Fighter, state: GameState) -> View:
    armor = max(f.armor.values(), default=0)
    pc = system_state(state).characters.get(f.ref) if f.kind == "pc" else None
    return {
        "appearance": _look(state, f.ref) if f.kind == "pc" else None,
        "gender": pc.gender if pc else None,
        # Vocation du personnage : le plateau 3D choisit sa figurine d'après elle.
        "figure": pc.vocation if pc else None,
        "id": f.fighter_id,
        "name": f.name,
        "ref": f.ref,
        "team": f.team,
        "x": f.pos[0],
        "y": f.pos[1],
        "w": f.w,
        "h": f.h,
        "hp": max(0, f.wounds),
        "hp_max": f.wounds_max,
        "ac": armor,
        "summary": f"{max(0, f.wounds)}/{f.wounds_max} blessures · armure {armor}",
        "down": f.down,
        "dead": f.dead,
        "conditions": _conditions(f),
    }


def _conditions(f: Fighter) -> list[str]:
    """Séquelles, puis l'état de l'équipement à vapeur."""
    out = [i.name for i in f.injuries]
    if f.pressure_max:
        out.append(f"Pression {f.pressure}/{f.pressure_max}" if f.pressure else "Armure à plat")
    if f.shield:
        out.append(f"Champ galvanique (+{f.shield})")
    return out


def encounter_view(enc: Encounter | None, state: GameState) -> View | None:
    if enc is None:
        return None
    return {
        "width": enc.width,
        "height": enc.height,
        "walls": [list(w) for w in sorted(enc.walls)],
        "decor": [{"kind": d.kind, "x": d.at[0], "y": d.at[1]} for d in enc.decor],
        "tokens": [_token(f, state) for f in enc.fighters.values()],
        "order": enc.order,
        "active": enc.active.fighter_id if enc.order else None,
        "round": enc.round,
        "winner": enc.winner,
    }


def _actions(enc: Encounter, me: Fighter, state: GameState) -> list[View]:
    actions: list[View] = []
    if not me.action_used:
        foes = [
            {"value": o.fighter_id, "label": f"{o.name} ({max(0, o.wounds)}/{o.wounds_max})"}
            for o in targets(enc, me)
        ]
        ammo = ammo_left(state, me)
        if me.weapon in me.jammed:
            actions.append({"id": "reload", "label": f"Désenrayer : {label('items', me.weapon)}"})
        elif me.weapon in me.unloaded and ammo != 0:
            actions.append({"id": "reload", "label": f"Recharger : {label('items', me.weapon)}"})
        elif foes and ammo != 0:
            shots = "" if ammo is None else f" ({ammo} coups)"
            actions.append(
                {"id": "attack", "label": f"Attaquer{shots}", "param": "target", "options": foes}
            )
        if me.pressure_max and me.pressure < me.pressure_max:
            actions.append({"id": "pressurize", "label": "Remettre la pression (1 cellule)"})
        actions += [
            {"id": "aim", "label": "Viser (+10)"},
            {"id": "defend", "label": "En garde (+20)"},
            {"id": "run", "label": "Courir"},
        ]
    if me.moves_left:
        cells = [list(c) for c in reachable(enc, me)]
        if cells:
            actions.append(
                {
                    "id": "move",
                    "label": f"Se déplacer ({me.moves_left} cases)",
                    "param": "cell",
                    "cells": cells,
                }
            )
    others = [w for w in me.weapons if w != me.weapon]
    if others:
        options = [{"value": w, "label": _weapon_state(me, w)} for w in others]
        actions.append(
            {
                "id": "draw",
                "label": f"Changer d'arme ({label('items', me.weapon)})",
                "param": "weapon",
                "options": options,
            }
        )
    actions.append({"id": "end_turn", "label": "Finir le tour"})
    return actions


def _weapon_state(me: Fighter, weapon: str) -> str:
    name = label("items", weapon)
    if weapon in me.jammed:
        return f"{name} (enrayée)"
    if weapon in me.unloaded:
        return f"{name} (vide)"
    return name


def _title(c: Character) -> str:
    return f"{label('origins', c.origin)}, {gendered_label('vocations', c.vocation, c.gender)}"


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
                "class": gendered_label("vocations", c.vocation, c.gender),
                "hp": c.wounds,
                "hp_max": c.wounds_max,
                "gender": c.gender,
                "appearance": _look(state, c.character_id),
            }
            for c in sys.characters.values()
        ],
        "encounter": encounter_view(sys.encounter, state),
        "log": log[-40:],
    }


def _skill_help(c: Character, s: str) -> str:
    base = label("characteristics", SKILLS[s])
    what = t(f"d100.help.skills.{s}")
    if c.skills.get(s):
        return t("d100.help.skill", what=what, characteristic=base)
    return t("d100.help.untrained", what=what, characteristic=base)


def _item_value(i: InventoryItem) -> str:
    parts = ["équipé"] if i.equipped else []
    if i.quantity > 1:
        parts.append(f"x{i.quantity}")
    return " ".join(parts)


def _item_help(item_id: str) -> str | None:
    data = catalog()
    if item_id in data.weapons:
        w = data.weapons[item_id]
        reach = "corps à corps" if w.reach == 1 else f"portée {w.reach} cases"
        strength = " + bonus de Force" if w.skill == "melee" else ""
        notes = [t(f"d100.help.qualities.{q}") for q in w.qualities]
        notes = [n for n in notes if not n.startswith("d100.help.")]
        if w.ammo:
            notes.append(f"munitions : {label('items', w.ammo)}")
        extra = f" {'; '.join(notes).capitalize()}." if notes else ""
        return f"Arme : dégâts {w.damage}{strength}, {reach}.{extra}"
    if item_id in data.armor:
        a = data.armor[item_id]
        zones = ", ".join(
            {"head": "tête", "torso": "torse", "arms": "bras", "legs": "jambes"}[z]
            for z in a.covers
        )
        steam = ""
        if a.pressure:
            steam = (
                f" À vapeur : +{a.boost} en Force pendant {a.pressure} rounds par cellule,"
                f" -{DEFLATED_SLOW} cases de déplacement à plat."
            )
        return f"Armure : protège de {a.protection} ({zones}).{steam}"
    if (g := gadgets("d100").get(item_id)) is not None:
        return help_text(g)
    return None


def sheet(c: Character) -> list[View]:
    trained = sorted((s for s in SKILLS if c.skills.get(s)), key=lambda s: label("skills", s))
    untrained = sorted((s for s in SKILLS if not c.skills.get(s)), key=lambda s: label("skills", s))
    return [
        {
            "title": _title(c),
            "fields": [
                {
                    "label": "Parcours",
                    "value": gendered_label("vocations", c.vocation, c.gender),
                    "help": t(
                        "d100.help.origin_vocation",
                        origin=t(f"d100.help.origins.{c.origin}"),
                        vocation=t(f"d100.help.vocations.{c.vocation}"),
                    ),
                },
                {
                    "label": "Blessures",
                    "value": f"{c.wounds}/{c.wounds_max}",
                    "help": t("d100.help.wounds"),
                },
                {"label": "Sursis", "value": c.reprieve, "help": t("d100.help.reprieve")},
                {
                    "label": "Effroi",
                    "value": f"{c.dread}/{c.dread_threshold}",
                    "help": t("d100.help.dread"),
                },
                {"label": "Souillure", "value": c.taint, "help": t("d100.help.taint")},
                {
                    "label": "Expérience",
                    "value": f"{c.xp} à dépenser ({c.xp_total} en tout)",
                    "help": t("d100.help.xp"),
                },
                *(
                    [
                        {
                            "label": "Troubles",
                            "value": ", ".join(c.troubles),
                            "help": t("d100.help.troubles"),
                        }
                    ]
                    if c.troubles
                    else []
                ),
                *(
                    [
                        {
                            "label": "Stigmates",
                            "value": ", ".join(c.stigmas),
                            "help": t("d100.help.stigmas"),
                        }
                    ]
                    if c.stigmas
                    else []
                ),
                *(
                    [
                        {
                            "label": "Séquelles",
                            "value": ", ".join(i.name for i in c.injuries),
                            "help": t("d100.help.injuries"),
                        }
                    ]
                    if c.injuries
                    else []
                ),
            ],
        },
        {
            "title": "Caractéristiques",
            "fields": [
                {
                    "label": label("characteristics", k),
                    "value": c.characteristics[k],
                    "help": t(
                        "d100.help.characteristic",
                        name=label("characteristics", k),
                        what=t(f"d100.help.characteristics.{k}"),
                    ),
                }
                for k in CHARACTERISTICS
            ],
        },
        {
            "title": "Compétences",
            "fields": [
                {
                    "label": label("skills", s) + " " + "●" * c.skills[s],
                    "value": c.skill_value(s),
                    "help": _skill_help(c, s),
                }
                for s in trained
            ],
        },
        {
            "title": "Sans formation",
            "fields": [
                {
                    "label": label("skills", s),
                    "value": c.skill_value(s),
                    "help": _skill_help(c, s),
                }
                for s in untrained
            ],
        },
    ]


def progress_view(c: Character) -> View:
    """Ce que le joueur peut acheter avec son XP, du moins cher au plus cher."""
    options: list[View] = []
    for skill in SKILLS:
        cost = skill_cost(c, skill)
        if cost is not None:
            rank = c.skills.get(skill, 0) + 1
            after = c.skill_value(skill) + (RANK_BONUS if rank > 1 else RANK_BONUS - UNTRAINED)
            options.append(
                {
                    "kind": "skill",
                    "key": skill,
                    "label": f"{label('skills', skill)}, rang {rank}",
                    "detail": f"{c.skill_value(skill)} → {min(100, after)}",
                    "cost": cost,
                }
            )
    for ch in CHARACTERISTICS:
        cost = characteristic_cost(c, ch)
        if cost is not None:
            value = c.characteristics[ch]
            options.append(
                {
                    "kind": "characteristic",
                    "key": ch,
                    "label": f"{label('characteristics', ch)} +{CHARACTERISTIC_STEP}",
                    "detail": f"{value} → {value + CHARACTERISTIC_STEP}",
                    "cost": cost,
                }
            )
    options.sort(key=lambda o: (o["cost"], o["label"]))
    affordable = [o for o in options if o["cost"] <= c.xp]
    cheapest = options[0]["cost"] if options else None
    return {"xp": c.xp, "options": affordable, "next": cheapest}


def _item_note(item_id: str) -> str:
    effect = catalog().consumables.get(item_id)
    if effect is None:
        text = (_item_help(item_id) or "").removeprefix("Arme : ").removeprefix("Armure : ")
        return text[:1].upper() + text[1:].rstrip(".")
    if effect.skill is not None:
        return f"Test de {label('skills', effect.skill)} : soigne 1 blessure + la marge"
    if effect.heal is not None:
        return f"Soigne {effect.heal} blessures"
    return f"Effroi -{effect.calm}"


def inventory_view(state: GameState, c: Character) -> list[View]:
    """L'inventaire au téléphone, avec ce qu'on peut faire de chaque objet maintenant."""
    data = catalog()
    sys = system_state(state)
    enc = sys.encounter
    fighting = enc is not None and not enc.over and c.character_id in enc.fighters
    others = [o for o in sys.characters.values() if o.character_id != c.character_id]
    can_use = c.alive
    near = others
    if fighting:
        assert enc is not None
        me = enc.fighters[c.character_id]
        can_use = enc.active.fighter_id == me.fighter_id and me.can_act and not me.action_used
        near = [
            o
            for o in others
            if (f := enc.fighters.get(o.character_id)) is not None
            and not f.dead
            and cells_between(me.pos, f.pos) <= 1
        ]
    items: list[View] = []
    for i in c.inventory.values():
        actions: list[View] = []
        out_of_order = broken(state, c.character_id, i.item_id)
        actions += gadget_actions(
            state,
            c.character_id,
            i.item_id,
            can_use,
            fighting,
            [{"value": o.character_id, "label": o.name} for o in near],
            lambda n: _foes_within(enc, c.character_id, n),
        )
        if i.item_id in data.consumables and can_use:
            targets = [{"value": c.character_id, "label": "Moi"}]
            targets += [{"value": o.character_id, "label": o.name} for o in near]
            actions.append({"op": "use", "label": "Utiliser", "targets": targets})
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
                "label": label("items", i.item_id),
                "quantity": i.quantity,
                "equipped": i.equipped,
                "note": "En panne" if out_of_order else _item_note(i.item_id),
                "actions": actions,
            }
        )
    items.sort(key=lambda v: (not v["equipped"], v["label"]))
    return items


def _foes_within(enc: Encounter | None, cid: str, cells: int) -> list[dict[str, str]]:
    if enc is None or cid not in enc.fighters:
        return []
    me = enc.fighters[cid]
    return [{"value": o.fighter_id, "label": o.name} for o in enc.foes_of(me) if me.gap(o) <= cells]


def heal_sources(state: GameState, enc: Encounter, me: Fighter) -> list[View]:
    """Ce qui soigne en combat ce tour-ci : consommables au contact, talents de vocation."""
    c = system_state(state).characters.get(me.ref)
    if c is None or me.action_used:
        return []
    allies = [
        o for o in enc.fighters.values() if o.team == me.team and o.kind == "pc" and not o.dead
    ]

    def in_range(reach: int) -> list[str]:
        return [o.fighter_id for o in allies if cells_between(me.pos, o.pos) <= reach]

    def cells(reach: int) -> list[list[int]]:
        return [list(me.pos), *zone(me.pos, reach, enc.width, enc.height, enc.walls)]

    data = catalog()
    sources: list[View] = [
        {
            "value": f"item:{i.item_id}",
            "label": label("items", i.item_id),
            "zone": cells(1),
            "targets": in_range(1),
        }
        for i in c.inventory.values()
        if i.item_id in data.consumables
    ]
    for tal in talents_of(c):
        if remaining(c, tal) < 1:
            continue
        sources.append(
            {
                "value": f"ability:{tal.talent_id}",
                "label": f"{tal.label} ({uses_label(c, tal)})",
                "zone": cells(tal.reach),
                "targets": in_range(tal.reach),
            }
        )
    return sources


def abilities_view(state: GameState, c: Character) -> list[View]:
    """Les talents de vocation au téléphone (même forme que l'inventaire)."""
    sys = system_state(state)
    enc = sys.encounter
    fighting = enc is not None and not enc.over and c.character_id in enc.fighters
    everyone = [{"value": c.character_id, "label": "Moi"}] + [
        {"value": o.character_id, "label": o.name}
        for o in sys.characters.values()
        if o.character_id != c.character_id
    ]
    items: list[View] = []
    for tal in talents_of(c):
        actions: list[View] = []
        if not fighting and c.alive and remaining(c, tal) > 0:
            targets = everyone if tal.reach else everyone[:1]
            actions.append({"op": "heal", "label": "Utiliser", "targets": targets})
        items.append(
            {
                "id": f"ability:{tal.talent_id}",
                "label": tal.label,
                "quantity": 1,
                "equipped": False,
                "note": f"{uses_label(c, tal).capitalize()}. {tal.help}",
                "actions": actions,
            }
        )
    return items


def _offers(c: Character, last: TestMade | None) -> list[View]:
    """Relancer son dernier test raté, contre un point de sursis."""
    if (
        last is None
        or last.character_id != c.character_id
        or last.success
        or last.reroll
        or c.reprieve < 1
    ):
        return []
    what = (
        label("skills", last.skill) if last.skill else label("characteristics", last.characteristic)
    )
    return [{"id": "reroll", "label": f"Relancer {what} ({c.name}, 1 sursis sur {c.reprieve})"}]


def player_view(state: GameState, player_id: str) -> View:
    sys = system_state(state)
    mine = [c for c in sys.characters.values() if c.player_id == player_id]
    free = [c for c in sys.characters.values() if c.player_id is None]
    enc = sys.encounter
    characters = []
    for c in mine:
        actions: list[View] = []
        status = None
        if enc is not None and not enc.over and c.character_id in enc.fighters:
            me = enc.fighters[c.character_id]
            status = {
                "hp": max(0, me.wounds),
                "hp_max": me.wounds_max,
                "conditions": _conditions(me),
                "unit": "blessures",
            }
            if enc.active.fighter_id == me.fighter_id and me.can_act:
                actions = _actions(enc, me, state)
                reach = weapon_of(me).reach
                status["attack_zone"] = zone(me.pos, reach, enc.width, enc.height, enc.walls)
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
                "sections": sheet(c),
                "inventory": inventory_view(state, c),
                "abilities": abilities_view(state, c),
                "progress": None if status else progress_view(c),
                "combat": status,
                "your_turn": bool(actions),
                "actions": actions,
                "offers": [] if status else _offers(c, sys.last_test),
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
                "class": gendered_label("vocations", c.vocation, c.gender),
            }
            for c in free
        ],
        "encounter": encounter_view(enc, state),
    }
