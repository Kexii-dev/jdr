"""Combat d100 : localisation, défense, armure, blessures, séquelles, tours."""

import pytest

import jdr.rules.d100  # noqa: F401
from jdr.core.game import CommandError, GameService
from jdr.core.grid import MapSpec
from jdr.core.store import InMemoryEventStore
from jdr.rules.d100 import D100
from jdr.rules.d100.combat.commands import Combat, FighterSpec
from jdr.rules.d100.combat.engine import hit_location, reachable, severity
from jdr.rules.d100.combat.events import AttackResolved, EncounterEnded, FighterDown
from jdr.rules.d100.pregens import create_pregens
from jdr.rules.system import rule_systems

CARTE = MapSpec(width=8, height=5, walls=[(3, 0), (3, 1)])


def partie(seed: int = 3) -> tuple[GameService, str]:
    service = GameService(InMemoryEventStore())
    game = service.create_game("Test", seed=seed, rules_system="d100").game_id
    create_pregens(D100(service), game)
    return service, game


def events[T](service: GameService, game: str, cls: type[T]) -> list[T]:
    return [s.event for s in service.store.load(game) if isinstance(s.event, cls)]


def test_localisation_et_gravite() -> None:
    assert hit_location(51) == "head"  # 15
    assert hit_location(12) == "arms"  # 21
    assert hit_location(47) == "torso"  # 74
    assert hit_location(100) == "legs"  # 00
    assert hit_location(9) == "legs"  # 90
    assert severity(30) == "light" and severity(75) == "grave" and severity(95) == "fatal"


def test_un_combat_complet_se_termine() -> None:
    service, game = partie()
    combat = Combat(service)
    specs = [
        FighterSpec(fighter_id="edda", character_id="edda", pos=(1, 2)),
        FighterSpec(fighter_id="m1", creature_id="rat", pos=(2, 2)),
    ]
    enc = combat.start(game, CARTE, specs, {"rat": "Rat"})
    assert set(enc.order) == {"edda", "m1"}
    edda = enc.fighters["edda"]
    assert edda.weapon == "sword" and edda.armor["head"] == 2 and edda.armor["torso"] == 1
    for _ in range(60):
        enc = combat.encounter(game)
        if enc.over:
            break
        assert enc.active.fighter_id == "edda"
        if not enc.active.action_used:
            combat.attack(game, "edda", "m1")
        else:
            combat.end_turn(game, "edda")
    enc = combat.encounter(game)
    assert enc.over
    assert events(service, game, EncounterEnded)[-1].winner == enc.winner
    attacks = events(service, game, AttackResolved)
    assert attacks and any(a.hit for a in attacks)
    hit = next(a for a in attacks if a.hit)
    assert hit.location is not None and hit.wounds_after is not None


def test_regles_du_tour() -> None:
    service, game = partie()
    combat = Combat(service)
    specs = [
        FighterSpec(fighter_id="jasse", character_id="jasse", pos=(0, 4)),
        FighterSpec(fighter_id="m1", creature_id="risen", pos=(7, 0)),
    ]
    enc = combat.start(game, CARTE, specs, {"risen": "Mort-levé"})
    if enc.active.fighter_id != "jasse":
        pytest.skip("graine : la créature commence")
    me = enc.active
    cells = reachable(enc, me)
    assert cells and (3, 0) not in cells
    assert all(max(abs(x - 0), abs(y - 4)) <= me.speed for x, y in cells)
    with pytest.raises(CommandError):
        combat.attack(game, "jasse", "m1")  # hors de portée
    with pytest.raises(CommandError):
        combat.move_to(game, "jasse", (7, 4))
    combat.stance(game, "jasse", "run")
    enc = combat.encounter(game)
    assert enc.fighters["jasse"].moves_left == 2 * me.speed
    with pytest.raises(CommandError):
        combat.stance(game, "jasse", "aim")
    with pytest.raises(CommandError):
        combat.end_turn(game, "m1")


