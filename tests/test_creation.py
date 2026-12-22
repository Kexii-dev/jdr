"""Création libre d'un personnage depuis le téléphone, en 5e et en d100."""

from typing import Any

import pytest
from fastapi.testclient import TestClient
from tests_support import client

from jdr.core.game import CommandError, GameService
from jdr.core.grid import MapSpec, party_cells
from jdr.core.store import InMemoryEventStore
from jdr.gm.events import SceneStarted
from jdr.gm.scenes import adventures
from jdr.gm.story import build_story
from jdr.gm.tools import ToolBox
from jdr.i18n import t
from jdr.rules.creation import CreationForm, HeroDraft
from jdr.rules.d100.data import catalog
from jdr.rules.dnd5e.combat import Combat, CombatantSpec
from jdr.rules.dnd5e.combat.ai import monster_turn
from jdr.rules.dnd5e.combat.engine import attack_profiles
from jdr.rules.dnd5e.combat.events import AttackMade
from jdr.rules.dnd5e.commands import Dnd5e
from jdr.rules.dnd5e.data import srd
from jdr.rules.dnd5e.state import system_state
from jdr.rules.system import rule_systems
from jdr.server.api import create_hero, release, run_player_command

SYSTEMS = ["dnd5e", "d100"]


def salon(system: str = "dnd5e", ext: list[str] | None = None) -> tuple[GameService, str]:
    service = GameService(InMemoryEventStore())
    game = service.create_game("T", seed=3, rules_system=system, extensions=ext or []).game_id
    rule_systems()[system].create_pregens(service, game)
    for i in range(1, 8):
        service.join(game, f"p{i}", f"J{i}")
    return service, game


def conseille(
    form: CreationForm, first: str, name: str = "Ysolde", **choices: str
) -> dict[str, Any]:
    """Le personnage qu'obtient un joueur qui garde tous les réglages conseillés."""
    main = next(o for o in form.steps[0].options if o.id == first)
    picked = {s.key: s.options[0].id for s in form.steps}
    picked |= {form.steps[0].key: first, **main.suggested.choices, **choices}
    options = {s.key: next(o for o in s.options if o.id == picked[s.key]) for s in form.steps}
    stats = main.suggested.stats
    bonus = max(
        (b for o in options.values() for b in o.bonuses),
        key=lambda b: sum(v * stats[k] for k, v in b.items()),
    )
    known = {g for o in options.values() for g in o.grants}
    skills = {}
    for key, o in options.items():
        if o.picks:
            skills[key] = [s for s in o.picks.options if s not in known][: o.picks.count]
            known |= set(skills[key])
    return {
        "name": name,
        "gender": "f",
        "choices": picked,
        "stats": stats,
        "bonus": bonus,
        "skills": skills,
    }


@pytest.mark.parametrize("ext", [[], ["steampunk"]])
@pytest.mark.parametrize("system", SYSTEMS)
def test_tous_les_choix_conseilles_donnent_un_personnage(system: str, ext: list[str]) -> None:
    rules = rule_systems()[system]
    form = rules.creation_form()
    for first in form.steps[0].options:
        for other in form.steps[1].options:
            service, game = salon(system, ext)
            hero = conseille(form, first.id, **{form.steps[1].key: other.id})
            create_hero(service, game, "p1", hero)
            state = service.load(game)
            assert rules.character(state, "hero1").player_id == "p1"
            assert state.purses["hero1"] > 0
            assert any(equipped for _, equipped in rules.inventory(state, "hero1").values())
            assert rules.player_view(state, "p1")["characters"][0]["name"] == "Ysolde"


@pytest.mark.parametrize("system", SYSTEMS)
def test_formulaire_entierement_traduit(system: str) -> None:
    form = rule_systems()[system].creation_form()
    texts = [form.stats.hint, *(r.help for r in form.stats.rows)]
    for step in form.steps:
        for o in step.options:
            texts += [*o.labels.values(), o.help, o.detail]
            assert set(o.grants) <= set(form.skills)
    assert all(text and not text.startswith((f"{system}.", "help")) for text in texts), texts
    assert {o.id for o in form.steps[0].options} == set(
        srd().classes if system == "dnd5e" else catalog().vocations
    )


def test_valeurs_conseillees_dans_le_budget() -> None:
    for system in SYSTEMS:
        form = rule_systems()[system].creation_form()
        for o in form.steps[0].options:
            cost = sum(form.stats.costs[v] for v in o.suggested.stats.values())
            assert cost == form.stats.budget, o.id


