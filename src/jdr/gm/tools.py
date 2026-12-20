"""Les outils du MJ IA.

Le modèle ne touche jamais l'état directement : il demande, le moteur de
règles valide et décide. Chaque outil appelle une commande existante
(`Dnd5e`, `Combat`, `GameService`), qui lève `CommandError` si la demande
est impossible. L'erreur revient au modèle, qui corrige.
"""

import json
from collections.abc import Callable
from functools import cache
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from jdr.core.events import Event
from jdr.core.game import CommandError, GameService, Roller
from jdr.core.state import GameState
from jdr.gm.events import AdventureEnded, Narrated, NoteAdded, SceneEnded, SceneStarted
from jdr.gm.scenes import Adventure, Scene, prompt_text
from jdr.rules.dnd5e.combat import Combat, CombatantSpec
from jdr.rules.dnd5e.combat.ai import monster_turn
from jdr.rules.dnd5e.combat.engine import MonsterTurn
from jdr.rules.dnd5e.commands import Dnd5e
from jdr.rules.dnd5e.data import label, srd
from jdr.rules.dnd5e.state import system_state

MAX_TEXT = 3000
NULLABLE_STR = {"type": ["string", "null"]}
ADVANTAGE = {"type": "string", "enum": ["advantage", "disadvantage", "none"]}


