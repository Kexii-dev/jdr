"""MJ IA : outils, boucle d'appels et tactique des monstres, avec un faux client Claude."""

import asyncio
import time
from collections.abc import Callable
from types import SimpleNamespace
from typing import Any

import pytest
from fastapi.testclient import TestClient

from jdr.config import Settings
from jdr.core.draft import Draft
from jdr.core.events import IdentitySet
from jdr.core.game import GameService
from jdr.core.store import InMemoryEventStore
from jdr.gm.events import GmTurnEnded, Narrated, PlayerSpoke, SceneStarted
from jdr.gm.orchestrator import GameMaster, GmConfig
from jdr.gm.scenes import adventures
from jdr.gm.story import build_story
from jdr.gm.tactics import ClaudeTactician, Tactic, describe, llm_monster_ai, play_tactic
from jdr.gm.tools import SCHEMAS, ToolBox, all_tool_definitions
from jdr.gm.usage import Usage
from jdr.main import create_app
from jdr.rules.dnd5e import Dnd5e
from jdr.rules.dnd5e.combat import Combat
from jdr.rules.dnd5e.combat.reducers import encounter
from jdr.rules.dnd5e.plugin import SCHEMAS as DND_SCHEMAS
from jdr.rules.dnd5e.pregens import create_pregens, start_ambush
from jdr.rules.dnd5e.state import system_state
from jdr.rules.system import rule_systems

ADV = adventures()["sel-de-brumeval"]


def tool_use(name: str, args: dict[str, Any], id_: str = "t1") -> SimpleNamespace:
    return SimpleNamespace(type="tool_use", name=name, input=args, id=id_)


def reply(*blocks: Any, stop: str = "tool_use") -> SimpleNamespace:
    return SimpleNamespace(content=list(blocks), stop_reason=stop)


class FakeClaude:
    """Rejoue des réponses écrites à l'avance et garde les requêtes reçues."""

    def __init__(self, *responses: Any) -> None:
        self.responses = list(responses)
        self.requests: list[dict[str, Any]] = []

    async def __call__(self, **kwargs: Any) -> Any:
        self.requests.append({**kwargs, "messages": list(kwargs["messages"])})
        item = self.responses.pop(0)
        if isinstance(item, Exception):
            raise item
        return item


def setup_game(service: GameService, player: bool = True) -> str:
    game = service.create_game("Test", seed=7).game_id
    if player:
        service.join(game, "p1", "David")
    create_pregens(Dnd5e(service), game)
    if player:
        Dnd5e(service).claim(game, "aria", "p1")
    service.execute(
        game, lambda _s, _r: [SceneStarted(scene_id="col", adventure_id="sel-de-brumeval")]
    )
    return game


async def direct(fn: Callable[[], Any]) -> Any:
    return fn()


async def nothing() -> None:
    return None


def play(gm: GameMaster, service: GameService, game: str, trigger: Any = "start") -> None:
    asyncio.run(gm.play(service, game, trigger, direct, nothing))


# --- Outils ---------------------------------------------------------------


def test_definitions_completes_et_traduites() -> None:
    defs = all_tool_definitions(rule_systems()["dnd5e"])
    assert [d["name"] for d in defs] == [*SCHEMAS, *DND_SCHEMAS]
    for d in defs:
        assert "strict" not in d and d["description"]
        schema = d["input_schema"]
        assert schema["additionalProperties"] is False
        assert set(schema["required"]) == set(schema["properties"])
        assert all("description" in p for p in schema["properties"].values())


