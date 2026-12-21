"""Commandes de combat d100 : lancer une rencontre, jouer son tour."""

from collections.abc import Callable
from typing import Literal

from pydantic import BaseModel, ConfigDict, model_validator

from jdr.core.draft import Draft
from jdr.core.events import Event
from jdr.core.game import CommandError, GameService, Roller
from jdr.core.grid import Cell, MapSpec
from jdr.core.state import GameState
from jdr.rules.d100.combat import engine
from jdr.rules.d100.combat.events import (
    EncounterStarted,
    PressureChanged,
    StanceTaken,
    TurnStarted,
    WeaponDrawn,
)
from jdr.rules.d100.combat.model import Encounter, Fighter
from jdr.rules.d100.combat.reducers import encounter
from jdr.rules.d100.data import catalog
from jdr.rules.d100.events import ItemRemoved
from jdr.rules.d100.state import system_state
from jdr.rules.gadgets import CELL

Stance = Literal["aim", "defend", "run", "reload", "pressurize"]
BASE_SPEED = 4


class FighterSpec(BaseModel):
    model_config = ConfigDict(frozen=True)

    fighter_id: str
    character_id: str | None = None
    creature_id: str | None = None
    name: str | None = None
    pos: Cell

    @model_validator(mode="after")
    def _one(self) -> "FighterSpec":
        if (self.character_id is None) == (self.creature_id is None):
            raise ValueError("Un personnage ou une créature, pas les deux.")
        return self


def _pc(state: GameState, spec: FighterSpec) -> Fighter:
    c = system_state(state).characters.get(spec.character_id or "")
    if c is None:
        raise CommandError(f"Personnage inconnu : {spec.character_id}.")
    data = catalog()
    weapons = [i.item_id for i in c.inventory.values() if i.equipped and i.item_id in data.weapons]
    weapon = max(weapons, key=lambda w: data.weapons[w].damage, default="club")
    armor: dict[str, int] = {}
    pressure, boost = 0, 0
    for i in c.inventory.values():
        a = data.armor.get(i.item_id)
        if a is not None and i.equipped:
            for zone in a.covers:
                armor[zone] = max(armor.get(zone, 0), a.protection)
            if a.pressure > pressure:
                pressure, boost = a.pressure, a.boost
    return Fighter(
        fighter_id=spec.fighter_id,
        name=spec.name or c.name,
        team="party",
        kind="pc",
        ref=c.character_id,
        pos=spec.pos,
        wounds=c.wounds,
        wounds_max=c.wounds_max,
        armor=armor,
        weapon=weapon,
        weapons=sorted(weapons) or [weapon],
        pressure=pressure,
        pressure_max=pressure,
        boost=boost,
        melee=c.skill_value("melee"),
        ranged=c.skill_value("ranged"),
        dodge=c.skill_value("dodge"),
        str_bonus=c.characteristics["str"] // 10,
        toughness=c.characteristics["end"] // 10,
        speed=BASE_SPEED + c.characteristics["agi"] // 25,
        initiative=c.characteristics["agi"],
        down=not c.alive,
    )


def _creature(spec: FighterSpec, name: str) -> Fighter:
    data = catalog()
    m = data.creatures.get(spec.creature_id or "")
    if m is None:
        raise CommandError(f"Créature inconnue : {spec.creature_id}. Utilise search_creatures.")
    return Fighter(
        fighter_id=spec.fighter_id,
        name=spec.name or name,
        team="enemies",
        kind="creature",
        ref=spec.creature_id or "",
        pos=spec.pos,
        w=m.size[0],
        h=m.size[1],
        wounds=m.wounds,
        wounds_max=m.wounds,
        armor=dict.fromkeys(("head", "torso", "arms", "legs"), m.armor),
        weapon=m.weapon,
        melee=m.melee,
        ranged=m.ranged,
        dodge=m.dodge,
        str_bonus=m.str_bonus,
        toughness=m.toughness,
        speed=m.speed,
        initiative=m.agi,
    )


