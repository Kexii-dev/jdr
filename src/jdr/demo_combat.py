"""Démo du J3 : un combat sur grille, 2 personnages contre 3 gobelins.

uv run python -m jdr.demo_combat            # les personnages jouent seuls
uv run python -m jdr.demo_combat --jouer    # tu joues les personnages
"""

import argparse

from jdr.core.events import Event
from jdr.core.game import CommandError, GameService
from jdr.core.store import InMemoryEventStore
from jdr.rules.dnd5e import CharacterSpec, Dnd5e
from jdr.rules.dnd5e.combat import Combat, CombatantSpec, MapSpec
from jdr.rules.dnd5e.combat.engine import find_path
from jdr.rules.dnd5e.combat.events import (
    ActionTaken,
    AttackMade,
    ConditionChanged,
    DamageDealt,
    DeathSaveMade,
    EncounterEnded,
    EncounterStarted,
    Moved,
    TurnStarted,
)
from jdr.rules.dnd5e.combat.model import FEET_PER_CELL, Encounter, distance
from jdr.rules.dnd5e.data import label

CONDITIONS = {"dead": "meurt", "unconscious": "tombe inconscient", "stable": "est stabilisé"}
ACTIONS = {"dash": "fonce", "dodge": "se met en garde", "disengage": "se désengage"}

CARTE = MapSpec(width=12, height=8, walls=[(5, y) for y in range(0, 3)] + [(5, 6), (5, 7)])


def name(enc: Encounter, cid: str) -> str:
    return enc.combatants[cid].name


def narrate(enc: Encounter, e: Event) -> str | None:
    match e:
        case EncounterStarted():
            ordre = ", ".join(f"{name(enc, c)} ({enc.combatants[c].initiative})" for c in e.order)
            return f"Initiative : {ordre}"
        case TurnStarted():
            return f"\n— Round {e.round}, tour de {name(enc, e.combatant_id)}"
        case Moved():
            return f"  {name(enc, e.combatant_id)} se déplace en {e.path[-1]} ({e.cost} pi)"
        case ActionTaken() if e.action in ACTIONS:
            return f"  {name(enc, e.combatant_id)} {ACTIONS[e.action]}"
        case AttackMade():
            arme = label("items", e.weapon, e.weapon)
            quoi = "attaque d'opportunité" if e.opportunity else "attaque"
            issue = "CRITIQUE" if e.critical else "touche" if e.hit else "rate"
            return (
                f"  {name(enc, e.attacker_id)} : {quoi} sur {name(enc, e.target_id)} "
                f"({arme}) {e.natural}{e.bonus:+d} = {e.total} contre CA {e.target_ac}, {issue}"
            )
        case DamageDealt() if e.amount >= 0:
            return f"    {e.amount} dégâts, {name(enc, e.target_id)} à {e.hp_after} PV"
        case DamageDealt():
            return f"    {name(enc, e.target_id)} se relève avec {e.hp_after} PV"
        case ConditionChanged() if e.present and e.condition in CONDITIONS:
            return f"    {name(enc, e.combatant_id)} {CONDITIONS[e.condition]}"
        case DeathSaveMade():
            return (
                f"  {name(enc, e.combatant_id)} lutte contre la mort : "
                f"{e.successes} réussite(s), {e.failures} échec(s)"
            )
        case EncounterEnded():
            return "\nVictoire du groupe !" if e.winner == "party" else "\nLe groupe est vaincu."
    return None


