"""Commandes de combat : ce qu'un joueur (ou, plus tard, le MJ IA) peut demander."""

from collections.abc import Callable
from typing import Literal

from pydantic import BaseModel, ConfigDict

from jdr.core.draft import Draft
from jdr.core.events import Event
from jdr.core.game import CommandError, GameService, Roller
from jdr.core.grid import MapSpec
from jdr.core.state import GameState
from jdr.rules.dnd5e.combat.ai import monster_turn
from jdr.rules.dnd5e.combat.engine import (
    MonsterTurn,
    advance,
    find_path,
    in_reach,
    initiative_bonus,
    move,
    needs_input,
    profiles,
    resolve_attack,
    start_turn,
    stuck,
)
from jdr.rules.dnd5e.combat.events import (
    ActionTaken,
    EncounterStarted,
    PressureChanged,
    WeaponJammed,
)
from jdr.rules.dnd5e.combat.model import (
    FEET_PER_CELL,
    Cell,
    Combatant,
    Encounter,
    Team,
    distance,
)
from jdr.rules.dnd5e.combat.reducers import encounter
from jdr.rules.dnd5e.data import srd
from jdr.rules.dnd5e.events import ItemRemoved
from jdr.rules.dnd5e.state import system_state
from jdr.rules.gadgets import CELL


class CombatantSpec(BaseModel):
    """Un participant : un personnage (`character_id`) ou un monstre du SRD (`monster_id`)."""

    model_config = ConfigDict(frozen=True)

    combatant_id: str
    pos: Cell
    character_id: str | None = None
    monster_id: str | None = None
    name: str | None = None
    team: Team | None = None
    initiative: int | None = None


