"""Journal d'événements : en mémoire pour les tests, PostgreSQL en vrai.

Le journal est en ajout seul. `append` exige la version attendue de la
partie : si quelqu'un a écrit entre-temps, l'écriture est refusée
(`ConcurrencyError`) au lieu d'écraser son événement. Seule exception à l'ajout
seul : `delete` efface une partie entière, jamais une portion de son journal.
"""

from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime
from typing import Protocol

import psycopg
from psycopg.types.json import Jsonb

from jdr.core.events import Event, GameCreated, StoredEvent


class ConcurrencyError(Exception):
    """La partie a changé depuis la lecture : il faut relire puis réessayer."""


@dataclass(frozen=True)
class SavedGame:
    """Une partie du journal, sans relire ses événements."""

    game_id: str
    name: str
    started_at: datetime
    played_at: datetime


class EventStore(Protocol):
    def append(
        self, game_id: str, expected_version: int, events: list[Event]
    ) -> list[StoredEvent]: ...

    def load(self, game_id: str) -> list[StoredEvent]: ...

    def games(self) -> list[SavedGame]:
        """Toutes les parties, la dernière jouée d'abord."""
        ...

    def delete(self, game_id: str) -> bool:
        """Efface une partie pour de bon ; False si elle n'existe pas."""
        ...


class InMemoryEventStore:
    def __init__(self) -> None:
        self._streams: dict[str, list[StoredEvent]] = defaultdict(list)

    def append(self, game_id: str, expected_version: int, events: list[Event]) -> list[StoredEvent]:
        stream = self._streams[game_id]
        if len(stream) != expected_version:
            raise ConcurrencyError(f"Version attendue {expected_version}, actuelle {len(stream)}")
        stored = [
            StoredEvent(game_id=game_id, seq=expected_version + i + 1, event=e)
            for i, e in enumerate(events)
        ]
        stream.extend(stored)
        return stored

    def load(self, game_id: str) -> list[StoredEvent]:
        return list(self._streams.get(game_id, []))

    def games(self) -> list[SavedGame]:
        found = []
        for game_id, stream in self._streams.items():
            if stream:
                first = stream[0].event
                name = first.name if isinstance(first, GameCreated) else ""
                found.append(
                    SavedGame(game_id, name, stream[0].recorded_at, stream[-1].recorded_at)
                )
        return sorted(found, key=lambda g: g.played_at, reverse=True)

    def delete(self, game_id: str) -> bool:
        return bool(self._streams.pop(game_id, None))


SCHEMA = """
CREATE TABLE IF NOT EXISTS events (
    game_id     TEXT        NOT NULL,
    seq         INTEGER     NOT NULL CHECK (seq >= 1),
    type        TEXT        NOT NULL,
    payload     JSONB       NOT NULL,
    recorded_at TIMESTAMPTZ NOT NULL,
    PRIMARY KEY (game_id, seq)
);
"""


class PostgresEventStore:
    def __init__(self, database_url: str) -> None:
        self._url = database_url

    def migrate(self) -> None:
        with psycopg.connect(self._url) as conn:
            conn.execute(SCHEMA)

    def append(self, game_id: str, expected_version: int, events: list[Event]) -> list[StoredEvent]:
        stored = [
            StoredEvent(game_id=game_id, seq=expected_version + i + 1, event=e)
            for i, e in enumerate(events)
        ]
        try:
            with psycopg.connect(self._url) as conn, conn.transaction():
                current = conn.execute(
                    "SELECT COALESCE(MAX(seq), 0) FROM events WHERE game_id = %s", (game_id,)
                ).fetchone()
                if current is None or current[0] != expected_version:
                    found = None if current is None else current[0]
                    raise ConcurrencyError(f"Version attendue {expected_version}, actuelle {found}")
                with conn.cursor() as cur:
                    cur.executemany(
                        "INSERT INTO events (game_id, seq, type, payload, recorded_at)"
                        " VALUES (%(game_id)s, %(seq)s, %(type)s, %(payload)s, %(recorded_at)s)",
                        [{**s.to_row(), "payload": Jsonb(s.to_row()["payload"])} for s in stored],
                    )
        except psycopg.errors.UniqueViolation as exc:
            # Deux écritures simultanées ont lu la même version : la clé primaire tranche.
            raise ConcurrencyError(str(exc)) from exc
        return stored

    def load(self, game_id: str) -> list[StoredEvent]:
        with psycopg.connect(self._url) as conn:
            rows = conn.execute(
                "SELECT seq, type, payload, recorded_at FROM events"
                " WHERE game_id = %s ORDER BY seq",
                (game_id,),
            ).fetchall()
        return [StoredEvent.from_row(game_id, seq, t, p, at) for seq, t, p, at in rows]

    def games(self) -> list[SavedGame]:
        with psycopg.connect(self._url) as conn:
            rows = conn.execute(
                "SELECT game_id, COALESCE(MAX(payload->>'name') FILTER (WHERE seq = 1), ''),"
                " MIN(recorded_at), MAX(recorded_at) AS played_at"
                " FROM events GROUP BY game_id ORDER BY played_at DESC"
            ).fetchall()
        return [SavedGame(*row) for row in rows]

    def delete(self, game_id: str) -> bool:
        with psycopg.connect(self._url) as conn:
            return conn.execute("DELETE FROM events WHERE game_id = %s", (game_id,)).rowcount > 0
