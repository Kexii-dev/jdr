"""Le système compatible 5e, branché sur le salon et le MJ IA."""

import json
from functools import cache
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from jdr.core.events import Event
from jdr.core.game import CommandError, GameService
from jdr.core.grid import party_cells, place
from jdr.core.state import GameState
from jdr.rules.battle import Tallies
from jdr.rules.creation import CreationForm, HeroDraft, in_play, is_created
from jdr.rules.dnd5e.combat import Combat, CombatantSpec
from jdr.rules.dnd5e.combat.ai import monster_turn
from jdr.rules.dnd5e.combat.engine import stuck
from jdr.rules.dnd5e.combat.events import (
    AttackMade,
    ConditionChanged,
    DamageDealt,
    DeathSaveMade,
    EncounterEnded,
    EncounterStarted,
)
from jdr.rules.dnd5e.combat.narration import narrate
from jdr.rules.dnd5e.combat.reducers import encounter
from jdr.rules.dnd5e.commands import Dnd5e
from jdr.rules.dnd5e.creation import create_hero, creation_form
from jdr.rules.dnd5e.data import MonsterData, label, srd
from jdr.rules.dnd5e.events import (
    CharacterCreated,
    CharacterReleased,
    CheckMade,
    Healed,
    ItemGiven,
    ItemRemoved,
    LevelGained,
    Rested,
    XpGained,
)
from jdr.rules.dnd5e.features import FEATURES
from jdr.rules.dnd5e.gadgets import repair as repair_gadget
from jdr.rules.dnd5e.gadgets import spent_in_use, use_gadget
from jdr.rules.dnd5e.item_facts import item_facts
from jdr.rules.dnd5e.pregens import create_pregens, start_ambush
from jdr.rules.dnd5e.state import system_state
from jdr.rules.dnd5e.views import kind_label, player_view, tv_view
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

PACKAGE = "jdr.rules.dnd5e"
FALLEN = {"unconscious", "dead"}
KINDS = {"ability": "caractéristique", "skill": "compétence", "save": "sauvegarde"}
ADVANTAGE = {"type": "string", "enum": ["advantage", "disadvantage", "none"]}
Advantage = Literal["advantage", "disadvantage", "none"]


# --- Paramètres des outils du MJ ----------------------------------------------