class _Input(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class NarrateInput(_Input):
    text: str = Field(min_length=1, max_length=MAX_TEXT)


class WhisperInput(_Input):
    character_id: str
    text: str = Field(min_length=1, max_length=MAX_TEXT)


class CheckInput(_Input):
    character_id: str
    skill: str | None
    ability: str | None
    dc: int | None = Field(ge=1, le=40)
    advantage: Literal["advantage", "disadvantage", "none"]


class SaveInput(_Input):
    character_id: str
    ability: str
    dc: int = Field(ge=1, le=40)
    advantage: Literal["advantage", "disadvantage", "none"]


class RollInput(_Input):
    expression: str = Field(max_length=40)
    reason: str = Field(max_length=200)


class ItemInput(_Input):
    character_id: str
    item_id: str
    quantity: int = Field(ge=1, le=999)


class SearchInput(_Input):
    kind: Literal["monster", "item"]
    query: str = Field(min_length=1, max_length=60)


class MonsterGroup(_Input):
    monster_id: str
    count: int = Field(ge=1, le=8)
    name: str | None = Field(max_length=40)


class SceneInput(_Input):
    scene_id: str
    summary: str = Field(min_length=1, max_length=MAX_TEXT)


class NoteInput(_Input):
    text: str = Field(min_length=1, max_length=500)


class EndInput(_Input):
    summary: str = Field(min_length=1, max_length=MAX_TEXT)
    epilogue: str = Field(min_length=1, max_length=MAX_TEXT)


class EncounterInput(_Input):
    map_id: str
    monsters: list[MonsterGroup] = Field(min_length=1, max_length=8)


def _obj(properties: dict[str, Any]) -> dict[str, Any]:
    return {
        "type": "object",
        "properties": properties,
        "required": list(properties),
        "additionalProperties": False,
    }


SCHEMAS: dict[str, dict[str, Any]] = {
    "narrate": _obj({"text": {"type": "string"}}),
    "whisper": _obj({"character_id": {"type": "string"}, "text": {"type": "string"}}),
    "ability_check": _obj(
        {
            "character_id": {"type": "string"},
            "skill": NULLABLE_STR,
            "ability": NULLABLE_STR,
            "dc": {"type": ["integer", "null"]},
            "advantage": ADVANTAGE,
        }
    ),
    "saving_throw": _obj(
        {
            "character_id": {"type": "string"},
            "ability": {"type": "string"},
            "dc": {"type": "integer"},
            "advantage": ADVANTAGE,
        }
    ),
    "roll_dice": _obj({"expression": {"type": "string"}, "reason": {"type": "string"}}),
    "give_item": _obj(
        {
            "character_id": {"type": "string"},
            "item_id": {"type": "string"},
            "quantity": {"type": "integer"},
        }
    ),
    "remove_item": _obj(
        {
            "character_id": {"type": "string"},
            "item_id": {"type": "string"},
            "quantity": {"type": "integer"},
        }
    ),
    "search_srd": _obj(
        {"kind": {"type": "string", "enum": ["monster", "item"]}, "query": {"type": "string"}}
    ),
    "change_scene": _obj({"scene_id": {"type": "string"}, "summary": {"type": "string"}}),
    "remember": _obj({"text": {"type": "string"}}),
    "end_adventure": _obj({"summary": {"type": "string"}, "epilogue": {"type": "string"}}),
    "start_encounter": _obj(
        {
            "map_id": {"type": "string"},
            "monsters": {
                "type": "array",
                "items": _obj(
                    {
                        "monster_id": {"type": "string"},
                        "count": {"type": "integer"},
                        "name": NULLABLE_STR,
                    }
                ),
            },
        }
    ),
}


def _describe(schema: dict[str, Any], params: dict[str, str]) -> dict[str, Any]:
    """Ajoute les descriptions traduites aux propriétés (récursivement)."""
    out = dict(schema)
    if "properties" in schema:
        out["properties"] = {}
        for key, sub in schema["properties"].items():
            sub = _describe(sub, params)
            if key in params:
                sub = {**sub, "description": params[key]}
            out["properties"][key] = sub
    if "items" in schema:
        out["items"] = _describe(schema["items"], params)
    return out


@cache
def tool_definitions(locale: str = "fr") -> list[dict[str, Any]]:
    """Définitions envoyées à l'API, dans un ordre stable (pour le cache de prompt)."""
    texts = json.loads(prompt_text("tools.json", locale))
    return [
        {
            "name": name,
            "description": texts[name]["description"],
            "input_schema": _describe(schema, texts[name]["params"]),
            "strict": True,
        }
        for name, schema in SCHEMAS.items()
    ]


def _advantage(value: str) -> Literal["advantage", "disadvantage"] | None:
    return None if value == "none" else value  # type: ignore[return-value]


class ToolBox:
    """Exécute les appels d'outils du MJ sur une partie. Chaque appel est une commande."""

    def __init__(
        self,
        service: GameService,
        game_id: str,
        adventure: Adventure | None,
        scene: Scene | None,
        monster_ai: MonsterTurn = monster_turn,
    ) -> None:
        self.service = service
        self.game_id = game_id
        self.adventure = adventure
        self.scene = scene
        self.rules = Dnd5e(service)
        self.combat = Combat(service, monster_ai)
        self.handlers: dict[str, Callable[[Any], str]] = {
            "narrate": self.narrate,
            "whisper": self.whisper,
            "ability_check": self.ability_check,
            "saving_throw": self.saving_throw,
            "roll_dice": self.roll_dice,
            "give_item": self.give_item,
            "remove_item": self.remove_item,
            "search_srd": self.search_srd,
            "change_scene": self.change_scene,
            "remember": self.remember,
            "end_adventure": self.end_adventure,
            "start_encounter": self.start_encounter,
        }
        self.inputs: dict[str, type[_Input]] = {
            "narrate": NarrateInput,
            "whisper": WhisperInput,
            "ability_check": CheckInput,
            "saving_throw": SaveInput,
            "roll_dice": RollInput,
            "give_item": ItemInput,
            "remove_item": ItemInput,
            "search_srd": SearchInput,
            "change_scene": SceneInput,
            "remember": NoteInput,
            "end_adventure": EndInput,
            "start_encounter": EncounterInput,
        }

    def run(self, name: str, raw: Any) -> tuple[str, bool]:
        """Exécute un appel ; renvoie (texte pour le modèle, est-ce une erreur)."""
        model = self.inputs.get(name)
        if model is None:
            return f"Outil inconnu : {name}.", True
        try:
            args = model.model_validate(raw)
            return self.handlers[name](args), False
        except ValidationError as exc:
            problems = "; ".join(
                f"{'.'.join(str(p) for p in e['loc'])}: {e['msg']}" for e in exc.errors()
            )
            return f"Paramètres invalides : {problems}", True
        except CommandError as exc:
            return f"Refusé par le moteur de règles : {exc}", True

    # --- Récit -------------------------------------------------------------

    def _emit(self, *events: Event) -> GameState:
        return self.service.execute(self.game_id, lambda _s, _r: list(events))

    def narrate(self, args: NarrateInput) -> str:
        self._emit(Narrated(text=args.text.strip()))
        return "Affiché à la table."

    def whisper(self, args: WhisperInput) -> str:
        c = self.rules.character(self.game_id, args.character_id)
        if c.player_id is None:
            raise CommandError(f"Aucun joueur ne contrôle {c.name} pour l'instant.")
        self._emit(Narrated(text=args.text.strip(), audience=[c.player_id]))
        return f"Chuchoté au joueur de {c.name}."

    # --- Jets --------------------------------------------------------------

    def ability_check(self, args: CheckInput) -> str:
        if args.skill is None and args.ability is None:
            raise CommandError("Donne une compétence ou une caractéristique.")
        made = self.rules.check(
            self.game_id,
            args.character_id,
            ability=args.ability,
            skill=args.skill,
            dc=args.dc,
            advantage=_advantage(args.advantage),
        )
        return _check_result(made.natural, made.bonus, made.total, made.dc, made.success)

    def saving_throw(self, args: SaveInput) -> str:
        made = self.rules.saving_throw(
            self.game_id, args.character_id, args.ability, args.dc, _advantage(args.advantage)
        )
        return _check_result(made.natural, made.bonus, made.total, made.dc, made.success)

    def roll_dice(self, args: RollInput) -> str:
        rolled: list[str] = []

        def decide(_: GameState, roller: Roller) -> list[Event]:
            r = roller.roll("mj", args.expression, reason=args.reason)
            rolled.append(f"{r.expression} : {r.rolls} {r.modifier:+d} = {r.total}")
            return []

        self.service.execute(self.game_id, decide)
        return rolled[0]

    # --- Inventaire ----------------------------------------------------------

    def give_item(self, args: ItemInput) -> str:
        self.rules.give_item(self.game_id, args.character_id, args.item_id, args.quantity)
        return "Objet donné."

    def remove_item(self, args: ItemInput) -> str:
        self.rules.remove_item(self.game_id, args.character_id, args.item_id, args.quantity)
        return "Objet retiré."

    def search_srd(self, args: SearchInput) -> str:
        data = srd()
        q = args.query.lower()
        found: list[str] = []
        if args.kind == "monster":
            for m in data.monsters.values():
                if q in m.id or q in m.name.lower():
                    found.append(f"{m.id} ({m.name}, FP {m.cr}, {m.hp} PV, CA {m.ac})")
        else:
            for kind, table in (
                ("weapons", data.weapons),
                ("armor", data.armor),
                ("gear", data.gear),
            ):
                for item in table.values():
                    fr = label("items", item.id, item.name).lower()
                    if q in item.id or q in item.name.lower() or q in fr:
                        found.append(f"{item.id} ({label('items', item.id, item.name)}, {kind})")
        if not found:
            return "Aucun résultat."
        return "\n".join(found[:15])

    # --- Aventure et mémoire ----------------------------------------------------

    def _no_fight(self) -> None:
        enc = system_state(self.service.load(self.game_id)).encounter
        if enc is not None and not enc.over:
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

    # --- Combat ------------------------------------------------------------

    def start_encounter(self, args: EncounterInput) -> str:
        if self.scene is None:
            raise CommandError("Aucune scène en cours : pas de carte de combat.")
        battle = self.scene.battle_map(args.map_id)
        if battle is None:
            maps = ", ".join(m.map_id for m in self.scene.maps)
            raise CommandError(f"Carte inconnue. Cartes de la scène : {maps}.")
        data = srd()
        state = self.service.load(self.game_id)
        party = [c for c in system_state(state).characters.values() if c.hp > 0]
        if not party:
            raise CommandError("Aucun personnage en état de combattre.")
        if len(party) > len(battle.party_spawns):
            raise CommandError("Trop de personnages pour cette carte.")
        total = sum(g.count for g in args.monsters)
        if total > len(battle.enemy_spawns):
            raise CommandError(f"Au plus {len(battle.enemy_spawns)} monstres sur cette carte.")
        specs = [
            CombatantSpec(combatant_id=c.character_id, character_id=c.character_id, pos=pos)
            for c, pos in zip(party, battle.party_spawns, strict=False)
        ]
        spawns = iter(battle.enemy_spawns)
        n = 0
        for group in args.monsters:
            m = data.monsters.get(group.monster_id)
            if m is None:
                raise CommandError(f"Monstre inconnu : {group.monster_id}. Utilise search_srd.")
            for i in range(group.count):
                n += 1
                base = group.name or m.name
                name = f"{base} {i + 1}" if group.count > 1 else base
                specs.append(
                    CombatantSpec(
                        combatant_id=f"m{n}", monster_id=m.id, name=name, pos=next(spawns)
                    )
                )
        enc = self.combat.start(self.game_id, battle.spec, specs)
        order = ", ".join(
            f"{enc.combatants[c].name} ({enc.combatants[c].initiative})" for c in enc.order
        )
        status = "terminé" if enc.over else f"au tour de {enc.active.name}"
        return f"Combat lancé. Initiative : {order}. Maintenant : {status}."


def _check_result(natural: int, bonus: int, total: int, dc: int | None, ok: bool | None) -> str:
    text = f"d20 = {natural}, bonus {bonus:+d}, total {total}"
    if dc is not None:
        text += f" contre DD {dc} : {'RÉUSSITE' if ok else 'ÉCHEC'}"
    return text