def test_les_blessures_restent_sur_la_fiche() -> None:
    for seed in range(40):
        service, game = partie(seed)
        combat = Combat(service)
        specs = [
            FighterSpec(fighter_id="jasse", character_id="jasse", pos=(1, 1)),
            FighterSpec(fighter_id="m1", creature_id="fen_lurker", pos=(2, 1)),
        ]
        combat.start(game, CARTE, specs, {"fen_lurker": "Rôdeur"})
        for _ in range(40):
            enc = combat.encounter(game)
            if enc.over:
                break
            combat.end_turn(game, enc.active.fighter_id)
        downs = events(service, game, FighterDown)
        if downs and downs[0].injury is not None:
            jasse = D100(service).character(game, "jasse")
            assert jasse.wounds == 0 and jasse.injuries == [downs[0].injury]
            assert combat.encounter(game).winner == "enemies"
            return
    pytest.fail("Jasse n'est jamais tombé")


def test_demo_et_vues() -> None:
    service, game = partie()
    service.join(game, "p1", "David")
    d100 = rule_systems()["d100"]
    for c in ("edda", "anselme", "tiphaine", "jasse"):
        d100.claim(service, game, c, "p1")
    d100.start_demo(service, game, None)
    state = service.load(game)
    assert d100.in_combat(state)
    tv = d100.tv_view(state, d100.battle_log(service, state))
    assert len(tv["encounter"]["tokens"]) == 7 and tv["encounter"]["decor"]
    assert "blessures" in tv["encounter"]["tokens"][0]["summary"]
    figures = {t["figure"] for t in tv["encounter"]["tokens"] if t["team"] == "party"}
    vocations = {"sellsword", "inquisitor", "bonesetter", "cutpurse", "gravedigger"}
    assert figures and figures <= vocations
    assert any(line.startswith("— Round 1") for line in tv["log"])
    view = d100.player_view(state, "p1")
    mine = view["characters"][0]
    assert mine["your_turn"] and {a["id"] for a in mine["actions"]} >= {"aim", "end_turn"}
    d100.player_action(service, game, mine["id"], {"action": "defend"}, None)
    d100.player_action(service, game, mine["id"], {"action": "end_turn"}, None)
    assert "Combat en cours" in "\n".join(d100.gm_state(service.load(game)))


def test_les_creatures_ne_s_arretent_pas_sur_un_allie() -> None:
    for seed in range(15):
        service = GameService(InMemoryEventStore())
        game = service.create_game("t", seed=seed, rules_system="d100").game_id
        d100 = rule_systems()["d100"]
        d100.start_demo(service, game, None)
        combat = Combat(service)
        for _ in range(12):
            enc = combat.encounter(game)
            if enc.over:
                break
            combat.end_turn(game, enc.active.fighter_id)
        assert events(service, game, AttackResolved)  # les créatures sont venues frapper


def test_aventure_de_morne_gue() -> None:
    from jdr.gm.scenes import adventures
    from jdr.gm.tools import ToolBox

    adv = adventures()["veillee-de-morne-gue"]
    assert adv.rules_system == "d100" and "Longue Nuit" in adv.lore()
    for scene in adv.scenes:
        assert adv.brief(scene).startswith("# Scène")
        assert all(adv.scene(n) is not None for n in scene.next)
        for m in scene.maps:
            assert len(m.party_spawns) >= 4 and len(m.enemy_spawns) >= 4
            assert not set(m.spec.blocked) & set(m.party_spawns + m.enemy_spawns)
    assert [s.scene_id for s in adv.scenes if s.ending] == ["chapelle"]

    service, game = partie()
    box = ToolBox(service, game, adv, adv.scene("chaussee"))
    text, err = box.run(
        "start_encounter",
        {"map_id": "chaussee", "creatures": [{"creature_id": "bandit", "count": 3, "name": None}]},
    )
    assert not err and text.startswith("Combat lancé"), text
    text, err = box.run("change_scene", {"scene_id": "cimetiere", "summary": "x"})
    assert err and "combat" in text


# --- Soins et objets ---------------------------------------------------------