class _Input(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class CheckInput(_Input):
    character_id: str
    skill: str | None
    ability: str | None
    dc: int | None = Field(ge=1, le=40)
    advantage: Advantage


class SaveInput(_Input):
    character_id: str
    ability: str
    dc: int = Field(ge=1, le=40)
    advantage: Advantage


class ItemInput(_Input):
    character_id: str
    item_id: str
    quantity: int = Field(ge=1, le=999)


class XpInput(_Input):
    character_id: str
    amount: int = Field(ge=1, le=100_000)
    reason: str = Field(max_length=200)


class UseInput(_Input):
    character_id: str
    item_id: str
    target_id: str | None


class AbilityInput(_Input):
    character_id: str
    ability_id: Literal["second_wind", "lay_on_hands", "cure_wounds", "healing_word"]
    target_id: str | None = None


class RestInput(_Input):
    kind: Literal["short", "long"]


class SearchInput(_Input):
    kind: Literal["monster", "item"]
    query: str = Field(min_length=1, max_length=60)


class MonsterGroup(_Input):
    monster_id: str
    count: int = Field(ge=1, le=8)
    name: str | None = Field(max_length=40)


class EncounterInput(_Input):
    map_id: str
    monsters: list[MonsterGroup] = Field(min_length=1, max_length=8)


_ITEM = obj_schema(
    {
        "character_id": {"type": "string"},
        "item_id": {"type": "string"},
        "quantity": {"type": "integer"},
    }
)
SCHEMAS: dict[str, dict[str, Any]] = {
    "ability_check": obj_schema(
        {
            "character_id": {"type": "string"},
            "skill": NULLABLE_STR,
            "ability": NULLABLE_STR,
            "dc": {"type": ["integer", "null"]},
            "advantage": ADVANTAGE,
        }
    ),
    "saving_throw": obj_schema(
        {
            "character_id": {"type": "string"},
            "ability": {"type": "string"},
            "dc": {"type": "integer"},
            "advantage": ADVANTAGE,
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
    "use_ability": obj_schema(
        {
            "character_id": {"type": "string"},
            "ability_id": {
                "type": "string",
                "enum": ["second_wind", "lay_on_hands", "cure_wounds", "healing_word"],
            },
            "target_id": NULLABLE_STR,
        }
    ),
    "rest": obj_schema({"kind": {"type": "string", "enum": ["short", "long"]}}),
    "search_srd": obj_schema(
        {"kind": {"type": "string", "enum": ["monster", "item"]}, "query": {"type": "string"}}
    ),
    "start_encounter": obj_schema(
        {
            "map_id": {"type": "string"},
            "monsters": {
                "type": "array",
                "items": obj_schema(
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


def _advantage(value: Advantage) -> Literal["advantage", "disadvantage"] | None:
    return None if value == "none" else value


def _check_result(natural: int, bonus: int, total: int, dc: int | None, ok: bool | None) -> str:
    text = f"d20 = {natural}, bonus {bonus:+d}, total {total}"
    if dc is not None:
        text += f" contre DD {dc} : {'RÉUSSITE' if ok else 'ÉCHEC'}"
    return text


class Dnd5eTools:
    """Outils du MJ propres à la 5e : jets, objets, recherche dans le SRD, combat."""

    def __init__(self, ctx: GmContext) -> None:
        self.ctx = ctx
        self.rules = Dnd5e(ctx.service)
        self.combat = Combat(ctx.service, ctx.monster_ai or monster_turn)

    @property
    def game_id(self) -> str:
        return self.ctx.game_id

    def handlers(self) -> dict[str, GmHandler]:
        return {
            "ability_check": (CheckInput, self.ability_check),
            "saving_throw": (SaveInput, self.saving_throw),
            "give_item": (ItemInput, self.give_item),
            "remove_item": (ItemInput, self.remove_item),
            "use_item": (UseInput, self.use_item),
            "award_xp": (XpInput, self.award_xp),
            "use_ability": (AbilityInput, self.use_ability),
            "rest": (RestInput, self.rest),
            "search_srd": (SearchInput, self.search_srd),
            "start_encounter": (EncounterInput, self.start_encounter),
        }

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

    def give_item(self, args: ItemInput) -> str:
        self.rules.give_item(self.game_id, args.character_id, args.item_id, args.quantity)
        return "Objet donné."

    def remove_item(self, args: ItemInput) -> str:
        self.rules.remove_item(self.game_id, args.character_id, args.item_id, args.quantity)
        return "Objet retiré."

    def award_xp(self, args: XpInput) -> str:
        c = self.rules.award_xp(self.game_id, args.character_id, args.amount, args.reason)
        return f"{c.name} : {c.xp} XP, niveau {c.level}."

    def use_item(self, args: UseInput) -> str:
        made = self.rules.use_item(self.game_id, args.character_id, args.item_id, args.target_id)
        return f"{made.amount} PV rendus, {made.character_id} est à {made.hp_after} PV."

    def use_ability(self, args: AbilityInput) -> str:
        made = self.rules.use_feature(
            self.game_id, args.character_id, args.ability_id, args.target_id
        )
        return f"{made.amount} PV rendus, {made.character_id} est à {made.hp_after} PV."

    def rest(self, args: RestInput) -> str:
        self.rules.rest(self.game_id, args.kind)
        if args.kind == "long":
            return "Repos long : PV, emplacements de sort et capacités rendus."
        return "Repos court : une utilisation du Second souffle rendue."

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
                ("consumables", data.consumables),
            ):
                for item in table.values():
                    fr = label("items", item.id, item.name).lower()
                    if q in item.id or q in item.name.lower() or q in fr:
                        found.append(f"{item.id} ({label('items', item.id, item.name)}, {kind})")
        if not found:
            return "Aucun résultat."
        return "\n".join(found[:15])

    def start_encounter(self, args: EncounterInput) -> str:
        scene = self.ctx.scene
        if scene is None:
            raise CommandError("Aucune scène en cours : pas de carte de combat.")
        battle = scene.battle_map(args.map_id)
        if battle is None:
            maps = ", ".join(m.map_id for m in scene.maps)
            raise CommandError(f"Carte inconnue. Cartes de la scène : {maps}.")
        data = srd()
        state = self.ctx.service.load(self.game_id)
        party = [c for c in in_play(system_state(state).characters.values()) if c.hp > 0]
        if not party:
            raise CommandError("Aucun personnage en état de combattre.")
        try:
            starts = party_cells(battle.party_spawns, len(party), battle.spec, battle.enemy_spawns)
        except ValueError as e:
            raise CommandError(str(e)) from e
        total = sum(g.count for g in args.monsters)
        if total > len(battle.enemy_spawns):
            raise CommandError(f"Au plus {len(battle.enemy_spawns)} monstres sur cette carte.")
        specs = [
            CombatantSpec(combatant_id=c.character_id, character_id=c.character_id, pos=pos)
            for c, pos in zip(party, starts, strict=True)
        ]
        foes: list[tuple[MonsterData, str]] = []
        for group in args.monsters:
            m = data.monsters.get(group.monster_id)
            if m is None:
                raise CommandError(f"Monstre inconnu : {group.monster_id}. Utilise search_srd.")
            base = group.name or m.name
            for i in range(group.count):
                foes.append((m, f"{base} {i + 1}" if group.count > 1 else base))
        try:
            spots = place(
                battle.enemy_spawns,
                [m.footprint or (1, 1) for m, _ in foes],
                battle.spec,
                taken=[s.pos for s in specs],
            )
        except ValueError as e:
            raise CommandError(str(e)) from e
        for n, ((m, name), pos) in enumerate(zip(foes, spots, strict=True), start=1):
            specs.append(CombatantSpec(combatant_id=f"m{n}", monster_id=m.id, name=name, pos=pos))
        enc = self.combat.start(self.game_id, battle.spec, specs)
        order = ", ".join(
            f"{enc.combatants[c].name} ({enc.combatants[c].initiative})" for c in enc.order
        )
        status = "terminé" if enc.over else f"au tour de {enc.active.name}"
        return f"Combat lancé. Initiative : {order}. Maintenant : {status}."


# --- Le greffon ---------------------------------------------------------------


class Dnd5eSystem(RuleSystem):
    system_id = "dnd5e"
    title = "Fantasy héroïque"
    pitch = "Règles compatibles 5e (d20) : des héros, des gobelins et de la magie."

    def characters(self, state: GameState) -> list[CharacterRef]:
        return [
            CharacterRef(c.character_id, c.name, c.player_id, c.hp > 0)
            for c in system_state(state).characters.values()
        ]

    def in_combat(self, state: GameState) -> bool:
        enc = system_state(state).encounter
        return enc is not None and not enc.over

    # --- Commerce ----------------------------------------------------------

    def item_price(self, item_id: str) -> int | None:
        item = srd().item(item_id)
        return None if item is None or not item.cost_gp else round(item.cost_gp * 100)

    def item_label(self, item_id: str) -> str:
        item = srd().item(item_id)
        return label("items", item_id, item.name if item else item_id)

    def item_facts(self, state: GameState, character_id: str, item_id: str) -> list[Fact]:
        return item_facts(item_id, system_state(state).characters.get(character_id))

    def money_label(self, amount: int) -> str:
        """Montant en pièces de cuivre, affiché en po, pa et pc."""
        gold, rest = divmod(abs(amount), 100)
        silver, copper = divmod(rest, 10)
        parts = [f"{n} {unit}" for n, unit in ((gold, "po"), (silver, "pa"), (copper, "pc")) if n]
        return ("-" if amount < 0 else "") + (" ".join(parts) or "0 po")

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
        if system_state(state).encounter is None:
            return []
        enc = encounter(state)
        lines: list[str] = []
        started = False
        for stored in service.store.load(state.game_id):
            if isinstance(stored.event, EncounterStarted):
                lines, started = [], True
            if started and (line := narrate(enc, stored.event)):
                lines.append(line.strip())
        return lines

    def battle_tallies(self, state: GameState, events: list[Event]) -> Tallies:
        enc = system_state(state).encounter
        if enc is None:
            return Tallies([])
        # Noms actuels : un joueur a pu renommer son personnage en plein combat.
        names = {k: c.name for k, c in enc.combatants.items()}
        tallies = Tallies([])
        over = True
        # Les dégâts suivent toujours l'attaque ou le gadget qui les cause.
        source: str | None = None
        gadget = False
        for at, event in enumerate(events):
            match event:
                case EncounterStarted():
                    tallies = Tallies(
                        [
                            (c.combatant_id, names.get(c.combatant_id, c.name), c.team)
                            for c in event.combatants
                        ]
                    )
                    over, source = False, None
                case EncounterEnded():
                    over = True
                case _ if over:
                    continue
                case AttackMade():
                    tallies.attack(at, event.attacker_id, event.target_id, event.hit)
                    source, gadget = event.attacker_id, False
                case GadgetUsed():
                    source, gadget = event.character_id, True
                case DamageDealt() if event.amount >= 0:
                    if gadget and source is not None:
                        tallies.attack(at, source, event.target_id, True)
                    tallies.damage(source, event.target_id, event.amount)
                    source, gadget = None, False
                case ConditionChanged() if event.present and event.condition in FALLEN:
                    tallies.down(event.combatant_id)
                case Healed():
                    tallies.heal(at, event.by_id, event.character_id, event.amount)
        return tallies

    def shown_roll(self, state: GameState, event: Event) -> ShownRoll | None:
        if isinstance(event, CheckMade):
            line = self.story_line(state, event, in_scene=True)
            return ShownRoll(20, event.natural, line[1], event.success) if line else None
        enc = system_state(state).encounter
        if enc is None:
            return None
        # Un combattant d'une rencontre passée n'a plus de nom à afficher.
        match event:
            case AttackMade() if {event.attacker_id, event.target_id} <= enc.combatants.keys():
                said = narrate(enc, event) or ""
                return ShownRoll(20, event.natural, said.strip(), event.hit)
            case DeathSaveMade() if event.natural and event.combatant_id in enc.combatants:
                said = narrate(enc, event) or ""
                return ShownRoll(20, event.natural, said.strip(), event.natural >= 10)
        return None

    def story_line(
        self, state: GameState, event: Event, in_scene: bool
    ) -> tuple[StoryKind, str] | None:
        def name(cid: str) -> str:
            c = system_state(state).characters.get(cid)
            return c.name if c else cid

        match event:
            case CheckMade():
                what = (
                    label("skills", event.skill)
                    if event.skill
                    else label("abilities", event.ability)
                )
                text = f"{name(event.character_id)} — {KINDS[event.kind]} {what} : "
                text += f"{event.natural}{event.bonus:+d} = {event.total}"
                if event.dc is not None:
                    text += f" (DD {event.dc}, {'réussite' if event.success else 'échec'})"
                return "roll", text
            case CharacterCreated() if in_scene and event.player_id is not None:
                return "info", f"{event.name} rejoint l'aventure."
            case ItemGiven() if in_scene and not event.starting:
                qty = f" x{event.quantity}" if event.quantity > 1 else ""
                item = label("items", event.item_id)
                return "info", f"{name(event.character_id)} reçoit : {item}{qty}"
            case ItemRemoved() if in_scene and not spent_in_use(event.item_id):
                return "info", f"{name(event.character_id)} perd : {label('items', event.item_id)}"
            case GadgetUsed() | GadgetRepaired():
                who = name(event.character_id)
                return "info", gadget_story(event, who, label("items", event.item_id))
            case XpGained():
                return "info", f"{name(event.character_id)} gagne {event.amount} XP."
            case LevelGained():
                return "info", (
                    f"{name(event.character_id)} passe au niveau {event.level} ! "
                    f"(+{event.hp_gain} PV max)"
                )
            case Healed() if in_scene and event.source in FEATURES:
                who, by = name(event.character_id), name(event.by_id)
                what = FEATURES[event.source].label
                text = f"{by} : {what}" if who == by else f"{by} soigne {who} : {what}"
                return "info", f"{text} (+{event.amount} PV, {event.hp_after} PV)"
            case Healed() if in_scene:
                item = label("items", event.source)
                who, by = name(event.character_id), name(event.by_id)
                text = f"{who} boit : {item}" if who == by else f"{by} donne à {who} : {item}"
                return "info", f"{text} (+{event.amount} PV, {event.hp_after} PV)"
            case Rested():
                if event.kind == "long":
                    return "info", "Le groupe prend un long repos."
                return "info", "Le groupe souffle un peu."
            case EncounterStarted():
                return "info", "Le combat commence !"
            case EncounterEnded():
                won = event.winner == "party"
                return "info", "Victoire du groupe !" if won else "Le groupe est vaincu."
        return None

    def create_pregens(self, service: GameService, game_id: str) -> None:
        create_pregens(Dnd5e(service), game_id)

    def claim(self, service: GameService, game_id: str, character_id: str, player_id: str) -> None:
        Dnd5e(service).claim(game_id, character_id, player_id)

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
        combat = Combat(service, monster_ai or monster_turn)
        action = msg.get("action")
        match action:
            case "move":
                combat.move_to(game_id, character_id, (int(msg["x"]), int(msg["y"])))
            case "attack":
                combat.attack(game_id, character_id, str(msg["target"]))
            case "dash" | "dodge" | "disengage" | "clear" | "pressurize" as action:
                combat.take_action(game_id, character_id, action)
            case "end_turn":
                combat.end_turn(game_id, character_id)
            case "item":
                self._item_action(service, game_id, character_id, msg)
            case "heal":
                self._heal(service, game_id, character_id, str(msg.get("source", "")), msg)
            case _:
                raise CommandError("Action inconnue.")

    def _heal(
        self,
        service: GameService,
        game_id: str,
        character_id: str,
        source: str,
        msg: dict[str, Any],
    ) -> None:
        kind, _, key = source.partition(":")
        target = str(msg.get("target") or character_id)
        if kind == "item":
            Dnd5e(service).use_item(game_id, character_id, key, target)
        elif kind == "ability":
            Dnd5e(service).use_feature(game_id, character_id, key, target)
        else:
            raise CommandError("Soin inconnu.")

    def _item_action(
        self, service: GameService, game_id: str, character_id: str, msg: dict[str, Any]
    ) -> None:
        rules = Dnd5e(service)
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
                if op == "equip":
                    rules.equip(game_id, character_id, item_id)
                else:
                    rules.unequip(game_id, character_id, item_id)
            case "gadget":
                use_gadget(service, game_id, character_id, item_id, str(target or ""))
            case "repair":
                repair_gadget(service, game_id, character_id, item_id)
            case _:
                raise CommandError("Action d'objet inconnue.")

    def blocked(self, state: GameState) -> bool:
        enc = system_state(state).encounter
        return enc is not None and stuck(enc)

    def unblock(self, service: GameService, game_id: str, monster_ai: MonsterTurn | None) -> None:
        if self.blocked(service.load(game_id)):
            Combat(service, monster_ai or monster_turn).unblock(game_id)

    def start_demo(
        self, service: GameService, game_id: str, monster_ai: MonsterTurn | None
    ) -> None:
        self.create_pregens(service, game_id)
        if not self.in_combat(service.load(game_id)):
            start_ambush(Combat(service, monster_ai or monster_turn), game_id)

    def gm_rules(self, locale: str) -> str:
        return package_text(PACKAGE, "rules.md", locale)

    def gm_state(self, state: GameState) -> list[str]:
        sys = system_state(state)
        parts: list[str] = []
        for c in in_play(sys.characters.values()):
            player = state.players.get(c.player_id or "")
            items = ", ".join(
                f"{label('items', i.item_id)} [{i.item_id}]" + (" (équipé)" if i.equipped else "")
                for i in c.inventory.values()
            )
            skills = ", ".join(f"{s} {c.skill_bonus(s):+d}" for s in sorted(c.skills))
            parts.append(
                f"- `{c.character_id}` : {c.name}, {gender_note(c.gender)}{kind_label(c)} "
                f"niv. {c.level} ; "
                f"joueur : {player.name if player else 'aucun'} ; "
                f"PV {c.hp}/{c.hp_max}, CA {c.armor_class}, {c.xp} XP ; compétences : {skills} ; "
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
        return parts

    def gm_tool_definitions(self, locale: str) -> list[dict[str, Any]]:
        return _definitions(locale)

    def gm_tools(self, ctx: GmContext) -> dict[str, GmHandler]:
        return Dnd5eTools(ctx).handlers()


@cache
def _definitions(locale: str) -> list[dict[str, Any]]:
    texts = json.loads(package_text(PACKAGE, "tools.json", locale))
    return tool_definitions(SCHEMAS, texts)


register_rules(Dnd5eSystem())
