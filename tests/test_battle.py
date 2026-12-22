"""Bilan chiffré des combats : coups, dégâts infligés et reçus, soins."""

import pytest

import jdr.rules.d100
import jdr.rules.dnd5e.plugin  # noqa: F401
from jdr.core.events import Event
from jdr.core.game import GameService
from jdr.core.state import GameState
from jdr.core.store import InMemoryEventStore
from jdr.rules.d100.combat import events as e100
from jdr.rules.d100.events import DreadEased, ItemUsed, TalentUsed, TestMade
from jdr.rules.d100.events import Healed as Healed100
from jdr.rules.dnd5e.combat import events as e5
from jdr.rules.dnd5e.events import CheckMade, Healed
from jdr.rules.gadgets import GadgetUsed
from jdr.rules.system import rule_systems


def combat(system: str) -> tuple[GameState, list[Event], str, str]:
    """Une rencontre de démo : l'état, ses événements, un héros et un ennemi."""
    service = GameService(InMemoryEventStore())
    game = service.create_game("Test", rules_system=system).game_id
    rules = rule_systems()[system]
    rules.start_demo(service, game, lambda _draft, _cid: None)
    state = service.load(game)
    log = [s.event for s in service.store.load(game)]
    rows = rules.battle_tallies(state, log).view()
    hero = next(r["id"] for r in rows if r["team"] == "party")
    foe = next(r["id"] for r in rows if r["team"] == "enemies")
    # On ne garde que l'ouverture du combat, pour compter à partir de zéro.
    start = next(i for i, e in enumerate(log) if type(e).__name__ == "EncounterStarted")
    return state, log[: start + 1], hero, foe


def bilan(system: str, state: GameState, log: list[Event]) -> dict[str, tuple[int, ...]]:
    keys = ("attacks", "hits", "dealt", "taken", "healed")
    rows = rule_systems()[system].battle_tallies(state, log).view()
    return {r["id"]: tuple(r[k] for k in keys) for r in rows}


def attaque(a: str, t: str, hit: bool) -> e5.AttackMade:
    return e5.AttackMade(
        attacker_id=a,
        target_id=t,
        weapon="dagger",
        natural=10,
        bonus=0,
        total=10,
        target_ac=10,
        hit=hit,
        critical=False,
    )


def degats(t: str, amount: int) -> e5.DamageDealt:
    return e5.DamageDealt(target_id=t, amount=amount, damage_type=None, hp_after=1)


def test_bilan_5e() -> None:
    state, log, hero, foe = combat("dnd5e")
    soin = Healed(character_id=hero, amount=4, hp_after=9, by_id=hero, source="potion-of-healing")
    log += [
        attaque(hero, foe, True),
        degats(foe, 6),
        attaque(hero, foe, False),
        attaque(foe, hero, True),
        degats(hero, 5),
        soin,
        GadgetUsed(character_id=hero, item_id="flamethrower", target_id=foe, fault_roll=50),
        degats(foe, 3),
        degats(hero, -1),  # 20 naturel contre la mort : ni dégât, ni soin prodigué
    ]
    assert bilan("dnd5e", state, log)[hero] == (3, 2, 9, 5, 4)
    assert bilan("dnd5e", state, log)[foe] == (1, 1, 5, 9, 0)
    # Après le combat, le bilan ne bouge plus ; une nouvelle rencontre repart de zéro.
    fini = [*log, e5.EncounterEnded(winner="party"), soin]
    assert bilan("dnd5e", state, fini)[hero] == (3, 2, 9, 5, 4)
    ouverture = next(e for e in log if isinstance(e, e5.EncounterStarted))
    assert bilan("dnd5e", state, [*fini, ouverture])[hero] == (0, 0, 0, 0, 0)


def test_bilan_d100() -> None:
    state, log, hero, foe = combat("d100")

    def coup(a: str, t: str, damage: int, hit: bool = True) -> e100.AttackResolved:
        return e100.AttackResolved(
            attacker_id=a,
            target_id=t,
            weapon="sword",
            roll=20,
            target_value=40,
            success=True,
            margin=2,
            hit=hit,
            damage=damage,
        )

    log += [
        coup(hero, foe, 7),
        coup(hero, foe, 0, hit=False),
        coup(foe, hero, 3),
        Healed100(character_id=hero, amount=2, wounds_after=9, by_id=hero, source="bandages"),
    ]
    assert bilan("d100", state, log)[hero] == (2, 1, 7, 3, 2)
    assert bilan("d100", state, log)[foe] == (1, 1, 3, 7, 0)


@pytest.mark.parametrize("system", ["dnd5e", "d100"])
def test_pas_de_bilan_sans_combat(system: str) -> None:
    service = GameService(InMemoryEventStore())
    game = service.create_game("Test", rules_system=system).game_id
    log = [s.event for s in service.store.load(game)]
    assert rule_systems()[system].battle_tallies(service.load(game), log).view() == []


