"""Le système d100, branché sur le salon et le MJ IA."""

import json
from functools import cache
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from jdr.core.events import Event
from jdr.core.game import CommandError, GameService
from jdr.core.grid import Decor, MapSpec, party_cells, place
from jdr.core.state import GameState
from jdr.rules.battle import Tallies
from jdr.rules.creation import CreationForm, HeroDraft, in_play, is_created
from jdr.rules.d100.abilities import TALENTS
from jdr.rules.d100.combat import reducers as _reducers  # noqa: F401
from jdr.rules.d100.combat.commands import Combat, FighterSpec
from jdr.rules.d100.combat.events import (
    AttackResolved,
    EncounterEnded,
    EncounterStarted,
    FighterDown,
)
from jdr.rules.d100.combat.narration import narrate
from jdr.rules.d100.commands import D100
from jdr.rules.d100.creation import create_hero, creation_form
from jdr.rules.d100.data import catalog
from jdr.rules.d100.events import (
    Advanced,
    CharacterCreated,
    CharacterReleased,
    DreadEased,
    DreadGained,
    Healed,
    ItemGiven,
    ItemRemoved,
    ItemUsed,
    ReprieveSpent,
    Rested,
    TaintGained,
    TalentUsed,
    TestMade,
    XpGained,
)
from jdr.rules.d100.gadgets import repair as repair_gadget
from jdr.rules.d100.gadgets import spent_in_use, use_gadget
from jdr.rules.d100.item_facts import item_facts
from jdr.rules.d100.pregens import create_pregens
from jdr.rules.d100.rules import DIFFICULTIES, Difficulty
from jdr.rules.d100.state import system_state
from jdr.rules.d100.views import gendered_label, label, player_view, tv_view
from jdr.rules.gadgets import GadgetRepaired, GadgetUsed
from jdr.rules.gadgets import story as gadget_story
from jdr.rules.system import (
    NULLABLE_STR,
    CharacterRef,
    Fact,
    GmContext,
    GmHandler,
    MonsterTurn,
    RuleSystem,
    ShownRoll,
    StoryKind,
    gender_note,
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


class CreatureGroup(_Input):
    creature_id: str
    count: int = Field(ge=1, le=8)
    name: str | None = Field(max_length=40)


class EncounterInput(_Input):
    map_id: str
    creatures: list[CreatureGroup] = Field(min_length=1, max_length=8)


class SoulInput(_Input):
    character_id: str
    intensity: Literal["minor", "serious", "terrible"]


class XpInput(_Input):
    character_id: str
    amount: int = Field(ge=1, le=10_000)
    reason: str = Field(max_length=200)


class UseInput(_Input):
    character_id: str
    item_id: str
    target_id: str | None


class TalentInput(_Input):
    character_id: str
    talent_id: Literal["mend", "prayer"]
    target_id: str | None = None


class RestInput(_Input):
    kind: Literal["short", "long"]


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
    "award_xp": obj_schema(
        {
            "character_id": {"type": "string"},
            "amount": {"type": "integer"},
            "reason": {"type": "string"},
        }
    ),
    "use_item": obj_schema(
        {
            "character_id": {"type": "string"},
            "item_id": {"type": "string"},
            "target_id": NULLABLE_STR,
        }
    ),
    "use_talent": obj_schema(
        {
            "character_id": {"type": "string"},
            "talent_id": {"type": "string", "enum": ["mend", "prayer"]},
            "target_id": NULLABLE_STR,
        }
    ),
    "rest": obj_schema({"kind": {"type": "string", "enum": ["short", "long"]}}),
    "search_items": obj_schema({"query": {"type": "string"}}),
    "search_creatures": obj_schema({"query": {"type": "string"}}),
    "fear_test": obj_schema(
        {
            "character_id": {"type": "string"},
            "intensity": {"type": "string", "enum": ["minor", "serious", "terrible"]},
        }
    ),
    "taint_test": obj_schema(
        {
            "character_id": {"type": "string"},
            "intensity": {"type": "string", "enum": ["minor", "serious", "terrible"]},
        }
    ),
    "start_encounter": obj_schema(
        {
            "map_id": {"type": "string"},
            "creatures": {
                "type": "array",
                "items": obj_schema(
                    {
                        "creature_id": {"type": "string"},
                        "count": {"type": "integer"},
                        "name": NULLABLE_STR,
                    }
                ),
            },
        }
    ),
}

