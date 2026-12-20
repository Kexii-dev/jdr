import os
import uuid
from collections.abc import Iterator

import pytest

from jdr.core.store import EventStore, InMemoryEventStore, PostgresEventStore

PG_URL = os.environ.get("JDR_DATABASE_URL")


@pytest.fixture(params=["memoire", pytest.param("postgres", marks=pytest.mark.db)])
def store(request: pytest.FixtureRequest) -> Iterator[EventStore]:
    if request.param == "memoire":
        yield InMemoryEventStore()
        return
    if not PG_URL:
        pytest.skip("pas de PostgreSQL configuré (JDR_DATABASE_URL)")
    pg = PostgresEventStore(PG_URL)
    pg.migrate()
    yield pg


@pytest.fixture
def game_id() -> str:
    return f"test-{uuid.uuid4()}"