class Partie:
    def __init__(self, seed: int) -> None:
        self.service = GameService(InMemoryEventStore())
        self.rules = Dnd5e(self.service)
        self.combat = Combat(self.service)
        self.gid = self.service.create_game("Embuscade", seed=seed).game_id
        self.seen = 0
        self._personnages()

    def _personnages(self) -> None:
        gid = self.gid
        self.service.join(gid, "p1", "Joueur 1")
        self.rules.create_character(
            gid,
            CharacterSpec(
                character_id="aria",
                player_id="p1",
                name="Aria",
                class_id="fighter",
                species_id="human",
                background_id="soldier",
                base_scores={"str": 15, "dex": 13, "con": 14, "int": 8, "wis": 12, "cha": 10},
                ability_bonus={"str": 2, "con": 1},
                class_skills=["perception", "survival"],
            ),
        )
        self.rules.create_character(
            gid,
            CharacterSpec(
                character_id="brann",
                player_id="p1",
                name="Brann",
                class_id="ranger",
                species_id="dwarf",
                background_id="criminal",
                base_scores={"str": 12, "dex": 15, "con": 14, "int": 10, "wis": 13, "cha": 8},
                ability_bonus={"dex": 2, "con": 1},
                class_skills=["perception", "survival", "nature"],
            ),
        )
        for cid, items in {
            "aria": ["chain-mail", "longsword", "shield"],
            "brann": ["leather", "longbow"],
        }.items():
            for item in items:
                self.rules.give_item(gid, cid, item)
                self.rules.equip(gid, cid, item)

    def raconter(self) -> None:
        events = self.service.store.load(self.gid)
        enc = self.combat.encounter(self.gid)
        for stored in events[self.seen :]:
            line = narrate(enc, stored.event)
            if line:
                print(line)
        self.seen = len(events)

    def debut(self) -> Encounter:
        self.seen = len(self.service.store.load(self.gid))
        enc = self.combat.start(
            self.gid,
            CARTE,
            [
                CombatantSpec(combatant_id="aria", character_id="aria", pos=(2, 4)),
                CombatantSpec(combatant_id="brann", character_id="brann", pos=(1, 5)),
                CombatantSpec(
                    combatant_id="g1", monster_id="goblin-warrior", name="gob 1", pos=(9, 3)
                ),
                CombatantSpec(
                    combatant_id="g2", monster_id="goblin-warrior", name="gob 2", pos=(10, 5)
                ),
                CombatantSpec(
                    combatant_id="g3", monster_id="goblin-warrior", name="gob 3", pos=(8, 6)
                ),
            ],
        )
        self.raconter()
        return enc


def tour_auto(p: Partie, cid: str) -> None:
    """Joue un personnage comme le ferait un joueur prudent : approcher, puis frapper."""
    enc = p.combat.encounter(p.gid)
    me = enc.combatants[cid]
    targets = enc.enemies_of(me)
    target = min(targets, key=lambda t: (distance(me.pos, t.pos), t.hp))
    for _ in range(2):
        try:
            p.combat.attack(p.gid, cid, target.combatant_id)
            break
        except CommandError:
            path = find_path(enc, me, lambda cell: distance(cell, target.pos) <= FEET_PER_CELL)
            steps = (path or [])[: me.movement_left // FEET_PER_CELL]
            if not steps:
                break
            p.combat.move(p.gid, cid, steps)
            enc = p.combat.encounter(p.gid)
            me = enc.combatants[cid]
    if not p.combat.encounter(p.gid).over:
        p.combat.end_turn(p.gid, cid)


AIDE = """Commandes : d X,Y [X,Y…] (déplacement)  a CIBLE (attaque)  sprint  esquive
  desengage  fin (fin du tour)  carte  aide"""


def tour_joueur(p: Partie, cid: str) -> None:
    print(p.combat.encounter(p.gid).render())
    while True:
        enc = p.combat.encounter(p.gid)
        if enc.over or enc.active.combatant_id != cid:
            return
        me = enc.combatants[cid]
        try:
            cmd = input(f"[{me.name} {me.hp}/{me.hp_max} PV, {me.movement_left} pi] > ").split()
        except EOFError:
            raise SystemExit(0) from None
        try:
            match cmd:
                case ["d", *cells]:
                    p.combat.move(p.gid, cid, [tuple(map(int, c.split(","))) for c in cells])  # type: ignore[misc]
                case ["a", cible]:
                    p.combat.attack(p.gid, cid, cible)
                case ["sprint"]:
                    p.combat.take_action(p.gid, cid, "dash")
                case ["esquive"]:
                    p.combat.take_action(p.gid, cid, "dodge")
                case ["desengage"]:
                    p.combat.take_action(p.gid, cid, "disengage")
                case ["fin"]:
                    p.combat.end_turn(p.gid, cid)
                case ["carte"]:
                    print(enc.render())
                case _:
                    print(AIDE)
        except (CommandError, ValueError) as exc:
            print(f"  Refusé : {exc}")
        p.raconter()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--jouer", action="store_true", help="jouer les personnages soi-même")
    parser.add_argument("--seed", type=int, default=1)
    args = parser.parse_args()

    p = Partie(args.seed)
    enc = p.debut()
    print(enc.render())
    if args.jouer:
        print(AIDE)
    while not enc.over:
        cid = enc.active.combatant_id
        (tour_joueur if args.jouer else tour_auto)(p, cid)
        p.raconter()
        enc = p.combat.encounter(p.gid)
    print(enc.render())
    total = len(p.service.store.load(p.gid))
    print(
        f"\n{total} événements ; partie rechargée identique : "
        f"{GameService(p.service.store).load(p.gid) == p.service.load(p.gid)}"
    )


if __name__ == "__main__":
    main()