def test_magicienne_elfe_et_ses_regles() -> None:
    service, game = salon()
    form = rule_systems()["dnd5e"].creation_form()
    create_hero(service, game, "p1", conseille(form, "wizard", species="elf"))
    c = system_state(service.load(game)).characters["hero1"]
    assert c.score("int") == 17 and "perception" in c.skills and len(c.skills) == 5
    create_hero(service, game, "p2", conseille(form, "barbarian", "Gerda", species="dwarf"))
    b = system_state(service.load(game)).characters["hero2"]
    assert b.hp_max == 12 + 2 + 1  # d12, Constitution 15, ténacité naine
    assert b.armor_class == 10 + 1 + 2  # sans armure : Dextérité et Constitution
    create_hero(service, game, "p3", conseille(form, "monk", "Lin"))
    m = system_state(service.load(game)).characters["hero3"]
    assert m.armor_class == 10 + 3 + 2

    # Hors de portée du bâton, la magicienne lance son trait de feu.
    service.execute(
        game,
        lambda _s, _r: [SceneStarted(scene_id="col", adventure_id="sel-de-brumeval")],
    )
    adventure = adventures()["sel-de-brumeval"]
    box = ToolBox(service, game, adventure, adventure.scene("col"))
    group = {"monster_id": "goblin-warrior", "count": 2, "name": None}
    text, err = box.run("start_encounter", {"map_id": "col", "monsters": [group]})
    assert not err, text
    state = service.load(game)
    enc = system_state(state).encounter
    assert enc is not None
    # Aria et Brann, que personne n'a pris, restent en coulisse.
    assert {k for k, f in enc.combatants.items() if f.team == "party"} == {
        "hero1",
        "hero2",
        "hero3",
    }
    assert "Aria" not in "\n".join(rule_systems()["dnd5e"].gm_state(state))
    bolt = attack_profiles(enc, enc.combatants["hero1"], system_state(state))[0]
    assert (bolt.weapon, bolt.to_hit, bolt.dice, bolt.long_range) == ("fire-bolt", 5, "1d10", 120)


def test_de_loin_le_sort_passe_avant_les_armes() -> None:
    service, game = salon()
    create_hero(service, game, "p1", conseille(rule_systems()["dnd5e"].creation_form(), "sorcerer"))
    combat = Combat(service, monster_turn)
    dagger = Dnd5e(service)
    dagger.give_item(game, "hero1", "dagger")
    dagger.equip(game, "hero1", "dagger")
    combat.start(
        game,
        MapSpec(width=12, height=3),
        [
            CombatantSpec(combatant_id="hero1", character_id="hero1", pos=(0, 1), initiative=30),
            CombatantSpec(combatant_id="m1", monster_id="goblin-warrior", pos=(4, 1), initiative=1),
        ],
    )
    combat.attack(game, "hero1", "m1")
    made = [s.event for s in service.store.load(game) if isinstance(s.event, AttackMade)]
    assert made[0].weapon == "fire-bolt"


def test_choix_refuses() -> None:
    form = rule_systems()["dnd5e"].creation_form()
    good = conseille(form, "fighter", species="elf")
    for change, reason in [
        ({"name": "<b>"}, "lettres"),
        ({"name": "Aria"}, "s'appelle déjà"),
        ({"choices": {**good["choices"], "class": "dieu"}}, "inconnu"),
        ({"choices": {"class": "fighter"}}, "manque"),
        ({"stats": {**good["stats"], "int": 15}}, "points"),
        ({"stats": {"str": 15}}, "six"),
        ({"bonus": {"str": 3}}, "Bonus"),
        ({"bonus": {}}, "Bonus"),
        ({"skills": {**good["skills"], "species": []}}, "espèce"),
        ({"skills": {**good["skills"], "species": ["arcana"]}}, "espèce"),
        ({"skills": {**good["skills"], "species": good["skills"]["class"][:1]}}, "déjà connue"),
        ({"skills": {**good["skills"], "class": []}}, "compétences"),
        ({"level": 20}, "(?i)extra"),
    ]:
        service, game = salon()
        before = service.load(game).version
        with pytest.raises(CommandError, match=reason):
            create_hero(service, game, "p1", {**good, **change})
        assert service.load(game).version == before  # rien n'est créé à moitié
    with pytest.raises(CommandError):
        create_hero(service, game, "p1", None)


def test_choix_refuses_en_d100() -> None:
    good = conseille(rule_systems()["d100"].creation_form(), "gravedigger")
    for change, reason in [
        ({"stats": {**good["stats"], "pre": 40}}, "225"),
        ({"stats": {**good["stats"], "pre": 22}}, "paliers"),
        ({"stats": {**good["stats"], "end": 45}}, "20 à 40"),
        ({"stats": {"str": 30}}, "sept"),
        ({"choices": {"vocation": "gravedigger", "origin": "lune"}}, "inconnue"),
        ({"choices": {"vocation": "roi", "origin": "fenlands"}}, "inconnue"),
    ]:
        service, game = salon("d100")
        with pytest.raises(CommandError, match=reason):
            create_hero(service, game, "p1", {**good, **change})


