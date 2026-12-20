"""Effroi, souillure et sursis."""

import pytest

import jdr.rules.d100  # noqa: F401
from jdr.core.game import CommandError, GameService
from jdr.core.store import InMemoryEventStore
from jdr.gm.tools import ToolBox
from jdr.rules.d100 import D100
from jdr.rules.d100.combat.engine import _collapse
from jdr.rules.d100.combat.events import EncounterStarted
from jdr.rules.d100.events import DreadGained, ReprieveSpent, TestMade
from jdr.rules.d100.pregens import create_pregens
from jdr.rules.system import rule_systems


def partie(seed: int = 1) -> tuple[GameService, str, D100]:
    service = GameService(InMemoryEventStore())
    game = service.create_game("Test", seed=seed, rules_system="d100").game_id
    rules = D100(service)
    create_pregens(rules, game)
    return service, game, rules


def test_l_effroi_s_accumule_puis_laisse_un_trouble() -> None:
    _service, game, rules = partie()
    jasse = rules.character(game, "jasse")
    assert jasse.dread_threshold == 2
    gained = []
    for _ in range(30):
        events = rules.fear_test(game, "jasse", "terrible")
        gained += [e for e in events if isinstance(e, DreadGained)]
        if any(e.trouble for e in gained):
            break
    assert gained and gained[-1].trouble and gained[-1].total == 0
    jasse = rules.character(game, "jasse")
    assert jasse.troubles == [gained[-1].trouble] and jasse.dread == 0


def test_la_souillure_marque_tous_les_5_points() -> None:
    _service, game, rules = partie()
    for _ in range(40):
        rules.taint_test(game, "edda", "terrible")
        if rules.character(game, "edda").taint >= 5:
            break
    edda = rules.character(game, "edda")
    assert edda.taint >= 5 and len(edda.stigmas) == edda.taint // 5


def test_relancer_un_test_rate_coute_un_sursis() -> None:
    for seed in range(30):
        service, game, rules = partie(seed)
        made = rules.test(game, "jasse", skill="lore", difficulty="dire")
        if made.success:
            continue
        service.join(game, "p1", "David")
        d100 = rule_systems()["d100"]
        d100.claim(service, game, "jasse", "p1")
        offers = d100.player_view(service.load(game), "p1")["characters"][0]["offers"]
        assert offers and offers[0]["id"] == "reroll"
        d100.player_action(service, game, "jasse", {"action": "reroll"}, None)
        assert rules.character(game, "jasse").reprieve == 1
        again = [s.event for s in service.store.load(game) if isinstance(s.event, TestMade)][-1]
        assert again.reroll and again.skill == "lore"
        with pytest.raises(CommandError):
            rules.reroll(game, "jasse")  # une seule fois
        assert d100.player_view(service.load(game), "p1")["characters"][0]["offers"] == []
        return
    pytest.fail("aucun test raté")


def test_le_sursis_arrache_a_la_mort() -> None:
    from jdr.core.draft import Draft
    from jdr.core.game import Roller
    from jdr.rules.d100.combat.reducers import encounter

    service, game, _rules = partie()
    rules_sys = rule_systems()["d100"]
    rules_sys.start_demo(service, game, None)
    state = service.load(game)
    draft = Draft(state, Roller(state))
    jasse = encounter(state).fighters["jasse"]
    _collapse(draft, jasse, "torso", -20)  # 10 x 20 : séquelle fatale à coup sûr
    after = encounter(draft.state).fighters["jasse"]
    assert after.down and not after.dead and after.injuries[-1].severity == "grave"
    assert any(isinstance(e, ReprieveSpent) for e in draft._roller.events)
    assert [e for e in draft._roller.events if isinstance(e, EncounterStarted)] == []


def test_outils_du_mj_pour_l_ame() -> None:
    service, game, _ = partie()
    box = ToolBox(service, game, None, None)
    text, err = box.run("fear_test", {"character_id": "anselme", "intensity": "minor"})
    assert not err and text.startswith("d100 = ")
    text, err = box.run("taint_test", {"character_id": "anselme", "intensity": "huge"})
    assert err
    lines = rule_systems()["d100"].gm_state(service.load(game))
    assert "effroi 0/" in lines[0] and "stigmates : aucun" in lines[0]
