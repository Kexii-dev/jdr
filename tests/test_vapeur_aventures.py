"""S5 : univers et aventures « Vapeur », prétirés équipés, placement des grandes machines."""

import re

import pytest

import jdr.rules.d100  # noqa: F401
from jdr.core.game import GameService
from jdr.core.grid import Decor, MapSpec, footprint, place
from jdr.core.store import InMemoryEventStore
from jdr.gm.scenes import Adventure, adventures
from jdr.gm.tools import ToolBox
from jdr.rules.d100 import D100
from jdr.rules.d100.data import catalog
from jdr.rules.d100.pregens import create_pregens as d100_pregens
from jdr.rules.d100.rules import SKILLS
from jdr.rules.dnd5e.commands import Dnd5e
from jdr.rules.dnd5e.data import srd
from jdr.rules.dnd5e.pregens import create_pregens as dnd5e_pregens
from jdr.rules.system import rule_systems

TOOLS = {"open_shop", "give_money", "give_item", "end_adventure"}


def partie(system: str, ext: list[str]) -> tuple[GameService, str]:
    service = GameService(InMemoryEventStore())
    game = service.create_game("T", seed=5, rules_system=system, extensions=ext).game_id
    if system == "d100":
        d100_pregens(D100(service), game)
    else:
        dnd5e_pregens(Dnd5e(service), game)
    return service, game


def known_ids(adv: Adventure) -> set[str]:
    if adv.rules_system == "d100":
        data = catalog()
        ids = {*data.weapons, *data.armor, *data.gear, *data.consumables, *data.creatures}
        ids |= set(SKILLS)
    else:
        ids = {*srd().monsters}
        ids |= {i for i in (*srd().weapons, *srd().armor, *srd().gear, *srd().consumables)}
    ids |= {s.scene_id for s in adv.scenes} | {m.map_id for s in adv.scenes for m in s.maps}
    return ids | TOOLS


@pytest.mark.parametrize("adventure_id", ["vol-de-l-astrolabe", "fonderie-morte"])
def test_aventures_vapeur(adventure_id: str) -> None:
    adv = adventures()[adventure_id]
    assert adv.extensions == ["steampunk"]
    assert not adv.playable(adv.rules_system, ())
    assert adv.playable(adv.rules_system, ("steampunk",))
    assert adv.lore().startswith("# Univers")
    known = known_ids(adv)
    for scene in adv.scenes:
        brief = adv.brief(scene)
        assert brief.startswith("# Scène")
        assert all(adv.scene(n) is not None for n in scene.next)
        # Chaque identifiant cité entre accents graves existe dans le jeu.
        unknown = set(re.findall(r"`([a-z0-9-_]+)`", brief)) - known
        assert not unknown, (scene.scene_id, unknown)
        for m in scene.maps:
            assert len(m.party_spawns) >= 4 and len(m.enemy_spawns) >= 3
            assert not set(m.spec.blocked) & set(m.party_spawns + m.enemy_spawns)
    assert [s.scene_id for s in adv.scenes if s.ending] == [adv.scenes[-1].scene_id]


def test_grandes_machines_placees_sur_la_carte() -> None:
    # La dernière scène lance une grande machine, citée après ses escortes : elle trouve sa place.
    service, game = partie("d100", ["steampunk"])
    adv = adventures()["fonderie-morte"]
    box = ToolBox(service, game, adv, adv.scene("cour"))
    creatures = [
        {"creature_id": "factory-thug", "count": 2, "name": None},
        {"creature_id": "war-carriage", "count": 1, "name": None},
    ]
    text, err = box.run("start_encounter", {"map_id": "cour", "creatures": creatures})
    assert not err and text.startswith("Combat lancé"), text

    service, game = partie("dnd5e", ["steampunk"])
    adv = adventures()["vol-de-l-astrolabe"]
    box = ToolBox(service, game, adv, adv.scene("hangar"))
    monsters = [
        {"monster_id": "sky-pirate", "count": 2, "name": None},
        {"monster_id": "brass-walker", "count": 1, "name": "Ysolde"},
    ]
    text, err = box.run("start_encounter", {"map_id": "hangar", "monsters": monsters})
    assert not err and text.startswith("Combat lancé"), text


def test_place_evite_murs_et_chevauchements() -> None:
    spec = MapSpec(width=5, height=4, walls=[(4, 0)], decor=[Decor(kind="barrel", at=(1, 1))])
    spots = place([(0, 0), (3, 0), (2, 1), (0, 3)], [(1, 1), (2, 2), (1, 1)], spec)
    # Le 2x2 ne tient pas en (3,0) (mur en (4,0)) : il prend (2,1), les petits le reste.
    assert spots[1] == (2, 1)
    cells = [
        c
        for pos, size in zip(spots, [(1, 1), (2, 2), (1, 1)], strict=True)
        for c in footprint(pos, size)
    ]
    assert len(cells) == len(set(cells))
    with pytest.raises(ValueError):
        place([(0, 0)], [(3, 3)], spec)


def test_pretires_equipes_vapeur() -> None:
    sys100 = rule_systems()["d100"]
    service, game = partie("d100", ["steampunk"])
    inv = sys100.inventory(service.load(game), "edda")
    assert inv["musket"] == (1, True) and inv["shot"][0] == 12
    assert sys100.inventory(service.load(game), "tiphaine")["steam-cell"][0] == 3
    service, game = partie("d100", [])
    assert "musket" not in sys100.inventory(service.load(game), "edda")

    sys5 = rule_systems()["dnd5e"]
    service, game = partie("dnd5e", ["steampunk"])
    inv = sys5.inventory(service.load(game), "aria")
    assert inv["pistol"][1] and inv["steam-harness"][1] and not inv["chain-mail"][1]
    assert sys5.inventory(service.load(game), "brann")["flamethrower"][0] == 1
    service, game = partie("dnd5e", [])
    assert "pistol" not in sys5.inventory(service.load(game), "aria")