@pytest.mark.parametrize("system", SYSTEMS)
def test_rendre_son_personnage_au_salon(system: str) -> None:
    service, game = salon(system)
    rules = rule_systems()[system]
    form = rules.creation_form()
    first = form.steps[0].options[0].id
    create_hero(service, game, "p1", conseille(form, first))
    purse = service.load(game).purses["hero1"]
    run_player_command(service, game, "p1", {"action": "release", "character_id": "hero1"})
    assert "hero1" not in {c.character_id for c in rules.characters(service.load(game))}
    create_hero(service, game, "p1", conseille(form, first))
    state = service.load(game)
    assert state.purses["hero2"] == purse  # pas de bourse cumulée

    pregen = next(c for c in rules.characters(state) if c.player_id is None).character_id
    with pytest.raises(CommandError, match="pas le tien"):
        run_player_command(service, game, "p2", {"action": "release", "character_id": "hero2"})
    rules.claim(service, game, pregen, "p2")
    release(service, game, pregen)
    assert rules.character(service.load(game), pregen).player_id is None

    rules.start_demo(service, game, None)
    with pytest.raises(CommandError, match="a commencé"):
        release(service, game, "hero2")


@pytest.mark.parametrize(
    ("system", "adventure_id"), [("dnd5e", "sel-de-brumeval"), ("d100", "veillee-de-morne-gue")]
)
def test_groupe_complet_sur_toutes_les_cartes(system: str, adventure_id: str) -> None:
    rules = rule_systems()[system]
    form = rules.creation_form()
    adventure = adventures()[adventure_id]
    key, unit, foe = (
        ("monsters", "monster_id", "goblin-warrior")
        if system == "dnd5e"
        else ("creatures", "creature_id", "bandit")
    )
    first = form.steps[0].options[0].id
    for scene in adventure.scenes:
        for battle in scene.maps:
            service, game = salon(system)
            for i, name in enumerate(["Ana", "Bea", "Cid", "Dan", "Eve", "Fay"], start=1):
                create_hero(service, game, f"p{i}", conseille(form, first, name))
            with pytest.raises(CommandError, match="complet"):
                create_hero(service, game, "p7", conseille(form, first, "Gus"))
            key, unit = (
                ("monsters", "monster_id") if system == "dnd5e" else ("creatures", "creature_id")
            )
            count = len(battle.enemy_spawns)
            args = {"map_id": battle.map_id, key: [{unit: foe, "count": count, "name": None}]}
            text, err = ToolBox(service, game, adventure, scene).run("start_encounter", args)
            assert not err, (battle.map_id, text)


def test_cases_de_depart_en_plus() -> None:
    spec = MapSpec(width=3, height=2, walls=[(1, 0)])
    assert party_cells([(0, 0)], 1, spec, []) == [(0, 0)]
    assert party_cells([(0, 0)], 3, spec, [(2, 0)]) == [(0, 0), (0, 1), (1, 1)]
    with pytest.raises(ValueError):
        party_cells([(0, 0)], 6, spec, [])


def test_arrivee_en_cours_d_aventure() -> None:
    service, game = salon()
    service.execute(
        game,
        lambda _s, _r: [SceneStarted(scene_id="col", adventure_id="sel-de-brumeval")],
    )
    form = rule_systems()["dnd5e"].creation_form()
    create_hero(service, game, "p1", conseille(form, "cleric"))
    story = build_story(service.load(game), [s.event for s in service.store.load(game)])
    # Une seule ligne : l'équipement de départ ne remplit pas le récit.
    assert [e.text for e in story.entries[1:]] == ["Ysolde rejoint l'aventure."]


def test_creer_depuis_le_telephone() -> None:
    c: TestClient = client()
    form = c.get("/api/systems/dnd5e/creation").json()
    assert c.get("/api/systems/nope/creation").status_code == 404
    parsed = CreationForm.model_validate(form)
    code = c.post("/api/games", json={}).json()["code"]
    token = c.post(f"/api/games/{code}/join", json={"name": "A"}).json()["token"]
    hero = {**conseille(parsed, "wizard"), "appearance": {"hair": 12}}
    assert HeroDraft.model_validate(hero).gender == "f"
    with c.websocket_connect(f"/ws/{code}?token={token}") as phone:
        assert phone.receive_json()["view"]["can_create"] is True
        phone.send_json({"action": "create", "hero": {**hero, "name": "Aria"}})
        assert "s'appelle déjà" in phone.receive_json()["message"]
        phone.send_json({"action": "create", "hero": hero})
        view = phone.receive_json()["view"]
        me = view["characters"][0]
        assert me["sections"][0]["title"].endswith("Magicienne niv. 1")
        assert me["appearance"]["hair"] == 12 and view["can_release"] is True
        assert any(f["label"] == t("dnd5e.items.fire-bolt") for f in me["sections"][0]["fields"])
        c.post(f"/api/games/{code}/demo")
        view = phone.receive_json()["view"]
        party = [k["figure"] for k in view["encounter"]["tokens"] if k["team"] == "party"]
        assert party == ["wizard"]


def test_pas_de_creation_pendant_un_combat() -> None:
    service, game = salon()
    rules = rule_systems()["dnd5e"]
    form = rules.creation_form()
    create_hero(service, game, "p1", conseille(form, "fighter"))
    rules.start_demo(service, game, None)
    assert rules.in_combat(service.load(game))
    with pytest.raises(CommandError, match="fin du combat"):
        create_hero(service, game, "p2", conseille(form, "bard", "Bea"))
