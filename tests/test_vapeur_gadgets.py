"""Gadgets de l'extension « Vapeur » : cellule brûlée, effets, panne et réparation."""

import pytest
from tests_support import ARIA

import jdr.rules.d100  # noqa: F401
from jdr.core.game import CommandError, GameService
from jdr.core.grid import MapSpec
from jdr.core.store import InMemoryEventStore
from jdr.rules.d100 import D100
from jdr.rules.d100 import gadgets as g100
from jdr.rules.d100.combat.commands import Combat, FighterSpec
from jdr.rules.d100.combat.reducers import encounter
from jdr.rules.d100.pregens import create_pregens
from jdr.rules.d100.views import inventory_view
from jdr.rules.dnd5e import Dnd5e
from jdr.rules.dnd5e import gadgets as g5e
from jdr.rules.dnd5e.combat import Combat as Combat5e
from jdr.rules.dnd5e.combat import CombatantSpec
from jdr.rules.dnd5e.combat import MapSpec as Map5e
from jdr.rules.gadgets import CELL, GadgetUsed, gadgets

CARTE = MapSpec(width=10, height=5)


def d100(seed: int = 3, cellules: int = 5, qui: str = "edda") -> tuple[GameService, str]:
    service = GameService(InMemoryEventStore())
    game = service.create_game(
        "T", seed=seed, rules_system="d100", extensions=["steampunk"]
    ).game_id
    rules = D100(service)
    create_pregens(rules, game)
    for item in ("flamethrower", "galvanic-shield", "steam-injector"):
        rules.give_item(game, qui, item)
    if cellules:
        rules.give_item(game, qui, CELL, cellules)
    return service, game


def combat100(service: GameService, game: str) -> Combat:
    combat = Combat(service)
    specs = [
        FighterSpec(fighter_id="edda", character_id="edda", pos=(0, 2)),
        FighterSpec(fighter_id="m1", creature_id="risen", pos=(2, 2)),
    ]
    combat.start(game, CARTE, specs, {"risen": "Mort-levé"})
    if encounter(service.load(game)).active.fighter_id != "edda":
        pytest.skip("graine : la créature commence")
    return combat


def test_catalogue_par_systeme() -> None:
    assert gadgets("d100")["flamethrower"].effect == "flame"
    assert gadgets("dnd5e")["steam-injector"].effect == "medic"


def test_d100_lance_flammes_brule_une_cellule() -> None:
    service, game = d100()
    combat100(service, game)
    before = encounter(service.load(game)).fighters["m1"].wounds
    g100.use_gadget(service, game, "edda", "flamethrower", "m1")
    state = service.load(game)
    enc = encounter(state)
    assert enc.fighters["edda"].action_used
    assert enc.fighters["m1"].wounds <= before
    assert D100(service).character(game, "edda").inventory[CELL].quantity == 4
    with pytest.raises(CommandError):
        g100.use_gadget(service, game, "edda", "galvanic-shield", "edda")  # action déjà prise


def test_d100_bouclier_ajoute_de_l_armure() -> None:
    service, game = d100()
    combat100(service, game)
    g100.use_gadget(service, game, "edda", "galvanic-shield", "edda")
    me = encounter(service.load(game)).fighters["edda"]
    assert me.shield == 2 and me.defending


def test_d100_sans_cellule_rien_ne_marche() -> None:
    service, game = d100(cellules=0)
    with pytest.raises(CommandError, match="cellule"):
        g100.use_gadget(service, game, "edda", "steam-injector", "edda")


def test_d100_panne_puis_reparation() -> None:
    for seed in range(200):
        service, game = d100(seed=seed, cellules=30, qui="tiphaine")
        for _ in range(10):
            g100.use_gadget(service, game, "tiphaine", "steam-injector", "tiphaine")
            used = [s.event for s in service.store.load(game) if isinstance(s.event, GadgetUsed)]
            if used[-1].broke:
                break
        else:
            continue
        state = service.load(game)
        assert state.broken["tiphaine"] == ["steam-injector"]
        tiph = D100(service).character(game, "tiphaine")
        view = next(i for i in inventory_view(state, tiph) if i["id"] == "steam-injector")
        assert view["note"] == "En panne" and view["actions"][0]["op"] == "repair"
        with pytest.raises(CommandError, match="panne"):
            g100.use_gadget(service, game, "tiphaine", "steam-injector", "tiphaine")
        for _ in range(20):
            g100.repair(service, game, "tiphaine", "steam-injector")
            if not service.load(game).broken["tiphaine"]:
                return
        pytest.fail("Réparation jamais réussie")
    pytest.fail("Aucune panne")


def test_5e_lance_flammes_et_bouclier() -> None:
    service = GameService(InMemoryEventStore())
    gid = service.create_game("T", seed=2, extensions=["steampunk"]).game_id
    rules = Dnd5e(service)
    rules.create_character(gid, ARIA)
    for item in ("flamethrower", "galvanic-shield"):
        rules.give_item(gid, "aria", item)
    rules.give_item(gid, "aria", CELL, 3)
    combat = Combat5e(service)
    combat.start(
        gid,
        Map5e(width=10, height=5),
        [
            CombatantSpec(combatant_id="aria", character_id="aria", pos=(0, 2), initiative=30),
            CombatantSpec(combatant_id="w1", monster_id="wolf", pos=(2, 2), initiative=1),
        ],
    )
    hp = combat.encounter(gid).combatants["w1"].hp
    g5e.use_gadget(service, gid, "aria", "flamethrower", "w1")
    enc = combat.encounter(gid)
    assert enc.combatants["w1"].hp < hp and enc.combatants["aria"].action_used
    combat.end_turn(gid, "aria")
    if combat.encounter(gid).over:
        return
    g5e.use_gadget(service, gid, "aria", "galvanic-shield", "aria")
    assert combat.encounter(gid).combatants["aria"].shield == 2
    assert rules.character(gid, "aria").inventory[CELL].quantity == 1
