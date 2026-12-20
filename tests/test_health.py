import os

import pytest
from fastapi.testclient import TestClient

from jdr import db
from jdr.main import app

client = TestClient(app)


def test_health_sans_base(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(db, "ping", lambda url: False)
    body = client.get("/health").json()
    assert body["status"] == "degraded"
    assert body["database"] is False
    assert body["message"] == "La base de données ne répond pas."


@pytest.mark.db
@pytest.mark.skipif("JDR_DATABASE_URL" not in os.environ, reason="pas de PostgreSQL configuré")
def test_health_avec_base() -> None:
    body = client.get("/health").json()
    assert body == {
        "status": "ok",
        "version": "0.1.0",
        "database": True,
        "message": "Le serveur fonctionne.",
    }
