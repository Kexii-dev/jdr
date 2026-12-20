"""Les règles en greffon : le salon et le MJ ne dépendent pas de la 5e."""

from typing import Any

from fastapi.testclient import TestClient

from jdr.config import Settings
from jdr.core.events import Event
from jdr.core.game import CommandError, GameService
from jdr.core.state import GameState, SystemState, register_system
from jdr.core.store import InMemoryEventStore
from jdr.gm.tools import ToolBox, all_tool_definitions
from jdr.main import create_app
from jdr.rules.system import (
    CharacterRef,
    GmContext,
    GmHandler,
    MonsterTurn,
    RuleSystem,
    StoryKind,
    register_rules,
    rule_systems,
)


class Bidon(RuleSystem):
    """Le plus petit système possible : un personnage, aucun combat, aucun outil."""

    system_id = "bidon"
    title = "Système bidon"

    def characters(self, state: GameState) -> list[CharacterRef]:
        return [CharacterRef("zed", "Zed", "p1")]

    def in_combat(self, state: GameState) -> bool:
        return False

    def tv_view(self, state: GameState, log: list[str]) -> dict[str, Any]:
        players = [{"id": p.player_id, "name": p.name} for p in state.players.values()]
        return {"code": state.game_id, "players": players, "encounter": None}

    def player_view(self, state: GameState, player_id: str) -> dict[str, Any]:
        return {"player": {"id": player_id}, "characters": [], "claimable": []}

    def battle_log(self, service: GameService, state: GameState) -> list[str]:
        return []

    def story_line(
        self, state: GameState, event: Event, in_scene: bool
    ) -> tuple[StoryKind, str] | None:
        return None

    def create_pregens(self, service: GameService, game_id: str) -> None:
        pass

    def claim(self, service: GameService, game_id: str, character_id: str, player_id: str) -> None:
        raise CommandError("Rien à prendre.")

    def player_action(
        self,
        service: GameService,
        game_id: str,
        character_id: str,
        msg: dict[str, Any],
        monster_ai: MonsterTurn | None,
    ) -> None:
        raise CommandError("Action inconnue.")

    def gm_rules(self, locale: str) -> str:
        return "# Règles bidon"

    def gm_state(self, state: GameState) -> list[str]:
        return ["- Zed"]

    def gm_tool_definitions(self, locale: str) -> list[dict[str, Any]]:
        return []

    def gm_tools(self, ctx: GmContext) -> dict[str, GmHandler]:
        return {}


register_system("bidon", SystemState)
register_rules(Bidon())


def client() -> TestClient:
    return TestClient(
        create_app(Settings(store="memory", secret_key="test", gm="off"), InMemoryEventStore())
    )


def test_les_systemes_disponibles() -> None:
    c = client()
    systems = {s["id"]: s for s in c.get("/api/systems").json()}
    assert "dnd5e" in systems and "bidon" in systems
    assert systems["d100"]["title"] == "Grimdark" and systems["d100"]["pitch"]
    assert c.post("/api/games", json={"rules_system": "inconnu"}).status_code == 400
    adventures = c.get("/api/adventures", params={"system": "dnd5e"}).json()
    assert adventures and all(a["system"] == "dnd5e" for a in adventures)
    assert c.get("/api/adventures", params={"system": "bidon"}).json() == []


def test_un_salon_sur_un_autre_systeme() -> None:
    c = client()
    code = c.post("/api/games", json={"rules_system": "bidon"}).json()["code"]
    token = c.post(f"/api/games/{code}/join", json={"name": "David"}).json()["token"]
    assert c.get(f"/api/games/{code}").json()["system"] == "bidon"
    assert c.post(f"/api/games/{code}/demo").status_code == 409
    with c.websocket_connect(f"/ws/{code}?token={token}") as phone:
        view = phone.receive_json()["view"]
        assert view["system"] == "bidon" and view["story"] == []
        phone.send_json({"action": "claim", "character_id": "zed"})
        assert phone.receive_json() == {"type": "error", "message": "Rien à prendre."}


def test_le_mj_recoit_les_outils_du_systeme() -> None:
    bidon = rule_systems()["bidon"]
    names = [d["name"] for d in all_tool_definitions(bidon)]
    assert "narrate" in names and "ability_check" not in names
    service = GameService(InMemoryEventStore())
    game = service.create_game("Test", rules_system="bidon").game_id
    box = ToolBox(service, game, None, None)
    assert box.run("ability_check", {})[1] is True
    text, err = box.run("whisper", {"character_id": "zed", "text": "Psst."})
    assert not err and "Zed" in text