DEMO_MAP = MapSpec(
    width=10,
    height=7,
    walls=[(4, 0), (4, 1), (4, 5), (4, 6)],
    decor=[
        Decor(kind="cart", at=(1, 0)),
        Decor(kind="barrel", at=(2, 6)),
        Decor(kind="tombstone", at=(7, 1)),
        Decor(kind="grave", at=(8, 5)),
        Decor(kind="rocks", at=(6, 3)),
    ],
)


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


def _source(source: str) -> str:
    """Ce qui a soigné : un talent de vocation ou un objet."""
    talent = TALENTS.get(source)
    return talent.label if talent else label("items", source)


class D100System(RuleSystem):
    system_id = "d100"
    title = "Grimdark"
    pitch = "Système d100 maison : un monde cruel, des blessures qui marquent, la peur qui ronge."

    def characters(self, state: GameState) -> list[CharacterRef]:
        return [
            CharacterRef(c.character_id, c.name, c.player_id, c.alive)
            for c in system_state(state).characters.values()
        ]

    def in_combat(self, state: GameState) -> bool:
        enc = system_state(state).encounter
        return enc is not None and not enc.over

    # --- Commerce ----------------------------------------------------------

    def item_price(self, item_id: str) -> int | None:
        return catalog().prices.get(item_id)

    def item_label(self, item_id: str) -> str:
        return label("items", item_id)

    def item_facts(self, state: GameState, character_id: str, item_id: str) -> list[Fact]:
        return item_facts(item_id)

    def money_label(self, amount: int) -> str:
        return f"{amount} sou{'s' if abs(amount) > 1 else ''}"

    def inventory(self, state: GameState, character_id: str) -> dict[str, tuple[int, bool]]:
        c = system_state(state).characters.get(character_id)
        if c is None:
            return {}
        return {i.item_id: (i.quantity, i.equipped) for i in c.inventory.values()}

    def item_events(self, character_id: str, item_id: str, quantity: int) -> list[Event]:
        if quantity > 0:
            return [ItemGiven(character_id=character_id, item_id=item_id, quantity=quantity)]
        return [ItemRemoved(character_id=character_id, item_id=item_id, quantity=-quantity)]

    def tv_view(self, state: GameState, log: list[str]) -> dict[str, Any]:
        return tv_view(state, log)

    def player_view(self, state: GameState, player_id: str) -> dict[str, Any]:
        return player_view(state, player_id)

    def battle_log(self, service: GameService, state: GameState) -> list[str]:
        enc = system_state(state).encounter
        if enc is None:
            return []
        lines: list[str] = []
        for stored in service.store.load(state.game_id):
            if isinstance(stored.event, EncounterStarted):
                lines = []
            if line := narrate(enc, stored.event):
                lines.append(line)
        return lines

    def battle_tallies(self, state: GameState, events: list[Event]) -> Tallies:
        enc = system_state(state).encounter
        if enc is None:
            return Tallies([])
        # Noms actuels : un joueur a pu renommer son personnage en plein combat.
        names = {k: f.name for k, f in enc.fighters.items()}
        tallies = Tallies([])
        over = True
        aid: tuple[str, str, str] | None = None  # soin tenté, en attente de son test
        for at, event in enumerate(events):
            match event:
                case EncounterStarted():
                    tallies = Tallies(
                        [
                            (f.fighter_id, names.get(f.fighter_id, f.name), f.team)
                            for f in event.fighters
                        ],
                        "blessures",
                    )
                    over = False
                case EncounterEnded():
                    over = True
                case _ if over:
                    continue
                case AttackResolved():
                    tallies.attack(at, event.attacker_id, event.target_id, event.hit)
                    if event.hit:
                        tallies.damage(event.attacker_id, event.target_id, event.damage)
                case FighterDown():
                    tallies.down(event.fighter_id)
                case ItemUsed() if event.item_id in catalog().consumables:
                    aid = (event.character_id, event.target_id, "soigner")
                case TalentUsed():
                    calms = TALENTS[event.talent_id].effect == "dread"
                    aid = (event.character_id, event.target_id, "apaiser" if calms else "soigner")
                case TestMade() if aid is not None:
                    if not event.success:
                        tallies.care(at, *aid, None)
                    aid = None
                case DreadEased():
                    tallies.care(
                        at, event.by_id, event.character_id, "apaiser", f"-{event.amount} d'effroi"
                    )
                case Healed():
                    tallies.heal(at, event.by_id, event.character_id, event.amount)
        return tallies

    def shown_roll(self, state: GameState, event: Event) -> ShownRoll | None:
        if isinstance(event, TestMade):
            line = self.story_line(state, event, in_scene=True)
            return ShownRoll(100, event.roll, line[1], event.success) if line else None
        enc = system_state(state).encounter
        if (
            isinstance(event, AttackResolved)
            and enc is not None
            and event.weapon in catalog().weapons  # un gadget touche sans dé d'attaque
            and {event.attacker_id, event.target_id} <= enc.fighters.keys()
        ):
            text = (narrate(enc, event) or "").strip()
            return ShownRoll(100, event.roll, text, event.hit)
        return None

    def story_line(
        self, state: GameState, event: Event, in_scene: bool
    ) -> tuple[StoryKind, str] | None:
        def name(cid: str) -> str:
            c = system_state(state).characters.get(cid)
            return c.name if c else cid

        match event:
            case TestMade():
                return "roll", test_line(name(event.character_id), event)
            case CharacterCreated() if in_scene and event.player_id is not None:
                return "info", f"{event.name} rejoint l'aventure."
            case ItemGiven() if in_scene and not event.starting:
                qty = f" x{event.quantity}" if event.quantity > 1 else ""
                item = label("items", event.item_id)
                return "info", f"{name(event.character_id)} reçoit : {item}{qty}"
            case DreadGained():
                who = name(event.character_id)
                if event.trouble:
                    return "info", f"{who} garde un trouble : {event.trouble}."
                return "info", f"{who} est saisi d'effroi (+{event.amount})."
            case TaintGained():
                who = name(event.character_id)
                if event.stigma:
                    return "info", f"{who} porte un stigmate : {event.stigma}."
                return "info", f"Les ténèbres souillent {who} (+{event.amount})."
            case ReprieveSpent():
                who = name(event.character_id)
                if event.reason == "death":
                    return "info", f"{who} échappe de justesse à la mort (sursis)."
                return "info", f"{who} tente sa chance une seconde fois (sursis)."
            case EncounterStarted():
                return "info", "Le combat commence !"
            case EncounterEnded():
                won = event.winner == "party"
                return "info", "Victoire du groupe !" if won else "Le groupe est vaincu."
            case FighterDown() if event.injury is not None:
                return "info", f"{name(event.fighter_id)} : {event.injury.name}."
            case ItemRemoved() if in_scene and not spent_in_use(event.item_id):
                return "info", f"{name(event.character_id)} perd : {label('items', event.item_id)}"
            case GadgetUsed() | GadgetRepaired():
                who = name(event.character_id)
                return "info", gadget_story(event, who, label("items", event.item_id))
            case XpGained():
                return "info", f"{name(event.character_id)} gagne {event.amount} XP."
            case Advanced():
                what = (
                    label("skills", event.key)
                    if event.kind == "skill"
                    else label("characteristics", event.key)
                )
                return "info", f"{name(event.character_id)} progresse : {what}."
            case Healed() if in_scene:
                return "info", (
                    f"{name(event.by_id)} soigne {name(event.character_id)} "
                    f"({_source(event.source)}) : +{event.amount} blessure(s)."
                )
            case DreadEased() if in_scene:
                return "info", (
                    f"{name(event.character_id)} se réchauffe ({_source(event.source)}) : "
                    f"effroi -{event.amount}."
                )
            case Rested():
                if event.kind == "long":
                    return "info", "Le groupe dort quelques heures et panse ses plaies."
                return "info", "Le groupe reprend son souffle."
        return None

    def create_pregens(self, service: GameService, game_id: str) -> None:
        create_pregens(D100(service), game_id)

    def claim(self, service: GameService, game_id: str, character_id: str, player_id: str) -> None:
        D100(service).claim(game_id, character_id, player_id)

    def creation_form(self) -> CreationForm:
        return creation_form()

    def create_hero(
        self, service: GameService, game_id: str, player_id: str, draft: HeroDraft
    ) -> None:
        create_hero(service, game_id, player_id, draft)

    def release_events(self, character_id: str) -> list[Event]:
        return [CharacterReleased(character_id=character_id, removed=is_created(character_id))]

    def player_action(
        self,
        service: GameService,
        game_id: str,
        character_id: str,
        msg: dict[str, Any],
        monster_ai: MonsterTurn | None,
    ) -> None:
        if msg.get("action") == "reroll":
            D100(service).reroll(game_id, character_id)
            return
        combat = Combat(service)
        match msg.get("action"):
            case "move":
                combat.move_to(game_id, character_id, (int(msg["x"]), int(msg["y"])))
            case "attack":
                combat.attack(game_id, character_id, str(msg["target"]))
            case "aim" | "defend" | "run" | "reload" | "pressurize" as stance:
                combat.stance(game_id, character_id, stance)
            case "draw":
                combat.draw(game_id, character_id, str(msg.get("weapon", "")))
            case "end_turn":
                combat.end_turn(game_id, character_id)
            case "item":
                self._item_action(service, game_id, character_id, msg)
            case "heal":
                kind, _, key = str(msg.get("source", "")).partition(":")
                target = str(msg.get("target") or character_id)
                if kind == "item":
                    D100(service).use_item(game_id, character_id, key, target)
                elif kind == "ability":
                    D100(service).use_talent(game_id, character_id, key, target)
                else:
                    raise CommandError("Soin inconnu.")
            case "advance":
                D100(service).advance(
                    game_id, character_id, str(msg.get("kind", "")), str(msg.get("key", ""))
                )
            case _:
                raise CommandError("Action inconnue.")

    def _item_action(
        self, service: GameService, game_id: str, character_id: str, msg: dict[str, Any]
    ) -> None:
        rules = D100(service)
        item_id = str(msg.get("item", ""))
        target = msg.get("target")
        match msg.get("op"):
            case "use":
                rules.use_item(game_id, character_id, item_id, str(target) if target else None)
            case "give":
                rules.hand_over(game_id, character_id, item_id, str(target or ""))
            case "equip" | "unequip" as op:
                if self.in_combat(service.load(game_id)):
                    raise CommandError("On ne change pas d'équipement pendant le combat.")
                rules.equip(game_id, character_id, item_id, equipped=op == "equip")
            case "gadget":
                use_gadget(service, game_id, character_id, item_id, str(target or ""))
            case "repair":
                repair_gadget(service, game_id, character_id, item_id)
            case _:
                raise CommandError("Action d'objet inconnue.")

    def start_demo(
        self, service: GameService, game_id: str, monster_ai: MonsterTurn | None
    ) -> None:
        """Embuscade dans un cimetière : les prétirés contre des coupe-jarrets et une goule."""
        self.create_pregens(service, game_id)
        if self.in_combat(service.load(game_id)):
            return
        pcs = [c for c in in_play(self.characters(service.load(game_id))) if c.alive]
        starts = [(1, 2), (1, 4), (2, 3), (0, 3), (0, 2), (0, 4)]
        specs = [
            FighterSpec(fighter_id=c.character_id, character_id=c.character_id, pos=pos)
            for c, pos in zip(pcs, starts, strict=False)
        ]
        foes = [("bandit", (8, 2)), ("bandit", (8, 4)), ("ghoul", (9, 3))]
        names = {k: label("creatures", k) for k, _ in foes}
        specs += [
            FighterSpec(fighter_id=f"m{i + 1}", creature_id=k, name=f"{names[k]} {i + 1}", pos=p)
            for i, (k, p) in enumerate(foes)
        ]
        Combat(service).start(game_id, DEMO_MAP, specs, names)

    def gm_rules(self, locale: str) -> str:
        return package_text(PACKAGE, "rules.md", locale)

    def gm_state(self, state: GameState) -> list[str]:
        sys = system_state(state)
        parts: list[str] = []
        for c in in_play(sys.characters.values()):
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
                f"- `{c.character_id}` : {c.name}, {gender_note(c.gender)}"
                f"{label('origins', c.origin)} "
                f"{gendered_label('vocations', c.vocation, c.gender)} ; "
                f"joueur : {player.name if player else 'aucun'} ; "
                f"blessures {c.wounds}/{c.wounds_max}, sursis {c.reprieve}, XP {c.xp}, "
                f"effroi {c.dread}/{c.dread_threshold}, souillure {c.taint} ; "
                f"séquelles : {', '.join(i.name for i in c.injuries) or 'aucune'} ; "
                f"troubles : {', '.join(c.troubles) or 'aucun'} ; "
                f"stigmates : {', '.join(c.stigmas) or 'aucun'} ; "
                f"caractéristiques : {chars} ; compétences : {skills or 'aucune'} ; "
                f"inventaire : {items or 'vide'}"
            )
        if not sys.characters:
            parts.append("Aucun personnage.")
        enc = sys.encounter
        if enc is None:
            parts.append("Pas de combat.")
        elif enc.over:
            parts.append(f"Dernier combat terminé, vainqueur : {enc.winner}.")
            fallen = [f.name for f in enc.fighters.values() if f.down and f.kind == "pc"]
            if fallen:
                parts.append(f"À terre : {', '.join(fallen)}.")
        else:
            parts.append(f"Combat en cours, round {enc.round}, au tour de {enc.active.name}.")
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

        def award_xp(args: XpInput) -> str:
            rules.award_xp(ctx.game_id, args.character_id, args.amount, args.reason)
            c = rules.character(ctx.game_id, args.character_id)
            return f"{c.name} : {c.xp} XP à dépenser ({c.xp_total} en tout)."

        def use_item(args: UseInput) -> str:
            events = rules.use_item(ctx.game_id, args.character_id, args.item_id, args.target_id)
            return _effects(events) or "Objet utilisé, sans effet."

        def use_talent(args: TalentInput) -> str:
            events = rules.use_talent(
                ctx.game_id, args.character_id, args.talent_id, args.target_id
            )
            return _effects(events) or "Talent utilisé, sans effet."

        def rest(args: RestInput) -> str:
            rules.rest(ctx.game_id, args.kind)
            if args.kind == "long":
                return "Repos long : talents rendus, blessures en partie soignées."
            return "Repos court : talents rendus."

        def _effects(events: list[Event]) -> str:
            parts = []
            for e in events:
                if isinstance(e, TestMade):
                    parts.append(describe_test(e))
                elif isinstance(e, Healed):
                    parts.append(f"{e.amount} blessure(s) soignée(s), il en reste {e.wounds_after}")
                elif isinstance(e, DreadEased):
                    parts.append(f"effroi -{e.amount} (reste {e.dread_after})")
            return ". ".join(parts)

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

        def search_creatures(args: SearchInput) -> str:
            q = args.query.lower()
            found = []
            for cid, m in catalog().creatures.items():
                name = label("creatures", cid)
                if q in cid or q in name.lower() or q == "*":
                    found.append(
                        f"{cid} ({name}, mêlée {m.melee}, blessures {m.wounds}, armure {m.armor})"
                    )
            known = ", ".join(catalog().creatures)
            return "\n".join(found) or f"Aucun résultat. Créatures : {known}."

        def start_encounter(args: EncounterInput) -> str:
            scene = ctx.scene
            if scene is None:
                raise CommandError("Aucune scène en cours : pas de carte de combat.")
            battle = scene.battle_map(args.map_id)
            if battle is None:
                maps = ", ".join(m.map_id for m in scene.maps)
                raise CommandError(f"Carte inconnue. Cartes de la scène : {maps}.")
            state = ctx.service.load(ctx.game_id)
            party = [c for c in in_play(self.characters(state)) if c.alive]
            if not party:
                raise CommandError("Aucun personnage en état de combattre.")
            try:
                starts = party_cells(
                    battle.party_spawns, len(party), battle.spec, battle.enemy_spawns
                )
            except ValueError as e:
                raise CommandError(str(e)) from e
            if sum(g.count for g in args.creatures) > len(battle.enemy_spawns):
                raise CommandError(f"Au plus {len(battle.enemy_spawns)} créatures ici.")
            specs = [
                FighterSpec(fighter_id=c.character_id, character_id=c.character_id, pos=pos)
                for c, pos in zip(party, starts, strict=True)
            ]
            names: dict[str, str] = {}
            foes: list[tuple[str, str]] = []
            for g in args.creatures:
                if g.creature_id not in catalog().creatures:
                    raise CommandError(
                        f"Créature inconnue : {g.creature_id}. Utilise search_creatures."
                    )
                base = g.name or label("creatures", g.creature_id)
                names[g.creature_id] = base
                for i in range(g.count):
                    foes.append((g.creature_id, f"{base} {i + 1}" if g.count > 1 else base))
            try:
                spots = place(
                    battle.enemy_spawns,
                    [catalog().creatures[cid].size for cid, _ in foes],
                    battle.spec,
                    taken=[s.pos for s in specs],
                )
            except ValueError as e:
                raise CommandError(str(e)) from e
            for n, ((cid, name), pos) in enumerate(zip(foes, spots, strict=True), start=1):
                specs.append(FighterSpec(fighter_id=f"m{n}", creature_id=cid, name=name, pos=pos))
            enc = Combat(ctx.service).start(ctx.game_id, battle.spec, specs, names)
            order = ", ".join(enc.fighters[f].name for f in enc.order)
            status = "terminé" if enc.over else f"au tour de {enc.active.name}"
            return f"Combat lancé. Ordre : {order}. Maintenant : {status}."

        def soul(kind: str) -> Any:
            def run(args: SoulInput) -> str:
                test = rules.fear_test if kind == "fear" else rules.taint_test
                events = test(ctx.game_id, args.character_id, args.intensity)
                made = events[0]
                assert isinstance(made, TestMade)
                text = describe_test(made)
                for e in events[1:]:
                    if isinstance(e, DreadGained):
                        text += f". Effroi +{e.amount} (total {e.total})"
                        if e.trouble:
                            text += f", trouble durable : {e.trouble}"
                    if isinstance(e, TaintGained):
                        text += f". Souillure +{e.amount} (total {e.total})"
                        if e.stigma:
                            text += f", nouveau stigmate : {e.stigma}"
                return text

            return run

        return {
            "skill_test": (TestInput, skill_test),
            "fear_test": (SoulInput, soul("fear")),
            "taint_test": (SoulInput, soul("taint")),
            "search_creatures": (SearchInput, search_creatures),
            "start_encounter": (EncounterInput, start_encounter),
            "give_item": (ItemInput, give_item),
            "remove_item": (ItemInput, remove_item),
            "use_item": (UseInput, use_item),
            "use_talent": (TalentInput, use_talent),
            "rest": (RestInput, rest),
            "award_xp": (XpInput, award_xp),
            "search_items": (SearchInput, search_items),
        }


@cache
def _definitions(locale: str) -> list[dict[str, Any]]:
    texts = json.loads(package_text(PACKAGE, "tools.json", locale))
    return tool_definitions(SCHEMAS, texts)


register_rules(D100System())
