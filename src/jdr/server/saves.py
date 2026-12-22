"""Parties enregistrées : ce que l'accueil en montre pour les reprendre ou les supprimer."""

import logging
from datetime import datetime
from typing import Literal

from pydantic import BaseModel

from jdr.core.game import GameService
from jdr.core.state import replay
from jdr.core.store import SavedGame
from jdr.ext import extensions
from jdr.gm.story import build_story
from jdr.rules.system import rules_for

log = logging.getLogger(__name__)

Status = Literal["lobby", "playing", "over", "unreadable"]


class SaveView(BaseModel):
    code: str
    name: str
    status: Status
    started_at: datetime
    played_at: datetime
    system: str = ""
    extensions: list[str] = []
    adventure: str | None = None
    scene: str | None = None
    players: list[str] = []
    characters: list[str] = []


def _describe(service: GameService, save: SavedGame) -> SaveView:
    events = [s.event for s in service.store.load(save.game_id)]
    state = replay(save.game_id, events)
    system = rules_for(state)
    story = build_story(state, events)
    titles = extensions()
    status: Status = "lobby"
    if story.over:
        status = "over"
    elif story.scene_id is not None or system.in_combat(state):
        status = "playing"
    return SaveView(
        code=save.game_id,
        name=state.name,
        status=status,
        started_at=save.started_at,
        played_at=save.played_at,
        system=system.title,
        extensions=[titles[e].title for e in state.extensions if e in titles],
        adventure=story.adventure.title if story.adventure else None,
        scene=story.scene.title if story.scene else None,
        players=[p.name for p in state.players.values()],
        # Les prétirés que personne n'a pris ne font pas partie du groupe.
        characters=[c.name for c in system.characters(state) if c.player_id is not None],
    )


def list_saves(service: GameService) -> list[SaveView]:
    """Toutes les parties, la dernière jouée d'abord.

    Une partie illisible (journal d'une autre version du jeu) reste dans la liste,
    pour qu'on puisse au moins la supprimer.
    """
    views = []
    for save in service.store.games():
        try:
            views.append(_describe(service, save))
        except Exception:
            log.warning("Partie %s illisible", save.game_id, exc_info=True)
            views.append(
                SaveView(
                    code=save.game_id,
                    name=save.name or save.game_id,
                    status="unreadable",
                    started_at=save.started_at,
                    played_at=save.played_at,
                )
            )
    return views
