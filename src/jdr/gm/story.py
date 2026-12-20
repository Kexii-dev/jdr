"""Le récit d'une partie, relu dans le journal d'événements.

Sert aux écrans (TV, téléphones) et au MJ IA, qui ne garde aucune mémoire
propre entre deux tours : tout ce qu'il sait vient d'ici et de l'état.
"""

from dataclasses import dataclass, field
from typing import Literal

from jdr.core.events import Event
from jdr.core.state import GameState
from jdr.gm.events import GmTurnEnded, Narrated, PlayerSpoke, SceneStarted
from jdr.rules.dnd5e.combat.events import EncounterEnded, EncounterStarted
from jdr.rules.dnd5e.data import label
from jdr.rules.dnd5e.events import CheckMade, ItemGiven, ItemRemoved
from jdr.rules.dnd5e.state import system_state

EntryKind = Literal["gm", "whisper", "player", "roll", "info"]
KINDS = {"ability": "caractéristique", "skill": "compétence", "save": "sauvegarde"}


@dataclass(frozen=True)
class Entry:
    kind: EntryKind
    text: str
    who: str | None = None
    audience: tuple[str, ...] | None = None

    def visible_to(self, player_id: str | None) -> bool:
        return self.audience is None or (player_id is not None and player_id in self.audience)

    def as_view(self) -> dict[str, str | None]:
        return {"kind": self.kind, "text": self.text, "who": self.who}


@dataclass
class Story:
    entries: list[Entry] = field(default_factory=list)
    scene_id: str | None = None
    pending: list[PlayerSpoke] = field(default_factory=list)

    def visible(self, player_id: str | None, limit: int = 60) -> list[Entry]:
        return [e for e in self.entries if e.visible_to(player_id)][-limit:]


def _name(state: GameState, character_id: str) -> str:
    c = system_state(state).characters.get(character_id)
    return c.name if c else character_id


def check_line(state: GameState, e: CheckMade) -> str:
    what = label("skills", e.skill) if e.skill else label("abilities", e.ability)
    text = f"{_name(state, e.character_id)} — {KINDS[e.kind]} {what} : "
    text += f"{e.natural}{e.bonus:+d} = {e.total}"
    if e.dc is not None:
        text += f" (DD {e.dc}, {'réussite' if e.success else 'échec'})"
    return text


def build_story(state: GameState, events: list[Event]) -> Story:
    story = Story()
    for event in events:
        match event:
            case SceneStarted():
                story.scene_id = event.scene_id
            case PlayerSpoke():
                who = _name(state, event.character_id) if event.character_id else None
                if who is None and event.player_id in state.players:
                    who = state.players[event.player_id].name
                story.entries.append(Entry("player", event.text, who=who))
                story.pending.append(event)
            case Narrated():
                kind: EntryKind = "info" if event.kind == "system" else "gm"
                if event.audience is not None:
                    kind = "whisper"
                audience = tuple(event.audience) if event.audience is not None else None
                story.entries.append(Entry(kind, event.text, audience=audience))
            case GmTurnEnded():
                story.pending = []
            case CheckMade():
                story.entries.append(Entry("roll", check_line(state, event)))
            case ItemGiven() if story.scene_id is not None:
                item = label("items", event.item_id)
                qty = f" x{event.quantity}" if event.quantity > 1 else ""
                text = f"{_name(state, event.character_id)} reçoit : {item}{qty}"
                story.entries.append(Entry("info", text))
            case ItemRemoved() if story.scene_id is not None:
                item = label("items", event.item_id)
                text = f"{_name(state, event.character_id)} perd : {item}"
                story.entries.append(Entry("info", text))
            case EncounterStarted():
                story.entries.append(Entry("info", "Le combat commence !"))
            case EncounterEnded():
                text = (
                    "Victoire du groupe !" if event.winner == "party" else "Le groupe est vaincu."
                )
                story.entries.append(Entry("info", text))
    return story
