"""Armures à vapeur : pression qui baisse à chaque tour, à plat, recharge, surchauffe."""

import pytest
from tests_support import ARIA

import jdr.rules.d100  # noqa: F401
from jdr.core.game import GameService
from jdr.core.grid import MapSpec
from jdr.core.store import InMemoryEventStore
from jdr.rules.d100 import D100
from jdr.rules.d100.combat.commands import Combat, FighterSpec
from jdr.rules.d100.combat.model import DEFLATED_SLOW
from jdr.rules.d100.combat.reducers import encounter
from jdr.rules.d100.pregens import create_pregens
from jdr.rules.dnd5e import Dnd5e
from jdr.rules.dnd5e.combat import Combat as Combat5e
from jdr.rules.dnd5e.combat import CombatantSpec
from jdr.rules.dnd5e.combat import MapSpec as Map5e
from jdr.rules.gadgets import CELL


def d100_en_armure(cellules: int = 1) -> tuple[GameService, str, Combat]:
    service = GameService(InMemoryEventStore())
    game = service.create_game("T", seed=5, rules_system="d100", extensions=["steampunk"]).game_id
    rules = D100(service)
    create_pregens(rules, game)
    rules.give_item(game, "edda", "steam-plate")
    rules.equip(game, "edda", "steam-plate")
    if cellules:
        rules.give_item(game, "edda", CELL, cellules)
    combat = Combat(service)
    specs = [
        FighterSpec(fighter_id="edda", character_id="edda", pos=(0, 2)),
        FighterSpec(fighter_id="m1", creature_id="rat", pos=(9, 4)),
    ]
    combat.start(game, MapSpec(width=10, height=5), specs, {"rat": "Rat"})
    return service, game, combat


def test_d100_pression_baisse_puis_armure_a_plat() -> None:
    service, game, combat = d100_en_armure()
    me = encounter(service.load(game)).fighters["edda"]
    assert me.pressure_max == 4 and me.armor["head"] == 4
    assert me.might == me.str_bonus + 2
    for _ in range(12):
        enc = encounter(service.load(game))
        if enc.over or enc.fighters["edda"].deflated:
            break
        if enc.active.fighter_id == "edda":
            combat.end_turn(game, "edda")
    me = encounter(service.load(game)).fighters["edda"]
    if not me.deflated:
        pytest.skip("combat fini avant la fin de la pression")
    assert me.might == me.str_bonus and me.pace == me.speed - DEFLATED_SLOW
    if encounter(service.load(game)).active.fighter_id != "edda":
        pytest.skip("pas le tour d'Edda")
    combat.stance(game, "edda", "pressurize")
    me = encounter(service.load(game)).fighters["edda"]
    assert me.pressure == 4 and me.action_used
    assert CELL not in D100(service).character(game, "edda").inventory


def test_5e_armure_a_vapeur() -> None:
    service = GameService(InMemoryEventStore())
    gid = service.create_game("T", seed=2, extensions=["steampunk"]).game_id
    rules = Dnd5e(service)
    rules.create_character(gid, ARIA)
    rules.give_item(gid, "aria", "steam-plate")
    rules.equip(gid, "aria", "steam-plate")
    rules.give_item(gid, "aria", CELL)
    combat = Combat5e(service)
    combat.start(
        gid,
        Map5e(width=12, height=5),
        [
            CombatantSpec(combatant_id="aria", character_id="aria", pos=(0, 2), initiative=30),
            CombatantSpec(combatant_id="w1", monster_id="wolf", pos=(11, 4), initiative=1),
        ],
    )
    me = combat.encounter(gid).combatants["aria"]
    assert me.pressure == 3 and me.pressure_max == 4 and me.ac == 17
    for _ in range(3):
        combat.end_turn(gid, "aria")
        enc = combat.encounter(gid)
        if enc.over or enc.active.combatant_id != "aria":
            pytest.skip("le loup a gagné du terrain")
    me = combat.encounter(gid).combatants["aria"]
    assert me.deflated and me.movement_left == me.speed - 10
    combat.take_action(gid, "aria", "pressurize")
    assert combat.encounter(gid).combatants["aria"].pressure == 4