def _blesser(service: GameService, game: str, cid: str, wounds: int) -> None:
    """Met un personnage à `wounds` blessures restantes (raccourci de test)."""
    from jdr.rules.d100.events import Healed

    hurt = Healed(character_id=cid, amount=0, wounds_after=wounds, by_id=cid, source="test")
    service.execute(game, lambda _s, _r: [hurt])


def test_soins_hors_combat() -> None:
    from jdr.rules.d100.events import DreadEased, Healed, TestMade

    service, game = partie()
    rules = D100(service)
    _blesser(service, game, "edda", 1)
    events_ = rules.use_item(game, "tiphaine", "herbs", "edda")
    healed = next(e for e in events_ if isinstance(e, Healed))
    assert 1 <= healed.amount <= 3 and rules.character(game, "edda").wounds == 1 + healed.amount
    assert rules.character(game, "tiphaine").inventory["herbs"].quantity == 2
    made = rules.use_item(game, "tiphaine", "bandages", "edda")
    test = next(e for e in made if isinstance(e, TestMade))
    assert test.skill == "medicine"
    assert any(isinstance(e, Healed) for e in made) == test.success
    rules.give_item(game, "edda", "gnole")
    assert not any(isinstance(e, DreadEased) for e in rules.use_item(game, "edda", "gnole"))
    with pytest.raises(CommandError, match="ne s'utilise pas"):
        rules.use_item(game, "edda", "sword")


def test_relever_un_allie_au_contact_en_combat() -> None:
    from jdr.rules.d100.events import Healed

    service, game = partie()
    rules = D100(service)
    combat = Combat(service)
    specs = [
        FighterSpec(fighter_id="tiphaine", character_id="tiphaine", pos=(0, 4)),
        FighterSpec(fighter_id="edda", character_id="edda", pos=(1, 4)),
        FighterSpec(fighter_id="jasse", character_id="jasse", pos=(5, 4)),
        FighterSpec(fighter_id="m1", creature_id="rat", pos=(7, 0)),
    ]
    combat.start(game, CARTE, specs, {"rat": "Rat"})
    for _ in range(10):
        enc = combat.encounter(game)
        if enc.active.fighter_id == "tiphaine":
            break
        combat.end_turn(game, enc.active.fighter_id)
    assert combat.encounter(game).active.fighter_id == "tiphaine"
    _blesser(service, game, "edda", 0)
    with pytest.raises(CommandError, match="trop loin"):
        rules.use_item(game, "tiphaine", "herbs", "jasse")
    made = rules.use_item(game, "tiphaine", "herbs", "edda")
    healed = next(e for e in made if isinstance(e, Healed))
    edda = combat.encounter(game).fighters["edda"]
    assert edda.wounds == healed.amount and not edda.down
    assert combat.encounter(game).fighters["tiphaine"].action_used
    with pytest.raises(CommandError, match="déjà agi"):
        rules.use_item(game, "tiphaine", "herbs")
    with pytest.raises(CommandError, match="pendant le combat"):
        rules.hand_over(game, "tiphaine", "herbs", "edda")


# --- Expérience ----------------------------------------------------------------


