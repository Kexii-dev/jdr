"""Extensions : cochées à la création d'une partie, visibles par le salon et le MJ."""

import pytest
from fastapi.testclient import TestClient

from jdr.config import Settings
from jdr.core.game import GameService
from jdr.core.store import InMemoryEventStore
from jdr.ext import check, extensions, for_system
from jdr.gm.orchestrator import GameMaster
from jdr.gm.scenes import adventures
from jdr.i18n import t
from jdr.main import create_app
from jdr.rules.system import rule_systems


def client() -> TestClient:
    settings = Settings(store="memory", secret_key="test", gm="off")
    return TestClient(create_app(settings, InMemoryEventStore()))


def test_vapeur_compatible_avec_les_deux_systemes() -> None:
    assert "steampunk" in extensions()
    for system in ("dnd5e", "d100"):
        assert [e.extension_id for e in for_system(system)] == ["steampunk"]
    assert check("d100", ["steampunk", "steampunk"]) == ["steampunk"]
    with pytest.raises(ValueError):
        check("d100", ["inconnue"])


def test_partie_garde_ses_extensions() -> None:
    service = GameService(InMemoryEventStore())
    state = service.create_game("x", game_id="g", rules_system="d100", extensions=["steampunk"])
    assert state.extensions == ("steampunk",)
    assert service.load("g").extensions == ("steampunk",)
    assert service.create_game("y", game_id="h").extensions == ()


def test_api_creation_avec_extension() -> None:
    c = client()
    systems = {s["id"]: s for s in c.get("/api/systems").json()}
    assert systems["d100"]["extensions"][0]["id"] == "steampunk"
    body = {"rules_system": "d100", "extensions": ["steampunk"]}
    code = c.post("/api/games", json=body).json()["code"]
    assert c.get(f"/api/games/{code}").json()["extensions"] == ["steampunk"]
    bad = c.post("/api/games", json={"rules_system": "d100", "extensions": ["nope"]})
    assert bad.status_code == 400


def test_aventures_filtrees_par_extension() -> None:
    c = client()
    sans = {a["id"] for a in c.get("/api/adventures", params={"system": "d100"}).json()}
    avec = c.get("/api/adventures", params={"system": "d100", "ext": "steampunk"}).json()
    # Les aventures sans extension restent jouables quand une extension est cochée.
    assert sans <= {a["id"] for a in avec}
    for a in adventures().values():
        assert a.playable(a.rules_system, tuple(a.extensions))
        if a.extensions:
            assert not a.playable(a.rules_system, ())


def test_consignes_du_mj_avec_extension() -> None:
    gm = GameMaster(create=None)  # type: ignore[arg-type]
    system = rule_systems()["d100"]
    plain = gm.system_blocks(system, None, None)[0]["text"]
    steam = gm.system_blocks(system, None, None, ("steampunk",))[0]["text"]
    assert "Vapeur" not in plain and "Vapeur" in steam


def test_textes_des_extensions_fusionnes() -> None:
    assert t("health.ok") == "Le serveur fonctionne."
    assert t("steampunk.title") == "Vapeur"