def test_outils_appellent_le_moteur() -> None:
    service = GameService(InMemoryEventStore())
    game = setup_game(service)
    box = ToolBox(service, game, ADV, ADV.scene("col"))

    text, err = box.run("narrate", {"text": "La pluie tombe."})
    assert not err
    text, err = box.run("whisper", {"character_id": "aria", "text": "Tu sens un regard."})
    assert not err
    text, err = box.run("whisper", {"character_id": "brann", "text": "x"})
    assert err and "Aucun joueur" in text

    text, err = box.run(
        "ability_check",
        {
            "character_id": "aria",
            "skill": "perception",
            "ability": None,
            "dc": 13,
            "advantage": "none",
        },
    )
    assert not err and "DD 13" in text
    text, err = box.run(
        "ability_check",
        {"character_id": "aria", "skill": "danse", "ability": None, "dc": 13, "advantage": "none"},
    )
    assert err and "Compétence inconnue" in text
    text, err = box.run("ability_check", {"character_id": "aria"})
    assert err and "Paramètres invalides" in text

    assert not box.run("roll_dice", {"expression": "2d6+1", "reason": "météo"})[1]
    assert box.run("roll_dice", {"expression": "abc", "reason": ""})[1]
    assert not box.run("give_item", {"character_id": "brann", "item_id": "rope", "quantity": 2})[1]
    assert not box.run("remove_item", {"character_id": "brann", "item_id": "rope", "quantity": 1})[
        1
    ]
    found, _ = box.run("search_srd", {"kind": "item", "query": "épée longue"})
    assert "longsword" in found
    found, _ = box.run("search_srd", {"kind": "monster", "query": "goblin"})
    assert "goblin-boss" in found
    assert box.run("outil_inconnu", {})[1]

    state = service.load(game)
    story = build_story(state, [s.event for s in service.store.load(game)])
    kinds = [e.kind for e in story.entries]
    assert "gm" in kinds and "whisper" in kinds and "roll" in kinds
    whisper = next(e for e in story.entries if e.kind == "whisper")
    assert whisper.visible_to("p1") and not whisper.visible_to("p2")
    assert not whisper.visible_to(None)


def test_lancer_un_combat_sur_une_carte_de_la_scene() -> None:
    service = GameService(InMemoryEventStore())
    game = setup_game(service, player=False)
    box = ToolBox(service, game, ADV, ADV.scene("col"))
    text, err = box.run(
        "start_encounter",
        {
            "map_id": "nulle-part",
            "monsters": [{"monster_id": "goblin-warrior", "count": 2, "name": None}],
        },
    )
    assert err and "col" in text
    text, err = box.run(
        "start_encounter",
        {
            "map_id": "col",
            "monsters": [
                {"monster_id": "goblin-warrior", "count": 2, "name": "Gobelin"},
                {"monster_id": "goblin-boss", "count": 1, "name": "Grisdent"},
            ],
        },
    )
    assert not err, text
    enc = system_state(service.load(game)).encounter
    assert enc is not None
    names = {c.name for c in enc.combatants.values()}
    assert {"Aria", "Brann", "Gobelin 1", "Gobelin 2", "Grisdent"} <= names
    text, err = box.run(
        "start_encounter",
        {"map_id": "col", "monsters": [{"monster_id": "goblin-warrior", "count": 1, "name": None}]},
    )
    assert err and "déjà en cours" in text


# --- Boucle du MJ -----------------------------------------------------------


def test_tour_du_mj_avec_outils_et_erreur_corrigee() -> None:
    service = GameService(InMemoryEventStore())
    game = setup_game(service)
    service.execute(
        game,
        lambda _s, _r: [
            PlayerSpoke(player_id="p1", character_id="aria", text="Je scrute le muret.")
        ],
    )
    fake = FakeClaude(
        reply(
            SimpleNamespace(type="thinking", thinking="", signature="x"),
            tool_use(
                "ability_check",
                {
                    "character_id": "aria",
                    "skill": "perception",
                    "ability": None,
                    "dc": 13,
                    "advantage": "none",
                },
                "a",
            ),
            tool_use("give_item", {"character_id": "aria", "item_id": "nope", "quantity": 1}, "b"),
        ),
        reply(tool_use("narrate", {"text": "Un reflet de lame trahit les gobelins."}, "c")),
        reply(SimpleNamespace(type="text", text="(fin)"), stop="end_turn"),
    )
    play(GameMaster(fake, GmConfig()), service, game, "players")

    first = fake.requests[0]
    assert first["model"] == "claude-opus-5-5"
    assert first["thinking"] == {"type": "adaptive"}
    assert first["fallbacks"] == "default"
    assert first["cache_control"] == {"type": "ephemeral"}  # le prompt du tour, d'étape en étape
    assert first["system"][-1]["cache_control"] == {"type": "ephemeral"}
    assert "Grisdent" in first["system"][-1]["text"]
    assert len([b for b in first["system"] if "cache_control" in b]) == 2
    prompt = first["messages"][0]["content"]
    assert "Je scrute le muret." in prompt and "`aria`" in prompt

    results = fake.requests[1]["messages"][-1]["content"]
    assert results[0]["is_error"] is False and "DD 13" in results[0]["content"]
    assert results[1]["is_error"] is True and "Objet inconnu" in results[1]["content"]

    events = [s.event for s in service.store.load(game)]
    assert isinstance(events[-1], GmTurnEnded)
    narrated = [e for e in events if isinstance(e, Narrated)]
    assert [n.text for n in narrated] == ["Un reflet de lame trahit les gobelins."]
    assert build_story(service.load(game), events).pending == []


