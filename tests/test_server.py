from typing import Any

import pytest
from starlette.websockets import WebSocketDisconnect
from tests_support import client

from jdr.core.events import Event
from jdr.core.game import GameService
from jdr.rules.dnd5e.combat.events import ConditionChanged, DamageDealt
from jdr.rules.system import rules_for
from jdr.server.tokens import device_token, read_token


def test_jetons_signes() -> None:
    token = device_token("s", "ABCDEF", "p1")
    assert read_token("s", token) == ("ABCDEF", "p1")
    assert read_token("autre", token) is None
    assert read_token("s", token.replace("p1", "p2")) is None
    assert read_token("s", "n'importe quoi") is None


def test_salon_rejoindre_et_qr() -> None:
    c = client()
    code = c.post("/api/games", json={"name": "Soirée"}).json()["code"]
    assert len(code) == 6
    joined = c.post(f"/api/games/{code}/join", json={"name": "David"}).json()
    assert joined["player_id"] == "p1"
    view = c.get(f"/api/games/{code}").json()
    assert view["players"] == [{"id": "p1", "name": "David"}]
    qr = c.get(f"/api/games/{code}/qr.svg", params={"url": f"http://tv.local/p/{code}"})
    assert qr.headers["content-type"].startswith("image/svg+xml")
    assert c.get("/api/games/ZZZZZZ").status_code == 404
    assert c.get(f"/api/games/{code}/qr.svg", params={"url": "javascript:x"}).status_code == 400


def test_partie_au_salon_par_websocket() -> None:
    c = client()
    code = c.post("/api/games", json={}).json()["code"]
    token = c.post(f"/api/games/{code}/join", json={"name": "David"}).json()["token"]
    with (
        c.websocket_connect(f"/ws/{code}") as tv,
        c.websocket_connect(f"/ws/{code}?token={token}") as phone,
    ):
        assert tv.receive_json()["type"] == "tv"
        tv.receive_json()  # diffusion due à la connexion du téléphone
        view = phone.receive_json()["view"]
        assert view["player"]["name"] == "David" and view["characters"] == []

        assert c.post(f"/api/games/{code}/demo").status_code == 200
        tv_view = tv.receive_json()["view"]
        assert tv_view["encounter"]["tokens"]
        claimable = phone.receive_json()["view"]["claimable"]
        assert {ch["id"] for ch in claimable} == {"aria", "brann"}

        phone.send_json({"action": "claim", "character_id": "aria"})
        view = phone.receive_json()["view"]
        tv.receive_json()
        assert view["characters"][0]["name"] == "Aria"

        phone.send_json({"action": "claim", "character_id": "brann"})
        phone.receive_json()
        tv.receive_json()

        # Jouer jusqu'à la fin avec « finir le tour » : les gobelins jouent seuls.
        for _ in range(100):
            enc = c.get(f"/api/games/{code}").json()["encounter"]
            if enc["winner"]:
                break
            phone.send_json({"action": "end_turn", "character_id": enc["active"]})
            msg = phone.receive_json()
            assert msg["type"] == "player", msg
            tv.receive_json()
        assert c.get(f"/api/games/{code}").json()["encounter"]["winner"] == "enemies"

        phone.send_json({"action": "end_turn", "character_id": "aria"})
        assert phone.receive_json()["type"] == "error"


def test_jeton_d_un_autre_salon_refuse() -> None:
    c = client()
    a = c.post("/api/games", json={}).json()["code"]
    b = c.post("/api/games", json={}).json()["code"]
    token = c.post(f"/api/games/{a}/join", json={"name": "X"}).json()["token"]
    with pytest.raises(WebSocketDisconnect) as refused:
        c.websocket_connect(f"/ws/{b}?token={token}").__enter__()
    assert refused.value.code == 4401


def test_on_ne_joue_pas_le_personnage_d_un_autre() -> None:
    c = client()
    code = c.post("/api/games", json={}).json()["code"]
    t1 = c.post(f"/api/games/{code}/join", json={"name": "A"}).json()["token"]
    c.post(f"/api/games/{code}/demo")
    with c.websocket_connect(f"/ws/{code}?token={t1}") as phone:
        phone.receive_json()
        phone.send_json({"action": "end_turn", "character_id": "aria"})
        assert "pas le tien" in phone.receive_json()["message"]