def test_victoire_xp_et_progression() -> None:
    from jdr.rules.d100.views import progress_view

    service, game = partie()
    rules = D100(service)
    combat = Combat(service)
    specs = [
        FighterSpec(fighter_id="edda", character_id="edda", pos=(1, 2)),
        FighterSpec(fighter_id="m1", creature_id="rat", pos=(2, 2)),
    ]
    combat.start(game, CARTE, specs, {"rat": "Rat"})
    for _ in range(60):
        enc = combat.encounter(game)
        if enc.over:
            break
        if not enc.active.action_used:
            combat.attack(game, "edda", "m1")
        else:
            combat.end_turn(game, "edda")
    assert combat.encounter(game).winner == "party"
    assert rules.character(game, "edda").xp == 5  # un rat
    with pytest.raises(CommandError, match="Achat impossible"):
        rules.advance(game, "edda", "skill", "melee")
    rules.award_xp(game, "edda", 495, "le pont tenu")
    edda = rules.character(game, "edda")
    assert edda.xp == 500 and edda.xp_total == 500
    melee = edda.skill_value("melee")
    rules.advance(game, "edda", "skill", "melee")  # rang 2 -> 3 : 300 XP
    edda = rules.character(game, "edda")
    assert edda.skills["melee"] == 3 and edda.skill_value("melee") == melee + 10 and edda.xp == 200
    with pytest.raises(CommandError, match="Achat impossible"):
        rules.advance(game, "edda", "skill", "melee")  # déjà au rang maximal
    end, wounds = edda.characteristics["end"], edda.wounds_max
    rules.advance(game, "edda", "characteristic", "end")
    edda = rules.character(game, "edda")
    gain = 2 * ((end + 5) // 10 - end // 10)  # l'Endurance compte double
    assert edda.characteristics["end"] == end + 5 and edda.wounds_max == wounds + gain
    assert edda.xp == 100 and edda.advances == {"end": 1}
    view = progress_view(edda)
    assert view["xp"] == 100 and all(o["cost"] <= 100 for o in view["options"])
    assert {"kind": "skill", "key": "stealth"} in [
        {"kind": o["kind"], "key": o["key"]} for o in view["options"]
    ]


# --- Talents de soin ------------------------------------------------------------


def test_talents_de_vocation_et_repos() -> None:
    from jdr.rules.d100.events import TalentUsed, TestMade

    service, game = partie()
    rules = D100(service)
    _blesser(service, game, "edda", 2)
    with pytest.raises(CommandError, match="n'a pas ce talent"):
        rules.use_talent(game, "edda", "mend", "edda")
    made = rules.use_talent(game, "tiphaine", "mend", "edda")
    test = next(e for e in made if isinstance(e, TestMade))
    assert test.skill == "medicine" and isinstance(made[0], TalentUsed)
    rules.use_talent(game, "tiphaine", "mend", "edda")
    with pytest.raises(CommandError, match="plus d'utilisation"):
        rules.use_talent(game, "tiphaine", "mend", "edda")
    prayer = rules.use_talent(game, "anselme", "prayer", "edda")
    assert next(e for e in prayer if isinstance(e, TestMade)).skill == "resolve"
    before = rules.character(game, "edda").wounds
    rules.rest(game, "long")
    edda = rules.character(game, "edda")
    assert edda.wounds > before or edda.wounds == edda.wounds_max
    assert rules.character(game, "tiphaine").spent == {}


def test_portee_et_talent_en_combat() -> None:
    d100 = rule_systems()["d100"]
    service, game = partie()
    service.join(game, "p1", "David")
    d100.claim(service, game, "tiphaine", "p1")
    combat = Combat(service)
    specs = [
        FighterSpec(fighter_id="tiphaine", character_id="tiphaine", pos=(0, 4)),
        FighterSpec(fighter_id="edda", character_id="edda", pos=(1, 4)),
        FighterSpec(fighter_id="jasse", character_id="jasse", pos=(5, 4)),
        FighterSpec(fighter_id="m1", creature_id="rat", pos=(7, 0)),
    ]
    combat.start(game, CARTE, specs, {"rat": "Rat"})
    for _ in range(10):
        enc = combat.encounter(game)
        if enc.active.fighter_id == "tiphaine":
            break
        combat.end_turn(game, enc.active.fighter_id)
    me = d100.player_view(service.load(game), "p1")["characters"][0]
    assert me["combat"]["attack_zone"]
    heal = next(a for a in me["actions"] if a["id"] == "heal")
    mend = next(s for s in heal["sources"] if s["value"] == "ability:mend")
    assert set(mend["targets"]) == {"tiphaine", "edda"}  # Jasse est trop loin
    with pytest.raises(CommandError, match="hors de portée"):
        d100.player_action(
            service,
            game,
            "tiphaine",
            {"action": "heal", "source": "ability:mend", "target": "jasse"},
            None,
        )
    d100.player_action(
        service,
        game,
        "tiphaine",
        {"action": "heal", "source": "ability:mend", "target": "edda"},
        None,
    )
    assert combat.encounter(game).fighters["tiphaine"].action_used