def test_texte_hors_outil_et_refus_et_panne() -> None:
    service = GameService(InMemoryEventStore())
    game = setup_game(service)
    texte = FakeClaude(reply(SimpleNamespace(type="text", text="Bienvenue !"), stop="end_turn"))
    play(GameMaster(texte), service, game)
    refus = FakeClaude(reply(stop="refusal"))
    play(GameMaster(refus), service, game)
    panne = FakeClaude(RuntimeError("réseau"))
    play(GameMaster(panne), service, game)

    events = [s.event for s in service.store.load(game)]
    narrated = [e for e in events if isinstance(e, Narrated)]
    assert narrated[0].text == "Bienvenue !" and narrated[0].kind == "story"
    assert narrated[1].kind == "system" and "préfère ne pas" in narrated[1].text
    assert narrated[2].kind == "system" and "RuntimeError" in narrated[2].text
    assert sum(isinstance(e, GmTurnEnded) for e in events) == 3


def test_le_mj_s_arrete_apres_trop_d_etapes() -> None:
    service = GameService(InMemoryEventStore())
    game = setup_game(service)
    loop = [reply(tool_use("roll_dice", {"expression": "1d6", "reason": "x"})) for _ in range(5)]
    fake = FakeClaude(*loop)
    play(GameMaster(fake, GmConfig(max_steps=3, fallbacks=False)), service, game)
    assert len(fake.requests) == 3 and "fallbacks" not in fake.requests[0]


# --- Tactique des monstres -----------------------------------------------------


def ambush() -> tuple[GameService, str]:
    service = GameService(InMemoryEventStore())
    game = service.create_game("Test", seed=3).game_id
    create_pregens(Dnd5e(service), game)
    return service, game


def test_plan_valide_joue_et_plan_impossible_refuse() -> None:
    service, game = ambush()
    start_ambush(Combat(service), game)
    state = service.load(game)
    enc = encounter(state)
    gob = next(c for c in enc.combatants.values() if c.kind == "monster")
    assert "Tu joues" in describe(enc, gob.combatant_id)

    draft = Draft(state, _roller(service, game))
    far = Tactic(target_id="aria", move_to=[0, 0], attack="melee")
    assert not play_tactic(draft, gob.combatant_id, far)
    ally = Tactic(target_id=gob.combatant_id, move_to=None, attack="none")
    assert not play_tactic(draft, gob.combatant_id, ally)


def _roller(service: GameService, game: str) -> Any:
    from jdr.core.game import Roller

    return Roller(service.load(game))


def test_ia_des_monstres_avec_repli() -> None:
    calls: list[str] = []

    def choose(enc: Any, monster_id: str) -> Tactic | None:
        calls.append(monster_id)
        if len(calls) == 1:
            raise RuntimeError("API absente")
        me = enc.combatants[monster_id]
        target = min(enc.enemies_of(me), key=lambda t: abs(t.pos[0] - me.pos[0]))
        return Tactic(target_id=target.combatant_id, move_to=None, attack="ranged")

    service, game = ambush()
    combat = Combat(service, llm_monster_ai(choose))
    start_ambush(combat, game)
    enc = combat.encounter(game)
    for _ in range(30):
        if enc.over:
            break
        combat.end_turn(game, enc.active.combatant_id)
        enc = combat.encounter(game)
    assert calls, "les monstres ont demandé une tactique"


