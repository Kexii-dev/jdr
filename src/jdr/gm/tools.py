"""Les outils du MJ IA.

Le modèle ne touche jamais l'état directement : il demande, le moteur de
règles valide et décide. Les outils communs (récit, scènes, mémoire, dés)
sont ici ; ceux des règles (jets, objets, combat) viennent du système de la
partie. Chaque outil lève `CommandError` si la demande est impossible ;
l'erreur revient au modèle, qui corrige.
"""

import json
from functools import cache
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from jdr.core.events import Event
from jdr.core.game import CommandError, GameService, Roller
from jdr.core.state import GameState
from jdr.gm.events import AdventureEnded, Narrated, NoteAdded, SceneEnded, SceneStarted
from jdr.gm.scenes import Adventure, Scene, prompt_text
from jdr.rules import trade
from jdr.rules.system import (
    GmContext,
    GmHandler,
    MonsterTurn,
    RuleSystem,
    obj_schema,
    rules_for,
    tool_definitions,
)

MAX_TEXT = 3000


class _Input(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class NarrateInput(_Input):
    text: str = Field(min_length=1, max_length=MAX_TEXT)


class WhisperInput(_Input):
    character_id: str
    text: str = Field(min_length=1, max_length=MAX_TEXT)


class RollInput(_Input):
    expression: str = Field(max_length=40)
    reason: str = Field(max_length=200)


class SceneInput(_Input):
    scene_id: str
    summary: str = Field(min_length=1, max_length=MAX_TEXT)


class NoteInput(_Input):
    text: str = Field(min_length=1, max_length=500)


class EndInput(_Input):
    summary: str = Field(min_length=1, max_length=MAX_TEXT)
    epilogue: str = Field(min_length=1, max_length=MAX_TEXT)


class MoneyInput(_Input):
    character_id: str
    amount: int = Field(ge=-1_000_000, le=1_000_000)
    reason: str = Field(max_length=200)


class ShopInput(_Input):
    name: str = Field(min_length=1, max_length=80)
    items: list[str] = Field(min_length=1, max_length=30)
    markup: int = Field(ge=50, le=300)


class RobInput(_Input):
    character_id: str
    keep: list[str] = Field(default_factory=list, max_length=30)
    reason: str = Field(max_length=200)


class NoInput(_Input):
    pass


SCHEMAS: dict[str, dict[str, Any]] = {
    "narrate": obj_schema({"text": {"type": "string"}}),
    "whisper": obj_schema({"character_id": {"type": "string"}, "text": {"type": "string"}}),
    "roll_dice": obj_schema({"expression": {"type": "string"}, "reason": {"type": "string"}}),
    "change_scene": obj_schema({"scene_id": {"type": "string"}, "summary": {"type": "string"}}),
    "remember": obj_schema({"text": {"type": "string"}}),
    "end_adventure": obj_schema({"summary": {"type": "string"}, "epilogue": {"type": "string"}}),
    "give_money": obj_schema(
        {
            "character_id": {"type": "string"},
            "amount": {"type": "integer"},
            "reason": {"type": "string"},
        }
    ),
    "open_shop": obj_schema(
        {
            "name": {"type": "string"},
            "items": {"type": "array", "items": {"type": "string"}},
            "markup": {"type": "integer"},
        }
    ),
    "close_shop": obj_schema({}),
    "rob": obj_schema(
        {
            "character_id": {"type": "string"},
            "keep": {"type": "array", "items": {"type": "string"}},
            "reason": {"type": "string"},
        }
    ),
}


@cache
def common_tool_definitions(locale: str = "fr") -> list[dict[str, Any]]:
    return tool_definitions(SCHEMAS, json.loads(prompt_text("tools.json", locale)))


def all_tool_definitions(system: RuleSystem, locale: str = "fr") -> list[dict[str, Any]]:
    """Outils envoyés à l'API : communs puis ceux du système, dans un ordre stable."""
    return [*common_tool_definitions(locale), *system.gm_tool_definitions(locale)]


class ToolBox:
    """Exécute les appels d'outils du MJ sur une partie. Chaque appel est une commande."""

    def __init__(
        self,
        service: GameService,
        game_id: str,
        adventure: Adventure | None,
        scene: Scene | None,
        monster_ai: MonsterTurn | None = None,
    ) -> None:
        self.service = service
        self.game_id = game_id
        self.adventure = adventure
        self.scene = scene
        self.monster_ai = monster_ai
        self.system = rules_for(service.load(game_id))
        self.common: dict[str, GmHandler] = {
            "narrate": (NarrateInput, self.narrate),
            "whisper": (WhisperInput, self.whisper),
            "roll_dice": (RollInput, self.roll_dice),
            "change_scene": (SceneInput, self.change_scene),
            "remember": (NoteInput, self.remember),
            "end_adventure": (EndInput, self.end_adventure),
            "give_money": (MoneyInput, self.give_money),
            "open_shop": (ShopInput, self.open_shop),
            "close_shop": (NoInput, self.close_shop),
            "rob": (RobInput, self.rob),
        }

    def _handlers(self) -> dict[str, GmHandler]:
        # Recréés à chaque appel : la scène change avec `change_scene`.
        ctx = GmContext(self.service, self.game_id, self.scene, self.monster_ai)
        return {**self.common, **self.system.gm_tools(ctx)}

    def run(self, name: str, raw: Any) -> tuple[str, bool]:
        """Exécute un appel ; renvoie (texte pour le modèle, est-ce une erreur)."""
        handler = self._handlers().get(name)
        if handler is None:
            return f"Outil inconnu : {name}.", True
        model, run = handler
        try:
            args = model.model_validate(raw)
            return run(args), False
        except ValidationError as exc:
            problems = "; ".join(
                f"{'.'.join(str(p) for p in e['loc'])}: {e['msg']}" for e in exc.errors()
            )
            return f"Paramètres invalides : {problems}", True
        except CommandError as exc:
            return f"Refusé par le moteur de règles : {exc}", True

    # --- Argent et boutiques ------------------------------------------------

    def give_money(self, args: MoneyInput) -> str:
        purse = trade.give_money(
            self.service, self.game_id, args.character_id, args.amount, args.reason
        )
        return f"Bourse de {args.character_id} : {self.system.money_label(purse)}."

    def open_shop(self, args: ShopInput) -> str:
        shop = trade.open_shop(self.service, self.game_id, args.name, args.items, args.markup)
        stock = ", ".join(f"{i.item_id} {self.system.money_label(i.price)}" for i in shop.items)
        return f"Boutique ouverte sur les téléphones : {stock}. Ferme-la avec close_shop."

    def close_shop(self, _: NoInput) -> str:
        trade.close_shop(self.service, self.game_id)
        return "Boutique fermée."

    def rob(self, args: RobInput) -> str:
        money, items = trade.rob(
            self.service, self.game_id, args.character_id, args.keep, args.reason
        )
        lost = ", ".join(items) or "aucun objet"
        return f"{args.character_id} perd {self.system.money_label(money)} et : {lost}."

    # --- Récit -------------------------------------------------------------

    def _emit(self, *events: Event) -> GameState:
        return self.service.execute(self.game_id, lambda _s, _r: list(events))

    def narrate(self, args: NarrateInput) -> str:
        self._emit(Narrated(text=args.text.strip()))
        return "Affiché à la table."

    def whisper(self, args: WhisperInput) -> str:
        c = self.system.character(self.service.load(self.game_id), args.character_id)
        if c.player_id is None:
            raise CommandError(f"Aucun joueur ne contrôle {c.name} pour l'instant.")
        self._emit(Narrated(text=args.text.strip(), audience=[c.player_id]))
        return f"Chuchoté au joueur de {c.name}."

    def roll_dice(self, args: RollInput) -> str:
        rolled: list[str] = []

        def decide(_: GameState, roller: Roller) -> list[Event]:
            r = roller.roll("mj", args.expression, reason=args.reason)
            rolled.append(f"{r.expression} : {r.rolls} {r.modifier:+d} = {r.total}")
            return []

        self.service.execute(self.game_id, decide)
        return rolled[0]

    # --- Aventure et mémoire ----------------------------------------------------

    def _no_fight(self) -> None:
        if self.system.in_combat(self.service.load(self.game_id)):
            raise CommandError("Un combat est en cours : finis-le avant de changer de scène.")

    def change_scene(self, args: SceneInput) -> str:
        if self.adventure is None or self.scene is None:
            raise CommandError("Aucune aventure en cours.")
        if args.scene_id not in self.scene.next:
            options = ", ".join(self.scene.next) or "aucune (c'est la fin : end_adventure)"
            raise CommandError(f"Scène impossible depuis ici. Scènes suivantes : {options}.")
        self._no_fight()
        nxt = self.adventure.scene(args.scene_id)
        assert nxt is not None
        self._emit(
            SceneEnded(scene_id=self.scene.scene_id, summary=args.summary.strip()),
            SceneStarted(scene_id=nxt.scene_id, adventure_id=self.adventure.adventure_id),
        )
        self.scene = nxt
        brief = self.adventure.brief(nxt)
        maps = "\n".join(f"- `{m.map_id}` : {m.description}" for m in nxt.maps)
        return f"Nouvelle scène : {nxt.title}.\n\n{brief}\n\n## Cartes de combat\n{maps}"

    def remember(self, args: NoteInput) -> str:
        self._emit(NoteAdded(text=args.text.strip()))
        return "Noté dans la mémoire de campagne."

    def end_adventure(self, args: EndInput) -> str:
        if self.adventure is None or self.scene is None:
            raise CommandError("Aucune aventure en cours.")
        if not self.scene.ending:
            raise CommandError("Cette scène n'est pas une fin d'aventure.")
        self._no_fight()
        self._emit(
            SceneEnded(scene_id=self.scene.scene_id, summary=args.summary.strip()),
            Narrated(text=args.epilogue.strip()),
            AdventureEnded(
                adventure_id=self.adventure.adventure_id, epilogue=args.epilogue.strip()
            ),
        )
        return "Aventure terminée. L'épilogue est affiché ; termine ton tour."
