"""Connexions WebSocket d'un salon et diffusion des vues après chaque changement."""

import asyncio
from contextlib import suppress
from dataclasses import dataclass, field
from typing import Any, Literal

from fastapi import WebSocket

from jdr.core.game import GameService
from jdr.core.state import GameState
from jdr.gm.story import Story, build_story
from jdr.rules import trade
from jdr.rules.system import rules_for


@dataclass(eq=False)
class Client:
    ws: WebSocket
    role: Literal["tv", "player"]
    player_id: str | None = None


@dataclass
class Hub:
    rooms: dict[str, set[Client]] = field(default_factory=dict)
    lock: asyncio.Lock = field(default_factory=asyncio.Lock)
    gm_enabled: bool = False
    gm_busy: set[str] = field(default_factory=set)

    def add(self, game_id: str, client: Client) -> None:
        self.rooms.setdefault(game_id, set()).add(client)

    def remove(self, game_id: str, client: Client) -> None:
        self.rooms.get(game_id, set()).discard(client)

    async def close(self, game_id: str) -> None:
        """Prévient les écrans que la partie n'existe plus (code 4404) et les déconnecte."""
        for client in self.rooms.pop(game_id, set()):
            with suppress(Exception):  # connexion fermée entre-temps
                await client.ws.close(code=4404)

    async def broadcast(self, service: GameService, game_id: str) -> None:
        state = service.load(game_id)
        if not state.created:  # partie supprimée entre-temps
            return
        events = [s.event for s in service.store.load(game_id)]
        log = journal(service, state)
        story = build_story(state, events)
        tallies = rules_for(state).battle_tallies(state, events)
        rolls = rules_for(state).recent_rolls(state, events)
        busy = game_id in self.gm_busy
        for client in list(self.rooms.get(game_id, ())):
            try:
                view = view_for(client, state, log)
                add_story(view, client, state, story, busy, self.gm_enabled)
                view["view"]["battle_stats"] = tallies.view()
                view["view"]["battle_results"] = tallies.recent()
                view["view"]["rolls"] = rolls
                await client.ws.send_json(view)
            except Exception:  # connexion fermée entre-temps
                self.remove(game_id, client)


def view_for(client: Client, state: GameState, log: list[str]) -> dict[str, Any]:
    system = rules_for(state)
    if client.role == "tv":
        view = {**system.tv_view(state, log), "system": system.system_id}
        return {"type": "tv", "view": {**view, "extensions": list(state.extensions)}}
    assert client.player_id is not None
    view = system.player_view(state, client.player_id)
    for character in view["characters"]:
        character.update(trade.character_trade_view(state, character["id"]))
    view = {**view, "system": system.system_id, "extensions": list(state.extensions)}
    return {"type": "player", "view": view}


def add_story(
    message: dict[str, Any],
    client: Client,
    state: GameState,
    story: Story,
    busy: bool,
    gm_enabled: bool,
) -> None:
    """Ajoute le récit du MJ (public, plus les chuchotements du joueur) à la vue."""
    view = message["view"]
    view["story"] = [e.as_view() for e in story.visible(client.player_id)]
    view["gm"] = {"enabled": gm_enabled, "busy": busy, "scene": story.scene_id}
    view["journal"] = story.journal()
    if client.role == "player":
        in_combat = rules_for(state).in_combat(state)
        # Au salon, avant l'aventure, le MJ n'a encore rien à raconter.
        started = story.scene_id is not None or view.get("encounter") is not None
        view["can_create"] = not in_combat
        view["can_release"] = not in_combat and story.scene_id is None
        view["can_speak"] = gm_enabled and started and bool(view["characters"]) and not in_combat


def journal(service: GameService, state: GameState) -> list[str]:
    """Narration de la dernière rencontre, pour la TV."""
    return rules_for(state).battle_log(service, state)