def test_tacticien_sur_haiku_sans_repli_api() -> None:
    requests: list[dict[str, Any]] = []

    def create(**kwargs: Any) -> Any:
        requests.append(kwargs)
        return reply(
            tool_use("choose_tactic", {"target_id": "aria", "move_to": None, "attack": "none"})
        )

    service, game = ambush()
    start_ambush(Combat(service), game)
    enc = encounter(service.load(game))
    gob = next(c for c in enc.combatants.values() if c.kind == "monster")
    tactic = ClaudeTactician(create)(enc, gob.combatant_id)
    assert tactic is not None and tactic.target_id == "aria"
    assert requests[0]["model"] == Settings().gm_tactics_model == "claude-haiku-5-5"
    assert "fallbacks" not in requests[0]
    ClaudeTactician(create, model="claude-opus-5-5")(enc, gob.combatant_id)
    assert requests[1]["fallbacks"] == "default"


# --- Coût -----------------------------------------------------------------------


def test_cout_du_tour_dans_les_logs(caplog: pytest.LogCaptureFixture) -> None:
    def used(answer: SimpleNamespace, fresh: int, write: int, read: int, out: int) -> Any:
        answer.model = "claude-opus-5-5"
        answer.usage = SimpleNamespace(
            input_tokens=fresh,
            cache_creation_input_tokens=write,
            cache_read_input_tokens=read,
            output_tokens=out,
        )
        return answer

    service = GameService(InMemoryEventStore())
    game = setup_game(service)
    fake = FakeClaude(
        used(reply(tool_use("narrate", {"text": "Le vent."})), 0, 10_000, 0, 500),
        used(reply(stop="end_turn"), 100, 0, 10_000, 0),
    )
    gm = GameMaster(fake)
    with caplog.at_level("INFO", logger="jdr"):
        play(gm, service, game)
    # 10 000 x 5 $ + 500 x 20 $ + 100 x 4 $ + 10 000 x 0,20 $, par million
    assert gm.meter.total == pytest.approx(0.0624)
    assert "Tour du MJ : ≈ 0.0624 $ (2 appel(s)" in caplog.text


def test_cout_inconnu_sans_tarif() -> None:
    usage = Usage()
    usage.add(SimpleNamespace(usage=SimpleNamespace(input_tokens=5, output_tokens=1)), "autre")
    assert usage.calls == 1 and usage.fresh == 5 and usage.cost is None


# --- Salon ----------------------------------------------------------------------


def test_salon_parler_au_mj() -> None:
    fake = FakeClaude(
        reply(tool_use("narrate", {"text": "Le col vous attend."})),
        reply(stop="end_turn"),
        reply(tool_use("narrate", {"text": "Brann, tu trouves des traces."})),
        reply(stop="end_turn"),
    )
    gm = GameMaster(fake, GmConfig())
    app = create_app(Settings(store="memory", secret_key="t"), InMemoryEventStore(), gm=gm)
    with TestClient(app) as c:
        code = c.post("/api/games", json={}).json()["code"]
        token = c.post(f"/api/games/{code}/join", json={"name": "David"}).json()["token"]
        assert c.post(f"/api/games/{code}/adventure").status_code == 200

        def story() -> list[str]:
            service: GameService = app.state.service
            state = service.load(code)
            return [
                e.text
                for e in build_story(state, [s.event for s in service.store.load(code)]).entries
            ]

        wait(lambda: "Le col vous attend." in story())
        wait(lambda: not app.state.desk.tasks)
        with c.websocket_connect(f"/ws/{code}?token={token}") as phone:
            view = phone.receive_json()["view"]
            assert view["gm"]["enabled"] and view["can_speak"] is False  # pas encore de personnage
            phone.send_json({"action": "claim", "character_id": "brann"})
            view = phone.receive_json()["view"]
            assert view["can_speak"] is True
            assert any(e["text"] == "Le col vous attend." for e in view["story"])
            phone.send_json(
                {"action": "say", "character_id": "brann", "text": "Je cherche des traces."}
            )
            wait(lambda: "Brann, tu trouves des traces." in story())
        assert "Je cherche des traces." in fake.requests[2]["messages"][0]["content"]


