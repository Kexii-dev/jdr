"""Connexions WebSocket d'un salon et diffusion des vues après chaque changement."""

import asyncio
from dataclasses import dataclass, field
from typing import Any, Literal

from fastapi import WebSocket

from jdr.core.game import GameService
from jdr.core.state import GameState
from jdr.rules.dnd5e.combat.narration import narrate
from jdr.rules.dnd5e.combat.reducers import encounter
from jdr.rules.dnd5e.state import system_state
from jdr.rules.dnd5e.views import player_view, tv_view


@dataclass(eq=False)
class Client:
    ws: WebSocket
    role: Literal["tv", "player"]
    player_id: str | None = None


@dataclass
class Hub:
    rooms: dict[str, set[Client]] = field(default_factory=dict)
    lock: asyncio.Lock = field(default_factory=asyncio.Lock)

    def add(self, game_id: str, client: Client) -> None:
        self.rooms.setdefault(game_id, set()).add(client)

    def remove(self, game_id: str, client: Client) -> None:
        self.rooms.get(game_id, set()).discard(client)

    async def broadcast(self, service: GameService, game_id: str) -> None:
        state = service.load(game_id)
        log = journal(service, state)
        for client in list(self.rooms.get(game_id, ())):
            try:
                await client.ws.send_json(view_for(client, state, log))
            except Exception:  # connexion fermée entre-temps
                self.remove(game_id, client)


def view_for(client: Client, state: GameState, log: list[str]) -> dict[str, Any]:
    if client.role == "tv":
        return {"type": "tv", "view": tv_view(state, log)}
    assert client.player_id is not None
    return {"type": "player", "view": player_view(state, client.player_id)}


def journal(service: GameService, state: GameState) -> list[str]:
    """Narration de la dernière rencontre, pour la TV."""
    if system_state(state).encounter is None:
        return []
    enc = encounter(state)
    lines: list[str] = []
    started = False
    for stored in service.store.load(state.game_id):
        if stored.event.type == "dnd5e.encounter_started":
            lines, started = [], True
        if started and (line := narrate(enc, stored.event)):
            lines.append(line.strip())
    return lines