def test_resultat_de_chaque_coup_5e() -> None:
    state, log, hero, foe = combat("dnd5e")
    depart = len(log)
    log += [
        attaque(hero, foe, True),
        degats(foe, 6),
        e5.ConditionChanged(combatant_id=foe, condition="dead", present=True),
        attaque(foe, hero, False),
        Healed(character_id=hero, amount=4, hp_after=9, by_id=hero, source="potion-of-healing"),
        attaque(foe, hero, True),  # héros déjà à terre : pas de dégâts chiffrés
    ]
    tallies = rule_systems()["dnd5e"].battle_tallies(state, log)
    h, f = tallies.rows[hero].name, tallies.rows[foe].name
    assert [(r["kind"], r["team"], r["text"]) for r in tallies.recent()] == [
        ("hit", "party", f"{h} touche {f} : 6 dégâts, {f} s'effondre"),
        ("miss", "enemies", f"{f} rate {h}"),
        ("heal", "party", f"{h} se soigne : +4 PV"),
        ("hit", "enemies", f"{f} touche {h}"),
    ]
    assert [r["id"] for r in tallies.recent()] == [depart, depart + 3, depart + 4, depart + 5]


def test_resultat_de_chaque_coup_d100() -> None:
    state, log, hero, foe = combat("d100")
    log += [
        e100.AttackResolved(
            attacker_id=foe,
            target_id=hero,
            weapon="sword",
            roll=20,
            target_value=40,
            success=True,
            margin=2,
            hit=True,
            damage=0,
        ),
        Healed100(character_id=hero, amount=2, wounds_after=9, by_id=hero, source="bandages"),
    ]
    tallies = rule_systems()["d100"].battle_tallies(state, log)
    h, f = tallies.rows[hero].name, tallies.rows[foe].name
    assert [r["text"] for r in tallies.recent()] == [
        f"{f} touche {h} sans le blesser",
        f"{h} se soigne : +2 blessures",
    ]


def test_soin_rate_et_effroi_apaise_d100() -> None:
    state, log, hero, _foe = combat("d100")
    ami = next(
        r["id"]
        for r in rule_systems()["d100"].battle_tallies(state, log).view()
        if r["team"] == "party" and r["id"] != hero
    )

    def test(success: bool) -> TestMade:
        return TestMade(
            character_id=hero,
            characteristic="int",
            skill="medicine",
            target=40,
            roll=60,
            success=success,
            margin=-2,
        )

    log += [
        ItemUsed(character_id=hero, item_id="bandages", target_id=ami),
        test(False),
        TalentUsed(character_id=hero, talent_id="prayer", target_id=hero),
        test(True),
        DreadEased(character_id=hero, amount=1, dread_after=0, by_id=hero, source="prayer"),
        test(False),  # test sans rapport avec un soin
    ]
    tallies = rule_systems()["d100"].battle_tallies(state, log)
    h, a = tallies.rows[hero].name, tallies.rows[ami].name
    assert [(r["kind"], r["text"]) for r in tallies.recent()] == [
        ("miss", f"{h} échoue à soigner {a}"),
        ("heal", f"{h} réussit à s'apaiser : -1 d'effroi"),
    ]


def test_des_a_animer_5e() -> None:
    state, log, hero, foe = combat("dnd5e")
    depart = len(log)
    log += [
        attaque(hero, foe, True),
        degats(foe, 6),
        e5.DeathSaveMade(combatant_id=hero, natural=0, successes=0, failures=1),  # sans dé
        e5.DeathSaveMade(combatant_id=hero, natural=4, successes=0, failures=2),
        CheckMade(
            character_id=hero,
            kind="skill",
            ability="wis",
            skill="perception",
            bonus=3,
            total=15,
            natural=12,
        ),
        attaque("disparu", foe, True),  # combattant d'une rencontre passée
    ]
    rolls = rule_systems()["dnd5e"].recent_rolls(state, log)
    assert [(r["id"], r["sides"], r["value"], r["ok"]) for r in rolls[-3:]] == [
        (depart, 20, 10, True),
        (depart + 3, 20, 4, False),
        (depart + 4, 20, 12, None),
    ]
    assert all(r["text"] for r in rolls)


def test_des_a_animer_d100() -> None:
    state, log, hero, foe = combat("d100")

    def coup(weapon: str) -> e100.AttackResolved:
        return e100.AttackResolved(
            attacker_id=hero,
            target_id=foe,
            weapon=weapon,
            roll=72,
            target_value=45,
            success=False,
            margin=-3,
            hit=False,
        )

    log += [coup("sword"), coup("flamethrower")]  # le gadget n'a pas de dé d'attaque
    rolls = rule_systems()["d100"].recent_rolls(state, log)
    assert [(r["sides"], r["value"], r["ok"]) for r in rolls][-1] == (100, 72, False)
    assert rolls[-1]["id"] == len(log) - 2
