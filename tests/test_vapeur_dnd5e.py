"""Extension « Vapeur » sur la 5e : armes à feu, munitions, enrayement."""

import pytest

from jdr.core.game import CommandError, GameService
from jdr.core.store import InMemoryEventStore
from jdr.rules.dnd5e import CharacterSpec, Dnd5e
from jdr.rules.dnd5e.combat import Combat, CombatantSpec, MapSpec
from jdr.rules.dnd5e.combat.events import AttackMade, WeaponJammed
from jdr.rules.dnd5e.data import label, srd

ARIA = CharacterSpec(
    character_id="aria",
    player_id=None,
    name="Aria",
    class_id="fighter",
    species_id="human",
    background_id="soldier",
    base_scores={"str": 15, "dex": 13, "con": 14, "int": 8, "wis": 12, "cha": 10},
    ability_bonus={"str": 2, "con": 1},
    class_skills=["perception", "survival"],
)
CARTE = MapSpec(width=12, height=6)


def partie(seed: int = 1, balles: int = 3) -> tuple[Combat, Dnd5e, str]:
    service = GameService(InMemoryEventStore())
    gid = service.create_game("Test", seed=seed, extensions=["steampunk"]).game_id
    rules = Dnd5e(service)
    rules.create_character(gid, ARIA)
    rules.give_item(gid, "aria", "steam-revolver")
    rules.equip(gid, "aria", "steam-revolver")
    if balles:
        rules.give_item(gid, "aria", "firearm-bullets", balles)
    combat = Combat(service)
    combat.start(
        gid,
        CARTE,
        [
            CombatantSpec(combatant_id="aria", character_id="aria", pos=(0, 2), initiative=30),
            CombatantSpec(combatant_id="w1", monster_id="wolf", pos=(6, 2), initiative=1),
        ],
    )
    return combat, rules, gid


def test_armes_de_l_extension_et_regles_ajoutees() -> None:
    data = srd()
    assert data.weapons["steam-revolver"].ammo == "firearm-bullets"
    assert data.weapons["pistol"].misfire and not data.weapons["longbow"].misfire
    assert label("items", "steam-revolver") == "Revolver à vapeur"


def test_un_tir_consomme_une_balle() -> None:
    combat, rules, gid = partie()
    combat.attack(gid, "aria", "w1")
    assert rules.character(gid, "aria").inventory["firearm-bullets"].quantity == 2


def test_sans_balles_pas_de_tir() -> None:
    combat, _, gid = partie(balles=0)
    with pytest.raises(CommandError):
        combat.attack(gid, "aria", "w1")


def test_un_1_naturel_enraye_l_arme() -> None:
    for seed in range(300):
        combat, _, gid = partie(seed=seed, balles=5)
        combat.attack(gid, "aria", "w1")
        events = [s.event for s in combat.service.store.load(gid)]
        made = next(e for e in events if isinstance(e, AttackMade))
        if made.natural != 1:
            continue
        assert any(isinstance(e, WeaponJammed) for e in events)
        enc = combat.encounter(gid)
        assert "steam-revolver" in enc.combatants["aria"].jammed
        combat.end_turn(gid, "aria")
        if combat.encounter(gid).over or combat.encounter(gid).active.combatant_id != "aria":
            return
        combat.take_action(gid, "aria", "clear")
        assert not combat.encounter(gid).combatants["aria"].jammed
        return
    pytest.fail("Aucun 1 naturel en 300 graines")
