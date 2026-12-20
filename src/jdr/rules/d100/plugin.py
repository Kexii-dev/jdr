"""Le système d100, branché sur le salon et le MJ IA."""

import json
from functools import cache
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from jdr.core.events import Event
from jdr.core.game import CommandError, GameService
from jdr.core.state import GameState
from jdr.rules.d100.commands import D100
from jdr.rules.d100.data import catalog
from jdr.rules.d100.events import ItemGiven, ItemRemoved, TestMade
from jdr.rules.d100.pregens import create_pregens
from jdr.rules.d100.rules import DIFFICULTIES, Difficulty
from jdr.rules.d100.state import system_state
from jdr.rules.d100.views import label, player_view, tv_view
from jdr.rules.system import (
    NULLABLE_STR,
    CharacterRef,
    GmContext,
    GmHandler,
    MonsterTurn,
    RuleSystem,
    StoryKind,
    obj_schema,
    package_text,
    register_rules,
    tool_definitions,
)

PACKAGE = "jdr.rules.d100"


class _Input(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class ItemInput(_Input):
    character_id: str
    item_id: str
    quantity: int = Field(ge=1, le=999)


class SearchInput(_Input):
    query: str = Field(min_length=1, max_length=60)


class TestInput(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")
    __test__ = False  # pas un test pytest

    character_id: str
    skill: str | None
    characteristic: str | None
    difficulty: Difficulty


_ITEM = obj_schema(
    {
        "character_id": {"type": "string"},
        "item_id": {"type": "string"},
        "quantity": {"type": "integer"},
    }
)
SCHEMAS: dict[str, dict[str, Any]] = {
    "skill_test": obj_schema(
        {
            "character_id": {"type": "string"},
            "skill": NULLABLE_STR,
            "characteristic": NULLABLE_STR,
            "difficulty": {"type": "string", "enum": list(DIFFICULTIES)},
        }
    ),
    "give_item": _ITEM,
    "remove_item": _ITEM,
    "search_items": obj_schema({"query": {"type": "string"}}),
}


def describe_test(e: TestMade) -> str:
    """Résultat d'un test pour le MJ : dé, cible, issue, marge, double."""
    verdict = "RÉUSSITE" if e.success else "ÉCHEC"
    text = f"d100 = {e.roll} contre {e.target} : {verdict}, marge {e.margin:+d}"
    if e.double:
        text += " (double : coup de chance)" if e.success else " (double : fiasco)"
    return text


def test_line(name: str, e: TestMade) -> str:
    what = label("skills", e.skill) if e.skill else label("characteristics", e.characteristic)
    text = f"{name} — {what} : {e.roll} pour {e.target}, "
    text += "réussite" if e.success else "échec"
    if e.margin:
        text += f" (marge {e.margin:+d})"
    if e.double:
        text += ", coup de chance !" if e.success else ", fiasco !"
    return text


class D100System(RuleSystem):
    system_id = "d100"
    title = "Système d100 (grimdark)"

    def characters(self, state: GameState) -> list[CharacterRef]:
        return [
            CharacterRef(c.character_id, c.name, c.player_id, c.alive)
            for c in system_state(state).characters.values()
        ]

    def in_combat(self, state: GameState) -> bool:
        return False

    def tv_view(self, state: GameState, log: list[str]) -> dict[str, Any]:
        return tv_view(state, log)

    def player_view(self, state: GameState, player_id: str) -> dict[str, Any]:
        return player_view(state, player_id)

    def battle_log(self, service: GameService, state: GameState) -> list[str]:
        return []

    def story_line(
        self, state: GameState, event: Event, in_scene: bool
    ) -> tuple[StoryKind, str] | None:
        def name(cid: str) -> str:
            c = system_state(state).characters.get(cid)
            return c.name if c else cid

        match event:
            case TestMade():
                return "roll", test_line(name(event.character_id), event)
            case ItemGiven() if in_scene:
                qty = f" x{event.quantity}" if event.quantity > 1 else ""
                item = label("items", event.item_id)
                return "info", f"{name(event.character_id)} reçoit : {item}{qty}"
            case ItemRemoved() if in_scene:
                return "info", f"{name(event.character_id)} perd : {label('items', event.item_id)}"
        return None

    def create_pregens(self, service: GameService, game_id: str) -> None:
        create_pregens(D100(service), game_id)

    def claim(self, service: GameService, game_id: str, character_id: str, player_id: str) -> None:
        D100(service).claim(game_id, character_id, player_id)

    def player_action(
        self,
        service: GameService,
        game_id: str,
        character_id: str,
        msg: dict[str, Any],
        monster_ai: MonsterTurn | None,
    ) -> None:
        raise CommandError("Action inconnue.")

    def gm_rules(self, locale: str) -> str:
        return package_text(PACKAGE, "rules.md", locale)

    def gm_state(self, state: GameState) -> list[str]:
        sys = system_state(state)
        parts: list[str] = []
        for c in sys.characters.values():
            player = state.players.get(c.player_id or "")
            chars = ", ".join(f"{k} {v}" for k, v in c.characteristics.items())
            skills = ", ".join(f"{s} {c.skill_value(s)}" for s in sorted(c.skills))
            items = ", ".join(
                f"{label('items', i.item_id)} [{i.item_id}]"
                + (f" x{i.quantity}" if i.quantity > 1 else "")
                + (" (équipé)" if i.equipped else "")
                for i in c.inventory.values()
            )
            parts.append(
                f"- `{c.character_id}` : {c.name}, {label('origins', c.origin)} "
                f"{label('vocations', c.vocation)} ; "
                f"joueur : {player.name if player else 'aucun'} ; "
                f"blessures {c.wounds}/{c.wounds_max}, sursis {c.reprieve} ; "
                f"caractéristiques : {chars} ; compétences : {skills or 'aucune'} ; "
                f"inventaire : {items or 'vide'}"
            )
        if not sys.characters:
            parts.append("Aucun personnage.")
        return parts

    def gm_tool_definitions(self, locale: str) -> list[dict[str, Any]]:
        return _definitions(locale)

    def gm_tools(self, ctx: GmContext) -> dict[str, GmHandler]:
        rules = D100(ctx.service)

        def skill_test(args: TestInput) -> str:
            if args.skill is None and args.characteristic is None:
                raise CommandError("Donne une compétence ou une caractéristique.")
            made = rules.test(
                ctx.game_id,
                args.character_id,
                skill=args.skill,
                characteristic=args.characteristic,
                difficulty=args.difficulty,
            )
            return describe_test(made)

        def give_item(args: ItemInput) -> str:
            rules.give_item(ctx.game_id, args.character_id, args.item_id, args.quantity)
            return "Objet donné."

        def remove_item(args: ItemInput) -> str:
            rules.remove_item(ctx.game_id, args.character_id, args.item_id, args.quantity)
            return "Objet retiré."

        def search_items(args: SearchInput) -> str:
            q = args.query.lower()
            data = catalog()
            ids = [*data.weapons, *data.armor, *data.gear]
            found = [
                f"{i} ({label('items', i)})"
                for i in ids
                if q in i or q in label("items", i).lower()
            ]
            return "\n".join(found) or f"Aucun résultat. Objets connus : {', '.join(ids)}."

        return {
            "skill_test": (TestInput, skill_test),
            "give_item": (ItemInput, give_item),
            "remove_item": (ItemInput, remove_item),
            "search_items": (SearchInput, search_items),
        }


@cache
def _definitions(locale: str) -> list[dict[str, Any]]:
    texts = json.loads(package_text(PACKAGE, "tools.json", locale))
    return tool_definitions(SCHEMAS, texts)


register_rules(D100System())