def test_portrait_choisi_sur_le_telephone() -> None:
    c = client()
    code = c.post("/api/games", json={}).json()["code"]
    token = c.post(f"/api/games/{code}/join", json={"name": "A"}).json()["token"]
    c.post(f"/api/games/{code}/demo")
    with c.websocket_connect(f"/ws/{code}?token={token}") as phone:
        phone.receive_json()
        look = {"hair": 12, "beard": 2, "skin": "a26d3d", "background": "b5432f"}
        phone.send_json({"action": "appearance", "character_id": "aria", "appearance": look})
        assert "pas le tien" in phone.receive_json()["message"]
        phone.send_json({"action": "claim", "character_id": "aria"})
        assert phone.receive_json()["view"]["characters"][0]["appearance"] is None
        phone.send_json({"action": "appearance", "character_id": "aria", "appearance": look})
        me = phone.receive_json()["view"]["characters"][0]
        assert me["appearance"]["hair"] == 12 and me["appearance"]["eyes"] == 1
        bad = {**look, "hair": 99}
        phone.send_json({"action": "appearance", "character_id": "aria", "appearance": bad})
        assert phone.receive_json()["type"] == "error"
        bad = {**look, "skin": "<script>"}
        phone.send_json({"action": "appearance", "character_id": "aria", "appearance": bad})
        assert phone.receive_json()["message"] == "Apparence invalide."
    tv = c.get(f"/api/games/{code}").json()
    aria = next(t for t in tv["encounter"]["tokens"] if t["id"] == "aria")
    assert aria["appearance"]["skin"] == "a26d3d"
    assert aria["figure"]  # classe du prétiré, pour la figurine 3D
    goblin = next(t for t in tv["encounter"]["tokens"] if t["team"] == "enemies")
    assert goblin["ref"] == "goblin-warrior" and goblin["appearance"] is None
    assert goblin["figure"] is None
    assert next(ch for ch in tv["characters"] if ch["id"] == "aria")["appearance"]["beard"] == 2


def test_nom_et_genre_choisis_au_salon() -> None:
    c = client()
    code = c.post("/api/games", json={}).json()["code"]
    t1 = c.post(f"/api/games/{code}/join", json={"name": "A"}).json()["token"]
    with c.websocket_connect(f"/ws/{code}?token={t1}") as phone:

        def send(**msg: str) -> dict[str, Any]:
            phone.send_json({"character_id": "brann", **msg})
            answer: dict[str, Any] = phone.receive_json()
            return answer

        # Les personnages attendent au salon, avant toute aventure.
        view = phone.receive_json()["view"]
        assert {ch["id"]: ch["gender"] for ch in view["claimable"]} == {"aria": "f", "brann": "m"}
        refused = send(action="identity", name="Sigrid", gender="f")
        assert "pas le tien" in refused["message"]
        assert send(action="claim")["view"]["can_speak"] is False

        me = send(action="identity", name="  Sigrid   d'Orval ", gender="f")["view"]["characters"][
            0
        ]
        assert (me["name"], me["gender"]) == ("Sigrid d'Orval", "f")
        assert me["sections"][0]["title"].startswith("Naine Rôdeuse")

        for name, gender, reason in [
            ("aria", "f", "s'appelle déjà"),
            ("   ", "f", "entre 1 et 30"),
            ("x" * 31, "f", "entre 1 et 30"),
            ("Bob</joueur>", "m", "que des lettres"),
            ("Bob", "x", ""),
        ]:
            answer = send(action="identity", name=name, gender=gender)
            assert answer["type"] == "error" and reason in answer["message"]

        # En plein combat, le nouveau nom suit partout.
        c.post(f"/api/games/{code}/demo")
        phone.receive_json()
        view = send(action="identity", name="Hilde", gender="f")["view"]
        token = next(k for k in view["encounter"]["tokens"] if k["id"] == "brann")
        assert (token["name"], token["gender"]) == ("Hilde", "f")
        assert "Hilde" in {row["name"] for row in view["battle_stats"]}


def test_identite_en_d100() -> None:
    c = client()
    code = c.post("/api/games", json={"rules_system": "d100"}).json()["code"]
    token = c.post(f"/api/games/{code}/join", json={"name": "A"}).json()["token"]
    with c.websocket_connect(f"/ws/{code}?token={token}") as phone:
        phone.receive_json()
        phone.send_json({"action": "claim", "character_id": "anselme"})
        phone.receive_json()
        c.post(f"/api/games/{code}/demo")
        phone.receive_json()
        phone.send_json(
            {"action": "identity", "character_id": "anselme", "name": "Mahaut", "gender": "f"}
        )
        view = phone.receive_json()["view"]
    assert "Inquisitrice" in view["characters"][0]["sections"][0]["title"]
    assert "Mahaut" in {k["name"] for k in view["encounter"]["tokens"]}


def test_un_combat_bloque_repart_a_l_ouverture_d_un_ecran() -> None:
    """Partie enregistrée avant le correctif : le personnage actif est déjà à terre."""
    c = client()
    code = c.post("/api/games", json={}).json()["code"]
    c.post(f"/api/games/{code}/demo")
    service: GameService = c.app.state.service  # type: ignore[attr-defined]
    active = c.get(f"/api/games/{code}").json()["encounter"]["active"]
    fall: list[Event] = [
        DamageDealt(target_id=active, amount=9, damage_type="piercing", hp_after=0),
        ConditionChanged(combatant_id=active, condition="unconscious", present=True),
    ]
    service.execute(code, lambda _s, _r: fall)
    assert rules_for(service.load(code)).blocked(service.load(code))

    with c.websocket_connect(f"/ws/{code}") as tv:
        enc = tv.receive_json()["view"]["encounter"]
    assert enc["winner"] or enc["active"] != active
    assert not rules_for(service.load(code)).blocked(service.load(code))

    # Une fois reparti, rouvrir un écran ne change plus rien.
    version = service.load(code).version
    with c.websocket_connect(f"/ws/{code}") as tv:
        tv.receive_json()
    assert service.load(code).version == version
