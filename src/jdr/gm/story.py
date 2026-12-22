"""Le récit d'une partie, relu dans le journal d'événements.

Sert aux écrans (TV, téléphones) et au MJ IA, qui ne garde aucune mémoire
propre entre deux tours : tout ce qu'il sait vient d'ici et de l'état.
"""

from dataclasses import dataclass, field
from typing import Any, Literal

from jdr.core.events import Event, IdentitySet, MoneyChanged, ShopClosed, ShopOpened
from jdr.core.state import GameState
from jdr.gm.events import (
    AdventureEnded,
    GmTurnEnded,
    Narrated,
    NoteAdded,
    PlayerSpoke,
    SceneEnded,
    SceneStarted,
)
from jdr.gm.scenes import Adventure, Scene, adventures
from jdr.rules.creation import STARTING_PURSE
from jdr.rules.system import RuleSystem, rule_systems

EntryKind = Literal["gm", "whisper", "player", "roll", "info", "scene"]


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


@dataclass(frozen=True)
class SceneSummary:
    scene_id: str
    title: str
    summary: str


@dataclass
class Story:
    entries: list[Entry] = field(default_factory=list)
    adventure_id: str | None = None
    scene_id: str | None = None
    scene_start: int = 0
    pending: list[PlayerSpoke] = field(default_factory=list)
    summaries: list[SceneSummary] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    epilogue: str | None = None

    @property
    def adventure(self) -> Adventure | None:
        return adventures().get(self.adventure_id or "")

    @property
    def scene(self) -> Scene | None:
        adventure = self.adventure
        return adventure.scene(self.scene_id or "") if adventure else None

    @property
    def over(self) -> bool:
        return self.epilogue is not None

    def visible(self, player_id: str | None, limit: int = 60) -> list[Entry]:
        return [e for e in self.entries if e.visible_to(player_id)][-limit:]

    def current_scene(self) -> list[Entry]:
        """Le récit depuis le début de la scène en cours (ce que le MJ relit en détail)."""
        return self.entries[self.scene_start :]

    def journal(self) -> dict[str, Any]:
        """Journal de campagne pour les écrans : scènes jouées, faits notés."""
        adventure, scene = self.adventure, self.scene
        return {
            "adventure": adventure.title if adventure else None,
            "scene": scene.title if scene else None,
            "scenes": [{"title": s.title, "summary": s.summary} for s in self.summaries],
            "notes": list(self.notes),
            "epilogue": self.epilogue,
        }


def _name(system: RuleSystem | None, state: GameState, character_id: str) -> str:
    if system is not None:
        for c in system.characters(state):
            if c.character_id == character_id:
                return c.name
    return character_id


def build_story(state: GameState, events: list[Event]) -> Story:
    story = Story()
    system = rule_systems().get(state.rules_system)
    for event in events:
        match event:
            case SceneStarted():
                story.adventure_id = event.adventure_id
                story.scene_id = event.scene_id
                story.scene_start = len(story.entries)
                scene = story.scene
                title = scene.title if scene else event.scene_id
                story.entries.append(Entry("scene", title))
            case SceneEnded():
                adventure = story.adventure
                ended = adventure.scene(event.scene_id) if adventure else None
                title = ended.title if ended else event.scene_id
                story.summaries.append(SceneSummary(event.scene_id, title, event.summary))
            case NoteAdded():
                story.notes.append(event.text)
            case AdventureEnded():
                story.epilogue = event.epilogue
                story.entries.append(Entry("scene", "Fin de l'aventure"))
            case PlayerSpoke():
                who = _name(system, state, event.character_id) if event.character_id else None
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
            case IdentitySet() if story.scene_id is not None:
                if event.name != event.previous_name:
                    text = f"{event.previous_name} s'appelle désormais {event.name}."
                    story.entries.append(Entry("info", text))
            case MoneyChanged() if event.reason == STARTING_PURSE:
                pass
            case MoneyChanged() if system is not None and story.scene_id is not None:
                who = _name(system, state, event.character_id)
                money = system.money_label(abs(event.amount))
                verb = "gagne" if event.amount > 0 else "dépense"
                story.entries.append(Entry("info", f"{who} {verb} {money}."))
            case ShopOpened():
                story.entries.append(Entry("info", f"Boutique ouverte : {event.shop.name}."))
            case ShopClosed():
                story.entries.append(Entry("info", "La boutique ferme."))
            case _ if system is not None:
                line = system.story_line(state, event, story.scene_id is not None)
                if line is not None:
                    story.entries.append(Entry(line[0], line[1]))
    return story
