"""Automates et véhicules : combattants de plusieurs cases, en d100 et en 5e."""

import pytest
from tests_support import ARIA

import jdr.rules.d100  # noqa: F401
from jdr.core.game import CommandError, GameService
from jdr.core.grid import MapSpec, footprint, rect_gap
from jdr.core.store import InMemoryEventStore
from jdr.rules.d100 import D100
from jdr.rules.d100.combat import engine
from jdr.rules.d100.combat.commands import Combat, FighterSpec
from jdr.rules.d100.combat.events import Moved
from jdr.rules.d100.combat.reducers import encounter
from jdr.rules.d100.pregens import create_pregens
from jdr.rules.d100.views import encounter_view
from jdr.rules.dnd5e import Dnd5e
from jdr.rules.dnd5e.combat import Combat as Combat5e
from jdr.rules.dnd5e.combat import CombatantSpec
from jdr.rules.dnd5e.combat import MapSpec as Map5e
from jdr.rules.dnd5e.combat.engine import reachable as reachable5e


def test_geometrie_des_rectangles() -> None:
    assert footprint((1, 1), (2, 2)) == [(1, 1), (2, 1), (1, 2), (2, 2)]
    assert rect_gap((0, 0), (3, 2), (3, 0)) == 1  # juste à droite
    assert rect_gap((0, 0), (3, 2), (5, 5)) == 4
    assert rect_gap((2, 2), (2, 2), (1, 1)) == 1  # en diagonale


def d100_contre(creature: str, pos: tuple[int, int], seed: int = 3) -> tuple[GameService, str]:
    service = GameService(InMemoryEventStore())
    game = service.create_game(
        "T", seed=seed, rules_system="d100", extensions=["steampunk"]
    ).game_id
    create_pregens(D100(service), game)
    Combat(service).start(
        game,
        MapSpec(width=12, height=8),
        [
            FighterSpec(fighter_id="edda", character_id="edda", pos=(0, 3)),
            FighterSpec(fighter_id="m1", creature_id=creature, pos=pos),
        ],
        {creature: "Machine"},
    )
    return service, game


def test_d100_le_fourgon_occupe_six_cases() -> None:
    service, game = d100_contre("war-carriage", (6, 2))
    enc = encounter(service.load(game))
    van = enc.fighters["m1"]
    assert van.size == (3, 2) and len(van.cells) == 6
    assert enc.at((8, 3)) is van and enc.at((9, 3)) is None
    tokens = {t["id"]: t for t in encounter_view(enc, service.load(game))["tokens"]}  # type: ignore[index]
    assert tokens["m1"]["w"] == 3 and tokens["m1"]["h"] == 2


def test_d100_une_grande_machine_ne_deborde_pas() -> None:
    with pytest.raises(CommandError):
        d100_contre("steam-walker", (11, 7))


def test_d100_le_marcheur_vient_au_contact() -> None:
    service, game = d100_contre("steam-walker", (8, 3))
    for _ in range(10):
        enc = encounter(service.load(game))
        if enc.over or enc.fighters["m1"].gap(enc.fighters["edda"]) <= 1:
            break
        if enc.active.fighter_id == "edda":
            Combat(service).end_turn(game, "edda")
    enc = encounter(service.load(game))
    moves = [s.event for s in service.store.load(game) if isinstance(s.event, Moved)]
    assert moves and enc.fighters["m1"].gap(enc.fighters["edda"]) <= 1
    walker = enc.fighters["m1"]
    for cell in walker.cells:
        assert enc.inside(cell)
    # Edda, au contact, peut frapper le marcheur par n'importe quel côté.
    assert engine.in_reach(enc.fighters["edda"], walker)


def test_5e_le_marcheur_de_laiton() -> None:
    service = GameService(InMemoryEventStore())
    gid = service.create_game("T", seed=4, extensions=["steampunk"]).game_id
    rules = Dnd5e(service)
    rules.create_character(gid, ARIA)
    for item in ("chain-mail", "longsword"):
        rules.give_item(gid, "aria", item)
        rules.equip(gid, "aria", item)
    combat = Combat5e(service)
    combat.start(
        gid,
        Map5e(width=12, height=8),
        [
            CombatantSpec(combatant_id="aria", character_id="aria", pos=(0, 3), initiative=30),
            CombatantSpec(combatant_id="b1", monster_id="brass-walker", pos=(3, 3), initiative=1),
        ],
    )
    enc = combat.encounter(gid)
    walker = enc.combatants["b1"]
    assert walker.size == (2, 2) and walker.name == "Marcheur de laiton"
    aria = enc.combatants["aria"]
    # Aria ne peut pas finir sur une case du marcheur.
    assert not set(reachable5e(enc, aria)) & set(walker.cells)
    combat.move_to(gid, "aria", (2, 3))
    combat.attack(gid, "aria", "b1")
    combat.end_turn(gid, "aria")
    enc = combat.encounter(gid)
    assert enc.over or enc.combatants["b1"].feet_to(enc.combatants["aria"]) == 5