class Combat:
    """Commandes de combat. `monster_ai` joue les tours des monstres (règles simples par défaut)."""

    def __init__(self, service: GameService, monster_ai: MonsterTurn = monster_turn) -> None:
        self.service = service
        self.monster_ai = monster_ai

    def encounter(self, game_id: str) -> Encounter:
        enc = system_state(self.service.load(game_id)).encounter
        if enc is None:
            raise CommandError("Aucune rencontre en cours.")
        return enc

    def _run(self, game_id: str, body: Callable[[Draft], None]) -> Encounter:
        def decide(state: GameState, roller: Roller) -> list[Event]:
            draft = Draft(state, roller)
            body(draft)
            if stuck(encounter(draft.state)):
                # Tombé pendant son propre tour (attaque d'opportunité) : au suivant.
                advance(draft, self.monster_ai)
            return []

        state = self.service.execute(game_id, decide)
        enc = system_state(state).encounter
        assert enc is not None
        return enc

    def start(self, game_id: str, battle_map: MapSpec, specs: list[CombatantSpec]) -> Encounter:
        data = srd()

        def body(draft: Draft) -> None:
            sys = system_state(draft.state)
            if sys.encounter is not None and not sys.encounter.over:
                raise CommandError("Une rencontre est déjà en cours.")
            ids = [s.combatant_id for s in specs]
            if len(set(ids)) != len(ids) or len({s.pos for s in specs}) != len(specs):
                raise CommandError("Identifiants ou positions en double.")
            combatants = []
            for s in specs:
                if not (0 <= s.pos[0] < battle_map.width and 0 <= s.pos[1] < battle_map.height):
                    raise CommandError(f"{s.combatant_id} est hors de la carte.")
                if s.character_id is not None:
                    pc = sys.characters.get(s.character_id)
                    if pc is None:
                        raise CommandError(f"Personnage inconnu : {s.character_id}.")
                    steam = [
                        a
                        for i in pc.inventory.values()
                        if i.equipped and (a := data.armor.get(i.item_id)) and a.pressure
                    ]
                    combatants.append(
                        Combatant(
                            combatant_id=s.combatant_id,
                            name=s.name or pc.name,
                            team=s.team or "party",
                            kind="pc",
                            ref=pc.character_id,
                            pos=s.pos,
                            hp=pc.hp,
                            hp_max=pc.hp_max,
                            ac=pc.armor_class,
                            speed=pc.speed,
                            pressure=steam[0].pressure if steam else 0,
                            pressure_max=steam[0].pressure if steam else 0,
                            boost=steam[0].boost if steam else 0,
                        )
                    )
                elif s.monster_id is not None and s.monster_id in data.monsters:
                    m = data.monsters[s.monster_id]
                    combatants.append(
                        Combatant(
                            combatant_id=s.combatant_id,
                            name=s.name or m.name,
                            team=s.team or "enemies",
                            kind="monster",
                            ref=m.id,
                            pos=s.pos,
                            w=(m.footprint or (1, 1))[0],
                            h=(m.footprint or (1, 1))[1],
                            hp=m.hp or 1,
                            hp_max=m.hp or 1,
                            ac=m.ac or 10,
                            speed=m.speed or 30,
                        )
                    )
                else:
                    raise CommandError(f"Monstre ou personnage manquant pour {s.combatant_id}.")
            taken: set[Cell] = set()
            for c in combatants:
                for x, y in c.cells:
                    if not (0 <= x < battle_map.width and 0 <= y < battle_map.height):
                        raise CommandError(f"{c.combatant_id} déborde de la carte.")
                    if (x, y) in taken:
                        raise CommandError(f"{c.combatant_id} chevauche un autre combattant.")
                    taken.add((x, y))
            rolled = []
            for c, s in zip(combatants, specs, strict=True):
                total = s.initiative
                if total is None:
                    bonus = initiative_bonus(c, sys)
                    expr = f"1d20{bonus:+d}"
                    total = draft.roll(c.combatant_id, expr, reason="initiative").total
                rolled.append(c.model_copy(update={"initiative": total}))
            order = [
                c.combatant_id
                for c in sorted(
                    rolled, key=lambda c: (-c.initiative, -initiative_bonus(c, sys), c.combatant_id)
                )
            ]
            draft.emit(
                EncounterStarted(
                    width=battle_map.width,
                    height=battle_map.height,
                    walls=battle_map.blocked,
                    combatants=rolled,
                    decor=list(battle_map.decor),
                    order=order,
                )
            )
            start_turn(draft, order[0], 1)
            first = encounter(draft.state).active
            if not needs_input(first):
                if first.kind == "monster":
                    self.monster_ai(draft, first.combatant_id)
                advance(draft, self.monster_ai)

        return self._run(game_id, body)

    # --- Actions du combattant actif ------------------------------------------

    def _turn_of(self, draft: Draft, combatant_id: str) -> Combatant:
        enc = encounter(draft.state)
        if enc.over:
            raise CommandError("La rencontre est terminée.")
        if enc.active.combatant_id != combatant_id:
            raise CommandError(f"Ce n'est pas le tour de {combatant_id}.")
        c = enc.active
        if not c.can_act:
            raise CommandError("Ce combattant ne peut pas agir.")
        return c

    def move(self, game_id: str, combatant_id: str, path: list[Cell]) -> Encounter:
        def body(draft: Draft) -> None:
            self._turn_of(draft, combatant_id)
            if not path:
                raise CommandError("Chemin vide.")
            move(draft, combatant_id, path)

        return self._run(game_id, body)

    def move_to(self, game_id: str, combatant_id: str, dest: Cell) -> Encounter:
        """Déplace par le plus court chemin jusqu'à `dest`, si le mouvement suffit."""

        def body(draft: Draft) -> None:
            c = self._turn_of(draft, combatant_id)
            path = find_path(encounter(draft.state), c, lambda cell: cell == dest)
            if not path:
                raise CommandError("Aucun chemin vers cette case.")
            if len(path) * FEET_PER_CELL > c.movement_left:
                raise CommandError("Pas assez de mouvement pour aller jusque-là.")
            move(draft, combatant_id, path)

        return self._run(game_id, body)

    def attack(
        self, game_id: str, combatant_id: str, target_id: str, weapon: str | None = None
    ) -> Encounter:
        def body(draft: Draft) -> None:
            c = self._turn_of(draft, combatant_id)
            if c.action_used:
                raise CommandError("L'action de ce tour est déjà utilisée.")
            target = encounter(draft.state).combatants.get(target_id)
            if target is None or target.dead:
                raise CommandError("Cible invalide.")
            options = [p for p in profiles(draft, c) if weapon in (None, p.weapon)]
            usable = [p for p in options if in_reach(c, target, p)]
            if not usable:
                raise CommandError("Aucune arme équipée ne peut atteindre cette cible.")
            # Au contact, l'arme de corps à corps d'abord : tirer y donne un désavantage.
            # De loin, un tir ou un sort plutôt qu'une arme lancée.
            close = c.feet_to(target) <= FEET_PER_CELL
            usable.sort(key=lambda p: (p.kind == "melee") != close)
            draft.emit(ActionTaken(combatant_id=combatant_id, action="attack"))
            resolve_attack(draft, combatant_id, target_id, usable[0])

        return self._run(game_id, body)

    def take_action(
        self,
        game_id: str,
        combatant_id: str,
        action: Literal["dash", "dodge", "disengage", "clear", "pressurize"],
    ) -> Encounter:
        def body(draft: Draft) -> None:
            c = self._turn_of(draft, combatant_id)
            if c.action_used:
                raise CommandError("L'action de ce tour est déjà utilisée.")
            if action == "clear" and not c.jammed:
                raise CommandError("Aucune arme enrayée.")
            if action == "pressurize":
                self._pressurize(draft, c)
                return
            draft.emit(ActionTaken(combatant_id=combatant_id, action=action))
            if action == "clear":
                for weapon in sorted(c.jammed):
                    draft.emit(WeaponJammed(combatant_id=combatant_id, weapon=weapon, jammed=False))

        return self._run(game_id, body)

    def _pressurize(self, draft: Draft, c: Combatant) -> None:
        """Brancher une cellule de vapeur sur son armure : pleine pression."""
        if not c.pressure_max:
            raise CommandError("Tu ne portes pas d'armure à vapeur.")
        if c.pressure >= c.pressure_max:
            raise CommandError("Ton armure est déjà sous pleine pression.")
        pc = system_state(draft.state).characters.get(c.ref)
        if pc is None or CELL not in pc.inventory:
            raise CommandError("Plus de cellule de vapeur.")
        draft.emit(ItemRemoved(character_id=c.ref, item_id=CELL))
        draft.emit(ActionTaken(combatant_id=c.combatant_id, action="pressurize"))
        draft.emit(
            PressureChanged(combatant_id=c.combatant_id, pressure=c.pressure_max, reason="refill")
        )

    def end_turn(self, game_id: str, combatant_id: str) -> Encounter:
        def body(draft: Draft) -> None:
            self._turn_of(draft, combatant_id)
            advance(draft, self.monster_ai)

        return self._run(game_id, body)

    def unblock(self, game_id: str) -> None:
        """Relance un combat enregistré alors que le combattant actif était déjà à terre."""
        if stuck(self.encounter(game_id)):
            self._run(game_id, lambda _: None)


__all__ = ["Combat", "CombatantSpec", "MapSpec", "distance"]
