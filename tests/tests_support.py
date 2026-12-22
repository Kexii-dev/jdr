"""Personnages de test partagés."""

from fastapi.testclient import TestClient

from jdr.config import Settings
from jdr.core.store import InMemoryEventStore
from jdr.main import create_app
from jdr.rules.dnd5e import CharacterSpec

ARIA = CharacterSpec(
    character_id="aria",
    player_id=None,
    name="Aria",
    class_id="fighter",
    species_id="human",
    background_id="soldier",
    base_scores={"str": 15, "dex": 13, "con": 14, "int": 8, "wis": 12, "cha": 10},
    ability_bonus={"str": 2, "con": 1},
    class_skills=["perception", "survival"],
)


def client() -> TestClient:
    return TestClient(
        create_app(Settings(store="memory", secret_key="test", gm="off"), InMemoryEventStore())
    )
