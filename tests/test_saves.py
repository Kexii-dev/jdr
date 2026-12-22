"""Parties enregistrées : liste, suppression, écrans et MJ encore actifs."""

import asyncio
import time
from typing import Any

import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect
from tests_support import client

from jdr.config import Settings
from jdr.core.events import PlayerJoined
from jdr.core.game import GameService
from jdr.core.store import InMemoryEventStore
from jdr.gm.events import AdventureEnded, SceneStarted
from jdr.gm.orchestrator import GameMaster
from jdr.main import create_app


def test_liste_des_parties() -> None:
    c = client()
    assert c.get("/api/games").json() == []
    body = {"name": "Cuivre", "extensions": ["steampunk"]}
    first = c.post("/api/games", json=body).json()["code"]
    second = c.post("/api/games", json={"name": "Cendre", "rules_system": "d100"}).json()["code"]
    token = c.post(f"/api/games/{first}/join", json={"name": "David"}).json()["token"]
    with c.websocket_connect(f"/ws/{first}?token={token}") as phone:
        phone.receive_json()
        phone.send_json({"action": "claim", "character_id": "aria"})
        phone.receive_json()

    saves = c.get("/api/games").json()
    assert [s["code"] for s in saves] == [first, second]
    assert saves[0]["name"] == "Cuivre" and saves[0]["status"] == "lobby"
    assert saves[0]["players"] == ["David"] and saves[0]["characters"] == ["Aria"]
    assert len(saves[0]["extensions"]) == 1
    assert saves[1]["characters"] == [] and saves[1]["system"] != saves[0]["system"]

    service: GameService = c.app.state.service  # type: ignore[attr-defined]
    start = SceneStarted(scene_id="col", adventure_id="sel-de-brumeval")
    service.execute(second, lambda _s, _r: [start])
    save = c.get("/api/games").json()[0]
    assert (save["code"], save["status"]) == (second, "playing")
    assert save["adventure"] and save["scene"]
    end = AdventureEnded(adventure_id="sel-de-brumeval", epilogue="Fin.")
    service.execute(second, lambda _s, _r: [end])
    assert c.get("/api/games").json()[0]["status"] == "over"


def test_partie_illisible_listee_et_supprimable() -> None:
    c = client()
    good = c.post("/api/games", json={"name": "Saine"}).json()["code"]
    store: InMemoryEventStore = c.app.state.service.store  # type: ignore[attr-defined]
    store.append("CASSEE", 0, [PlayerJoined(player_id="p1", name="X")])
    saves = {s["code"]: s["status"] for s in c.get("/api/games").json()}
    assert saves == {good: "lobby", "CASSEE": "unreadable"}
    assert c.delete("/api/games/CASSEE").status_code == 204
    assert [s["code"] for s in c.get("/api/games").json()] == [good]


def test_suppression_previent_les_ecrans() -> None:
    c = client()
    code = c.post("/api/games", json={}).json()["code"]
    kept = c.post("/api/games", json={}).json()["code"]
    with c.websocket_connect(f"/ws/{code}") as tv:
        tv.receive_json()
        assert c.delete(f"/api/games/{code}").status_code == 204
        with pytest.raises(WebSocketDisconnect) as gone:
            tv.receive_json()
        assert gone.value.code == 4404
    assert c.get(f"/api/games/{code}").status_code == 404
    assert c.delete(f"/api/games/{code}").status_code == 404
    assert [s["code"] for s in c.get("/api/games").json()] == [kept]
    # Un écran qui se reconnecte reçoit le même code, et n'insiste pas.
    with c.websocket_connect(f"/ws/{code}") as tv, pytest.raises(WebSocketDisconnect) as gone:
        tv.receive_json()
    assert gone.value.code == 4404


def test_suppression_arrete_le_mj() -> None:
    calls: list[str] = []
    cancelled: list[bool] = []

    async def slow(**_: Any) -> Any:
        calls.append("appel")
        try:
            await asyncio.sleep(30)
        except asyncio.CancelledError:
            cancelled.append(True)
            raise

    app = create_app(
        Settings(store="memory", secret_key="test"), InMemoryEventStore(), gm=GameMaster(slow)
    )
    with TestClient(app) as c:
        code = c.post("/api/games", json={}).json()["code"]
        c.post(f"/api/games/{code}/join", json={"name": "David"})
        assert c.post(f"/api/games/{code}/adventure").status_code == 200
        for _ in range(100):
            if calls:
                break
            time.sleep(0.02)
        assert c.delete(f"/api/games/{code}").status_code == 204
        assert cancelled == [True] and len(calls) == 1
        assert code not in app.state.hub.gm_busy and not app.state.desk.running
        assert c.get("/api/games").json() == []
