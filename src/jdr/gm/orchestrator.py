"""Le MJ IA : une boucle d'appels d'outils avec Claude, sans mémoire propre.

À chaque tour, le modèle reçoit un prompt en couches :
1. les consignes fixes du MJ (`prompts/<langue>/system.md`) ;
2. la trame de la scène en cours (stable pendant toute la scène, mise en cache) ;
3. l'état de la partie et le récit récent, relus dans le journal d'événements ;
4. ce qui déclenche le tour (début de partie, paroles des joueurs, fin de combat).

Il répond par des appels d'outils que le moteur de règles valide un par un.
"""

import json
import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from functools import partial
from typing import Any, Literal, TypeVar

from jdr.core.game import GameService
from jdr.core.state import GameState
from jdr.gm.events import GmTurnEnded, Narrated
from jdr.gm.scenes import Adventure, Scene, prompt_text
from jdr.gm.story import Story, build_story
from jdr.gm.tools import ToolBox, tool_definitions
from jdr.i18n import t
from jdr.rules.dnd5e.combat.ai import monster_turn
from jdr.rules.dnd5e.combat.engine import MonsterTurn
from jdr.rules.dnd5e.data import label
from jdr.rules.dnd5e.state import system_state

log = logging.getLogger(__name__)

Trigger = Literal["start", "players", "encounter_over"]
T = TypeVar("T")
Runner = Callable[[Callable[[], T]], Awaitable[T]]
FALLBACK_BETA = "server-side-fallback-2026-07-01"


# `client.beta.messages.create` d'un client Anthropic asynchrone (ou un faux, en test).
CreateMessage = Callable[..., Awaitable[Any]]


@dataclass(frozen=True)
class GmConfig:
    model: str = "claude-opus-5-5"
    effort: str = "medium"
    max_tokens: int = 8000
    max_steps: int = 12
    fallbacks: bool = True
    locale: str = "fr"
    story_lines: int = 40


def _block(b: Any, key: str) -> Any:
    return b[key] if isinstance(b, dict) else getattr(b, key, None)


