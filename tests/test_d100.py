"""Système d100 : jet sous la valeur, marges, doubles, fiche et outils du MJ."""

import pytest
from pydantic import ValidationError

import jdr.rules.d100  # noqa: F401
from jdr.core.game import CommandError, GameService
from jdr.core.store import InMemoryEventStore
from jdr.gm.story import build_story
from jdr.gm.tools import ToolBox, all_tool_definitions
from jdr.rules.d100 import D100, CharacterSpec
from jdr.rules.d100.commands import wounds_for
from jdr.rules.d100.rules import opposed, resolve
from jdr.rules.d100.views import player_view
from jdr.rules.system import rule_systems

STATS = {"str": 35, "agi": 42, "end": 38, "per": 31, "int": 29, "wil": 45, "pre": 27}
EDDA = CharacterSpec(
    character_id="edda",
    name="Edda",
    origin="highlands",
    vocation="sellsword",
    characteristics=STATS,
    skills={"melee": 2, "awareness": 1},
)


def partie() -> tuple[GameService, str, D100]:
    service = GameService(InMemoryEventStore())
    game = service.create_game("Test", seed=7, rules_system="d100").game_id
    rules = D100(service)
    rules.create_character(game, EDDA)
    return service, game, rules


def test_jet_sous_la_valeur_et_marges() -> None:
    assert resolve(23, 45) == resolve(23, 45)
    out = resolve(23, 45)
    assert out.success and out.margin == 2 and not out.double
    out = resolve(47, 45)
    assert not out.success and out.margin == 0  # échec de justesse
    out = resolve(81, 45)
    assert not out.success and out.margin == -4
    assert resolve(3, 1).success  # 01-05 : toujours réussi
    assert not resolve(97, 120).success  # 96-00 : toujours raté
    assert resolve(33, 50).lucky and resolve(66, 50).fiasco and resolve(100, 99).fiasco
    with pytest.raises(ValueError):
        resolve(0, 50)


def test_test_oppose() -> None:
    assert opposed(resolve(40, 50), resolve(60, 50)) == "a"
    assert opposed(resolve(12, 50), resolve(38, 50)) == "a"  # marge 4 contre 2
    assert opposed(resolve(38, 50), resolve(32, 50)) == "b"  # même marge : le plus bas
    assert opposed(resolve(38, 50), resolve(38, 50)) == "tie"


def test_fiche_et_valeurs() -> None:
    _, game, rules = partie()
    edda = rules.character(game, "edda")
    assert edda.wounds_max == wounds_for(STATS) == 3 + 6 + 4
    assert edda.skill_value("melee") == 35 + 20
    assert edda.skill_value("stealth") == 42 - 20  # jamais apprise
    assert edda.target("str", "melee", "hard") == 45
    with pytest.raises(ValidationError):
        CharacterSpec.model_validate({**EDDA.model_dump(), "skills": {"juggling": 1}})
    with pytest.raises(ValidationError):
        CharacterSpec.model_validate({**EDDA.model_dump(), "characteristics": {"str": 40}})


def test_un_test_au_d100_est_rejouable() -> None:
    service, game, rules = partie()
    made = rules.test(game, "edda", skill="melee", difficulty="hard")
    assert made.target == 45 and made.success == (made.roll <= 45 or made.roll <= 5)
    again = service.load(game)
    assert again.dice_rolls == 1 and again.last_roll and again.last_roll.total == made.roll
    with pytest.raises(CommandError):
        rules.test(game, "edda", skill="juggling")
    with pytest.raises(CommandError):
        rules.test(game, "edda", characteristic="luck")


def test_fiche_au_telephone_avec_aide() -> None:
    service, game, rules = partie()
    service.join(game, "p1", "David")
    rules.claim(game, "edda", "p1")
    view = player_view(service.load(game), "p1")
    sections = view["characters"][0]["sections"]
    assert sections[0]["title"] == "Hautes-Brandes, Lame à louer"
    fields = {f["label"]: f for s in sections for f in s["fields"]}
    assert fields["Mêlée ●●"]["value"] == 55
    assert "Force" in fields["Mêlée ●●"]["help"]
    assert "moins 20" in fields["Discrétion"]["help"]
    assert all(f.get("help") for s in sections for f in s["fields"])


def test_le_mj_fait_passer_des_tests() -> None:
    service, game, _ = partie()
    d100 = rule_systems()["d100"]
    names = [d["name"] for d in all_tool_definitions(d100)]
    assert "skill_test" in names and "ability_check" not in names
    box = ToolBox(service, game, None, None)
    args = {"character_id": "edda", "skill": "melee", "characteristic": None}
    text, err = box.run("skill_test", {**args, "difficulty": "normal"})
    assert not err and text.startswith("d100 = ") and "contre 55" in text
    text, err = box.run("skill_test", {**args, "difficulty": "impossible"})
    assert err
    state = service.load(game)
    story = build_story(state, [s.event for s in service.store.load(game)])
    assert story.entries[-1].kind == "roll" and "Mêlée" in story.entries[-1].text


def test_origine_et_vocation_font_le_personnage() -> None:
    from jdr.rules.d100.commands import build_spec

    base = dict.fromkeys(STATS, 30)
    spec = build_spec("x", "X", "cloister", "inquisitor", base)
    assert spec.characteristics["int"] == 35 and spec.characteristics["wil"] == 35
    assert spec.skills["lore"] == 1 and spec.skills["resolve"] == 2
    spec = build_spec("y", "Y", "highlands", "sellsword", base)
    assert spec.skills["athletics"] == 1 and spec.skills["melee"] == 2


def test_pretires_equipes_et_inventaire() -> None:
    service = GameService(InMemoryEventStore())
    game = service.create_game("Test", rules_system="d100").game_id
    d100 = rule_systems()["d100"]
    d100.create_pregens(service, game)
    d100.create_pregens(service, game)  # sans doublon
    chars = {c.character_id: c for c in d100.characters(service.load(game))}
    assert set(chars) == {"edda", "anselme", "tiphaine", "jasse"}
    rules = D100(service)
    edda = rules.character(game, "edda")
    assert edda.inventory["sword"].equipped and edda.inventory["rations"].quantity == 3
    assert edda.skills["melee"] == 2 and edda.characteristics["str"] == 43
    with pytest.raises(CommandError):
        rules.give_item(game, "edda", "laser")
    with pytest.raises(CommandError):
        rules.remove_item(game, "edda", "rations", 4)
    rules.remove_item(game, "edda", "rations", 3)
    assert "rations" not in rules.character(game, "edda").inventory
    service.join(game, "p1", "David")
    view = d100.player_view(service.load(game), "p1")
    assert {c["class"] for c in view["claimable"]} >= {"Lame à louer", "Inquisiteur"}
    assert d100.gm_state(service.load(game))[0].startswith("- `edda` : Edda Brisefer")
    d100.claim(service, game, "anselme", "p1")
    stuff = d100.player_view(service.load(game), "p1")["characters"][0]["inventory"]
    crossbow = next(f for f in stuff if f["label"] == "Arbalète")
    assert crossbow["equipped"] and "Dégâts 5" in crossbow["note"]
    # Dès qu'un joueur a son personnage, le MJ ignore les prétirés restés libres.
    assert d100.gm_state(service.load(game))[0].startswith("- `anselme`")