def test_le_mj_connait_le_nom_et_le_genre() -> None:
    service = GameService(InMemoryEventStore())
    game = setup_game(service)
    renamed = IdentitySet(character_id="aria", name="Alaric", gender="m", previous_name="Aria")
    state = service.execute(game, lambda _s, _r: [renamed])
    story = build_story(state, [s.event for s in service.store.load(game)])
    assert story.entries[-1].text == "Aria s'appelle désormais Alaric."
    prompt = GameMaster(FakeClaude(), GmConfig()).turn_prompt(state, story, "players")
    assert "`aria` : Alaric, un homme, Humain Guerrier" in prompt


def wait(ok: Callable[[], bool]) -> None:
    for _ in range(200):
        if ok():
            return
        time.sleep(0.02)
    raise AssertionError("délai dépassé")


# --- Aventure et mémoire de campagne ---------------------------------------------


def test_packs_en_donnees() -> None:
    assert ADV.first_scene == "col"
    for scene in ADV.scenes:
        assert ADV.brief(scene).startswith("# Scène")
        assert all(ADV.scene(n) is not None for n in scene.next)
        for m in scene.maps:
            assert len(m.party_spawns) >= 2 and len(m.enemy_spawns) >= 4
            assert not set(m.walls) & set(m.party_spawns + m.enemy_spawns)
            assert m.decor, "chaque carte a un peu de décor"
            assert not set(m.spec.blocked) & set(m.party_spawns + m.enemy_spawns)
            assert len({d.at for d in m.decor}) == len(m.decor)
            assert all(0 <= x < m.width and 0 <= y < m.height for x, y in (d.at for d in m.decor))
    assert [s.scene_id for s in ADV.scenes if s.ending] == ["brumeval"]
    assert "Brumeval" in ADV.lore()


def test_scenes_memoire_et_fin_d_aventure() -> None:
    service = GameService(InMemoryEventStore())
    game = setup_game(service)
    box = ToolBox(service, game, ADV, ADV.scene("col"))

    text, err = box.run("end_adventure", {"summary": "x", "epilogue": "y"})
    assert err and "pas une fin" in text
    text, err = box.run("change_scene", {"scene_id": "nulle-part", "summary": "x"})
    assert err and "bergerie" in text
    assert not box.run("remember", {"text": "Grisdent doit une faveur à Aria."})[1]
    text, err = box.run(
        "change_scene", {"scene_id": "brumeval", "summary": "Le groupe a payé le péage."}
    )
    assert not err and "Anselme Vary" in text
    assert box.scene is not None and box.scene.scene_id == "brumeval"
    text, err = box.run(
        "end_adventure",
        {"summary": "Vary a avoué.", "epilogue": "La brume retombe sur Brumeval."},
    )
    assert not err, text

    state = service.load(game)
    story = build_story(state, [s.event for s in service.store.load(game)])
    assert story.over and story.scene_id == "brumeval"
    journal = story.journal()
    assert journal["adventure"] == "Le sel de Brumeval"
    assert [s["title"] for s in journal["scenes"]] == ["Le col de Brumeval", "Brumeval"]
    assert journal["notes"] == ["Grisdent doit une faveur à Aria."]
    assert journal["epilogue"] == "La brume retombe sur Brumeval."
    assert story.current_scene()[0].kind == "scene"


def test_le_prompt_resume_les_scenes_passees() -> None:
    service = GameService(InMemoryEventStore())
    game = setup_game(service)
    box = ToolBox(service, game, ADV, ADV.scene("col"))
    box.run("narrate", {"text": "Détail de la première scène."})
    box.run("remember", {"text": "Maëlle cache une lettre."})
    box.run("change_scene", {"scene_id": "bergerie", "summary": "Embuscade repoussée."})
    fake = FakeClaude(reply(stop="end_turn"))
    play(GameMaster(fake), service, game, "players")
    request = fake.requests[0]
    prompt = request["messages"][0]["content"]
    assert "Embuscade repoussée." in prompt and "Maëlle cache une lettre." in prompt
    assert "Détail de la première scène." not in prompt
    system = request["system"]
    assert "Terres de Brume" in system[1]["text"] and "cache_control" in system[1]
    assert "bergerie des gobelins" in system[2]["text"] and "`brumeval`" in system[2]["text"]