class GameMaster:
    def __init__(
        self,
        create: CreateMessage,
        config: GmConfig | None = None,
        monster_ai: MonsterTurn = monster_turn,
    ) -> None:
        self.create = create
        self.config = config or GmConfig()
        self.monster_ai = monster_ai

    # --- Prompt --------------------------------------------------------------

    def system_blocks(
        self, adventure: Adventure | None, scene: Scene | None
    ) -> list[dict[str, Any]]:
        """Du plus stable au moins stable : consignes, univers et aventure, scène."""
        locale = self.config.locale
        blocks: list[dict[str, Any]] = [{"type": "text", "text": prompt_text("system.md", locale)}]
        if adventure is not None:
            scenes = "\n".join(f"- `{s.scene_id}` : {s.title}" for s in adventure.scenes)
            text = (
                f"{adventure.lore(locale)}\n\n# Aventure : {adventure.title}\n"
                f"{adventure.pitch}\n\nScènes prévues :\n{scenes}\n"
            )
            blocks.append({"type": "text", "text": text, "cache_control": {"type": "ephemeral"}})
        if adventure is not None and scene is not None:
            maps = "\n".join(f"- `{m.map_id}` : {m.description}" for m in scene.maps)
            following = ", ".join(f"`{n}`" for n in scene.next) or "aucune, c'est la fin"
            text = (
                f"{adventure.brief(scene, locale)}\n\n## Cartes de combat\n{maps or 'aucune'}\n"
                f"\n## Scènes suivantes\n{following}\n"
            )
            blocks.append({"type": "text", "text": text})
        blocks[-1]["cache_control"] = {"type": "ephemeral"}
        return blocks

    def turn_prompt(self, state: GameState, story: Story, trigger: Trigger) -> str:
        sys = system_state(state)
        parts = ["# État de la partie"]
        for c in sys.characters.values():
            player = state.players.get(c.player_id or "")
            items = ", ".join(
                f"{label('items', i.item_id)} [{i.item_id}]" + (" (équipé)" if i.equipped else "")
                for i in c.inventory.values()
            )
            skills = ", ".join(f"{s} {c.skill_bonus(s):+d}" for s in sorted(c.skills))
            parts.append(
                f"- `{c.character_id}` : {c.name}, {label('species', c.species_id)} "
                f"{label('classes', c.class_id)} niv. {c.level} ; "
                f"joueur : {player.name if player else 'aucun'} ; "
                f"PV {c.hp}/{c.hp_max}, CA {c.armor_class} ; compétences : {skills} ; "
                f"inventaire : {items or 'vide'}"
            )
        if not sys.characters:
            parts.append("Aucun personnage.")
        enc = sys.encounter
        if enc is None:
            parts.append("Pas de combat.")
        elif enc.over:
            parts.append(f"Dernier combat terminé, vainqueur : {enc.winner}.")
            down = [c.name for c in enc.combatants.values() if c.down]
            if down:
                parts.append(f"Hors de combat : {', '.join(down)}.")
        else:
            parts.append(f"Combat en cours, round {enc.round}, au tour de {enc.active.name}.")

        if story.summaries or story.notes:
            parts.append("\n# Mémoire de campagne")
            for summary in story.summaries:
                parts.append(f"- Scène « {summary.title} » : {summary.summary}")
            for note in story.notes:
                parts.append(f"- À retenir : {note}")
        if story.over:
            parts.append(
                "\nL'aventure est terminée. Réponds brièvement aux joueurs, sans relancer."
            )

        parts.append("\n# Récit de la scène en cours (du plus ancien au plus récent)")
        for e in story.current_scene()[-self.config.story_lines :]:
            who = {
                "gm": "MJ",
                "whisper": "MJ, en privé",
                "player": e.who or "joueur",
                "roll": "jet",
                "info": "moteur",
                "scene": "scène",
            }[e.kind]
            parts.append(f"[{who}] {e.text}")
        if not story.current_scene():
            parts.append("(rien encore)")

        parts.append("\n# À toi")
        parts.append(json.loads(prompt_text("triggers.json", self.config.locale))[trigger])
        for spoke in story.pending:
            player = state.players.get(spoke.player_id)
            char = sys.characters.get(spoke.character_id or "")
            parts.append(
                f'<joueur nom="{player.name if player else spoke.player_id}" '
                f'personnage="{char.name if char else ""}">{spoke.text}</joueur>'
            )
        return "\n".join(parts)

    # --- Boucle --------------------------------------------------------------

    async def _create(self, **params: Any) -> Any:
        extra: dict[str, Any] = {}
        if self.config.fallbacks:
            # Si une réponse est refusée par les filtres de sécurité, l'API la rejoue
            # sur un autre modèle dans le même appel.
            extra = {"betas": [FALLBACK_BETA], "fallbacks": "default"}
        return await self.create(
            model=self.config.model,
            max_tokens=self.config.max_tokens,
            thinking={"type": "adaptive"},
            output_config={"effort": self.config.effort},
            tools=tool_definitions(self.config.locale),
            **extra,
            **params,
        )

    async def play(
        self,
        service: GameService,
        game_id: str,
        trigger: Trigger,
        run: Runner[Any],
        on_change: Callable[[], Awaitable[None]],
    ) -> None:
        """Joue un tour de MJ. `run` exécute une commande (sous le verrou du salon)."""
        state = await run(lambda: service.load(game_id))
        events = await run(lambda: [s.event for s in service.store.load(game_id)])
        story = build_story(state, events)
        adventure, scene = story.adventure, story.scene
        toolbox = ToolBox(service, game_id, adventure, scene, self.monster_ai)
        system = self.system_blocks(adventure, scene)
        messages: list[dict[str, Any]] = [
            {"role": "user", "content": self.turn_prompt(state, story, trigger)}
        ]
        spoke = False
        try:
            for _ in range(self.config.max_steps):
                response = await self._create(system=system, messages=messages)
                stop = _block(response, "stop_reason")
                content = list(_block(response, "content") or [])
                if stop == "refusal":
                    await self._system_note(run, service, game_id, t("gm.refusal"))
                    spoke = True
                    break
                messages.append({"role": "assistant", "content": content})
                calls = [b for b in content if _block(b, "type") == "tool_use"]
                if stop == "max_tokens" or not calls:
                    break
                results = []
                for call in calls:
                    name, raw = _block(call, "name"), _block(call, "input")
                    text, is_error = await run(partial(toolbox.run, str(name), raw))
                    if not is_error and name in ("narrate", "whisper"):
                        spoke = True
                    results.append(
                        {
                            "type": "tool_result",
                            "tool_use_id": _block(call, "id"),
                            "content": text,
                            "is_error": is_error,
                        }
                    )
                    await on_change()
                messages.append({"role": "user", "content": results})
            if not spoke:
                # Le modèle a parlé hors des outils : on montre quand même son texte.
                last = messages[-1]["content"] if messages[-1]["role"] == "assistant" else []
                text = "\n".join(
                    _block(b, "text") for b in last if _block(b, "type") == "text"
                ).strip()
                if text:
                    await run(
                        lambda: service.execute(game_id, lambda _s, _r: [Narrated(text=text)])
                    )
        except Exception as exc:  # API injoignable, identifiants manquants…
            log.exception("Tour du MJ IA interrompu")
            reason = type(exc).__name__
            await self._system_note(run, service, game_id, t("gm.unavailable", reason=reason))
        finally:
            await run(lambda: service.execute(game_id, lambda _s, _r: [GmTurnEnded()]))
            await on_change()

    async def _system_note(
        self, run: Runner[Any], service: GameService, game_id: str, text: str
    ) -> None:
        event = Narrated(text=text, kind="system")
        await run(lambda: service.execute(game_id, lambda _s, _r: [event]))
