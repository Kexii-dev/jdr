"""Tactique des monstres choisie par Claude, validée par le moteur.

Le modèle propose une cible, une case et une attaque. Le moteur vérifie le
plan en entier avant de jouer quoi que ce soit ; s'il est impossible (ou si
l'API ne répond pas), le monstre joue avec l'IA à règles simples.
"""

import logging
from collections.abc import Callable
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, ValidationError

from jdr.core.draft import Draft
from jdr.gm.scenes import prompt_text
from jdr.gm.usage import CostMeter, Usage
from jdr.rules.dnd5e.combat.ai import monster_turn
from jdr.rules.dnd5e.combat.engine import (
    MonsterTurn,
    find_path,
    in_reach,
    move,
    profiles,
    resolve_attack,
)
from jdr.rules.dnd5e.combat.events import ActionTaken
from jdr.rules.dnd5e.combat.model import FEET_PER_CELL, Encounter, distance
from jdr.rules.dnd5e.combat.reducers import encounter
from jdr.rules.dnd5e.data import srd

log = logging.getLogger(__name__)


class Tactic(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    target_id: str
    move_to: list[int] | None
    attack: Literal["melee", "ranged", "none"]


Chooser = Callable[[Encounter, str], Tactic | None]


TACTIC_TOOL: dict[str, Any] = {
    "name": "choose_tactic",
    "description": "Décide du tour du monstre : cible, case d'arrivée et attaque.",
    "strict": True,
    "input_schema": {
        "type": "object",
        "properties": {
            "target_id": {"type": "string", "description": "Identifiant de l'ennemi visé."},
            "move_to": {
                "type": ["array", "null"],
                "items": {"type": "integer"},
                "description": "Case [x, y] où finir le déplacement, ou null pour rester.",
            },
            "attack": {
                "type": "string",
                "enum": ["melee", "ranged", "none"],
                "description": "Attaque au contact, à distance, ou aucune.",
            },
        },
        "required": ["target_id", "move_to", "attack"],
        "additionalProperties": False,
    },
}


def describe(enc: Encounter, monster_id: str) -> str:
    """La situation, lisible par le modèle : carte en texte et liste des combattants."""
    me = enc.combatants[monster_id]
    data = srd().monsters.get(me.ref)
    lines = [
        f"Carte {enc.width}x{enc.height} (x de 0 à {enc.width - 1}, y de 0 à {enc.height - 1}) :",
        enc.render(),
        "",
        "Combattants :",
    ]
    for c in enc.combatants.values():
        if c.dead:
            continue
        state = "à terre" if c.down else f"{c.hp}/{c.hp_max} PV"
        lines.append(
            f"- {c.combatant_id} : {c.name} ({'groupe' if c.team == 'party' else 'monstres'}) "
            f"en [{c.pos[0]}, {c.pos[1]}], {state}, CA {c.ac}"
        )
    lines.append("")
    lines.append(
        f"Tu joues {me.name} ({me.combatant_id}), en [{me.pos[0]}, {me.pos[1]}], "
        f"mouvement {me.movement_left} pieds ({me.movement_left // FEET_PER_CELL} cases)."
    )
    if data is not None:
        for a in data.actions:
            if a.attack:
                lines.append(f"Attaque : {a.name} — {a.description[:200]}")
    return "\n".join(lines)


def play_tactic(draft: Draft, monster_id: str, tactic: Tactic) -> bool:
    """Joue le plan s'il est valide en entier ; sinon ne fait rien et renvoie False."""
    enc = encounter(draft.state)
    me = enc.combatants[monster_id]
    target = enc.combatants.get(tactic.target_id)
    if target is None or target.down or target.team == me.team:
        return False
    path: list[tuple[int, int]] = []
    dest = me.pos
    if tactic.move_to is not None:
        if len(tactic.move_to) != 2:
            return False
        dest = (tactic.move_to[0], tactic.move_to[1])
        if dest != me.pos:
            found = find_path(enc, me, lambda cell: cell == dest)
            if not found or len(found) * FEET_PER_CELL > me.movement_left:
                return False
            path = found
    profile = None
    if tactic.attack != "none":
        moved = me.model_copy(update={"pos": dest})
        profile = next(
            (
                p
                for p in profiles(draft, me)
                if p.kind == tactic.attack and in_reach(moved, target, p)
            ),
            None,
        )
        if profile is None:
            return False
    if path:
        move(draft, monster_id, path)
    enc = encounter(draft.state)
    me = enc.combatants[monster_id]
    target = enc.combatants[tactic.target_id]
    ready = profile is not None and not me.down and not enc.over and not target.down
    if ready and profile is not None and distance(me.pos, dest) == 0:
        draft.emit(ActionTaken(combatant_id=monster_id, action="attack"))
        resolve_attack(draft, monster_id, tactic.target_id, profile)
    return True


def llm_monster_ai(choose: Chooser) -> MonsterTurn:
    """IA de monstre qui demande un plan à `choose`, avec repli sur les règles simples."""

    def turn(draft: Draft, monster_id: str) -> None:
        tactic = None
        try:
            tactic = choose(encounter(draft.state), monster_id)
        except Exception:
            log.exception("Tactique IA indisponible, repli sur l'IA à règles")
        if tactic is None or not play_tactic(draft, monster_id, tactic):
            monster_turn(draft, monster_id)

    return turn


# `client.beta.messages.create` d'un client Anthropic synchrone (ou un faux, en test).
SyncCreate = Callable[..., Any]


class ClaudeTactician:
    """Choisit la tactique d'un monstre avec un appel court à Claude."""

    def __init__(
        self,
        create: SyncCreate,
        model: str = "claude-haiku-5-5",
        effort: str = "low",
        fallbacks: bool = True,
        locale: str = "fr",
        meter: CostMeter | None = None,
    ) -> None:
        self.create = create
        self.model = model
        self.effort = effort
        # L'API n'a pas de modèle de repli pour Haiku : un refus y passe à l'IA à règles.
        self.fallbacks = fallbacks and not model.startswith("claude-haiku")
        self.meter = meter or CostMeter()
        self.locale = locale

    def __call__(self, enc: Encounter, monster_id: str) -> Tactic | None:
        extra: dict[str, Any] = {}
        if self.fallbacks:
            extra = {"betas": ["server-side-fallback-2026-07-01"], "fallbacks": "default"}
        response = self.create(
            model=self.model,
            max_tokens=4000,
            thinking={"type": "adaptive"},
            output_config={"effort": self.effort},
            system=[
                {
                    "type": "text",
                    "text": prompt_text("tactics.md", self.locale),
                    "cache_control": {"type": "ephemeral"},
                }
            ],
            tools=[TACTIC_TOOL],
            messages=[{"role": "user", "content": describe(enc, monster_id)}],
            **extra,
        )
        usage = Usage()
        usage.add(response, self.model)
        self.meter.report("Tactique d'un monstre", usage)
        if response.stop_reason not in ("tool_use", "end_turn"):
            return None
        for block in response.content:
            if block.type == "tool_use" and block.name == "choose_tactic":
                try:
                    return Tactic.model_validate(block.input)
                except ValidationError:
                    return None
        return None