class Combat:
    """Commandes de combat d100. Les créatures jouent selon `engine.creature_turn`."""

    def __init__(self, service: GameService, creature_ai: engine.FighterTurn | None = None) -> None:
        self.service = service
        self.ai = creature_ai or engine.creature_turn

    def encounter(self, game_id: str) -> Encounter:
        return encounter(self.service.load(game_id))

    def _run(self, game_id: str, body: Callable[[Draft], None]) -> Encounter:
        def decide(state: GameState, roller: Roller) -> list[Event]:
            draft = Draft(state, roller)
            body(draft)
            return []

        self.service.execute(game_id, decide)
        return self.encounter(game_id)

    def start(
        self, game_id: str, battle_map: MapSpec, specs: list[FighterSpec], names: dict[str, str]
    ) -> Encounter:
        """`names` : nom affiché de chaque créature, par identifiant de créature."""

        def body(draft: Draft) -> None:
            enc = system_state(draft.state).encounter
            if enc is not None and not enc.over:
                raise CommandError("Un combat est déjà en cours.")
            blocked = set(battle_map.blocked)
            seen: set[Cell] = set()
            fighters: list[Fighter] = []
            for spec in specs:
                if spec.character_id is not None:
                    f = _pc(draft.state, spec)
                else:
                    f = _creature(spec, names.get(spec.creature_id or "", spec.fighter_id))
                for x, y in f.cells:
                    if not (0 <= x < battle_map.width and 0 <= y < battle_map.height):
                        raise CommandError("Position hors de la carte.")
                    if (x, y) in blocked or (x, y) in seen:
                        raise CommandError("Position occupée.")
                    seen.add((x, y))
                roll = draft.roll(f.fighter_id, "1d10", reason="initiative").total
                fighters.append(f.model_copy(update={"initiative": f.initiative + roll}))
            order = [
                f.fighter_id for f in sorted(fighters, key=lambda f: (-f.initiative, f.fighter_id))
            ]
            draft.emit(
                EncounterStarted(
                    width=battle_map.width,
                    height=battle_map.height,
                    walls=battle_map.blocked,
                    decor=list(battle_map.decor),
                    fighters=fighters,
                    order=order,
                )
            )
            draft.emit(TurnStarted(fighter_id=order[0], round=1, turn=0))
            engine.steam_tick(draft, order[0])
            first = encounter(draft.state).active
            if not first.can_act or first.kind == "creature":
                if first.can_act:
                    self.ai(draft, first.fighter_id)
                engine.advance(draft, self.ai)

        return self._run(game_id, body)

    def _mine(self, draft: Draft, fighter_id: str) -> Fighter:
        enc = encounter(draft.state)
        if enc.over:
            raise CommandError("Le combat est terminé.")
        if enc.active.fighter_id != fighter_id:
            raise CommandError("Ce n'est pas ton tour.")
        return enc.active

    def move_to(self, game_id: str, fighter_id: str, dest: Cell) -> Encounter:
        def body(draft: Draft) -> None:
            me = self._mine(draft, fighter_id)
            enc = encounter(draft.state)
            if dest not in engine.reachable(enc, me):
                raise CommandError("Case hors d'atteinte.")
            path = engine.find_path(enc, me, lambda c: c == dest)
            if path is None:
                raise CommandError("Aucun chemin.")
            engine.move(draft, fighter_id, path)

        return self._run(game_id, body)

    def attack(self, game_id: str, fighter_id: str, target_id: str) -> Encounter:
        def body(draft: Draft) -> None:
            self._mine(draft, fighter_id)
            engine.attack(draft, fighter_id, target_id)
            engine.check_end(draft)

        return self._run(game_id, body)

    def stance(self, game_id: str, fighter_id: str, stance: Stance) -> Encounter:
        def body(draft: Draft) -> None:
            me = self._mine(draft, fighter_id)
            if me.action_used:
                raise CommandError("Action déjà utilisée ce tour.")
            if stance == "reload" and me.ready:
                raise CommandError("Ton arme est déjà prête.")
            if stance == "pressurize":
                self._pressurize(draft, me)
                return
            draft.emit(StanceTaken(fighter_id=fighter_id, stance=stance))

        return self._run(game_id, body)

    def _pressurize(self, draft: Draft, me: Fighter) -> None:
        """Brancher une cellule de vapeur sur son armure : pleine pression."""
        if not me.pressure_max:
            raise CommandError("Tu ne portes pas d'armure à vapeur.")
        if me.pressure >= me.pressure_max:
            raise CommandError("Ton armure est déjà sous pleine pression.")
        c = system_state(draft.state).characters.get(me.ref)
        if c is None or CELL not in c.inventory:
            raise CommandError("Plus de cellule de vapeur.")
        draft.emit(ItemRemoved(character_id=me.ref, item_id=CELL))
        draft.emit(StanceTaken(fighter_id=me.fighter_id, stance="pressurize"))
        draft.emit(
            PressureChanged(fighter_id=me.fighter_id, pressure=me.pressure_max, reason="refill")
        )

    def draw(self, game_id: str, fighter_id: str, weapon: str) -> Encounter:
        """Prendre en main une autre de ses armes : gratuit, pendant son tour."""

        def body(draft: Draft) -> None:
            me = self._mine(draft, fighter_id)
            if weapon not in me.weapons:
                raise CommandError("Tu n'as pas cette arme sur toi.")
            if weapon != me.weapon:
                draft.emit(WeaponDrawn(fighter_id=fighter_id, weapon=weapon))

        return self._run(game_id, body)

    def end_turn(self, game_id: str, fighter_id: str) -> Encounter:
        def body(draft: Draft) -> None:
            self._mine(draft, fighter_id)
            engine.advance(draft, self.ai)

        return self._run(game_id, body)
