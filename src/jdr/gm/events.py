"""Événements du maître du jeu : récit, paroles des joueurs, scène en cours.

Ils ne changent pas l'état des règles : le récit se relit dans le journal.
"""

from typing import Literal

from pydantic import Field

from jdr.core.events import Event, register_event


@register_event("gm.scene_started")
class SceneStarted(Event):
    scene_id: str
    adventure_id: str = "sel-de-brumeval"


@register_event("gm.scene_ended")
class SceneEnded(Event):
    """Fin d'une scène, avec le résumé écrit par le MJ pour la mémoire de campagne."""

    scene_id: str
    summary: str


@register_event("gm.note_added")
class NoteAdded(Event):
    """Un fait à retenir pour la suite de la campagne (PNJ, promesse, indice…)."""

    text: str


@register_event("gm.adventure_ended")
class AdventureEnded(Event):
    adventure_id: str
    epilogue: str


@register_event("gm.player_spoke")
class PlayerSpoke(Event):
    """Ce qu'un joueur dit ou tente, tapé sur son téléphone."""

    player_id: str
    character_id: str | None = None
    text: str


@register_event("gm.narrated")
class Narrated(Event):
    """Texte du MJ : public (TV et téléphones) ou chuchoté à certains joueurs."""

    text: str
    audience: list[str] | None = Field(
        default=None, description="Joueurs qui voient ce texte ; None = tout le monde"
    )
    kind: Literal["story", "system"] = "story"


@register_event("gm.turn_ended")
class GmTurnEnded(Event):
    """Le MJ a fini de répondre : les paroles d'avant ont été traitées."""
