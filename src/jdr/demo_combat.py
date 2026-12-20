"""Démo du J3 : un combat sur grille, 2 personnages contre 3 gobelins.

uv run python -m jdr.demo_combat            # les personnages jouent seuls
uv run python -m jdr.demo_combat --jouer    # tu joues les personnages
"""

import argparse

from jdr.core.game import CommandError, GameService
from jdr.core.store import InMemoryEventStore
from jdr.rules.dnd5e import Dnd5e
from jdr.rules.dnd5e.combat import Combat
from jdr.rules.dnd5e.combat.engine import find_path
from jdr.rules.dnd5e.combat.model import FEET_PER_CELL, Encounter, distance
from jdr.rules.dnd5e.combat.narration import narrate
from jdr.rules.dnd5e.pregens import create_pregens, start_ambush


class Partie:
    def __init__(self, seed: int) -> None:
        self.service = GameService(InMemoryEventStore())
        self.rules = Dnd5e(self.service)
        self.combat = Combat(self.service)
        self.gid = self.service.create_game("Embuscade", seed=seed).game_id
        self.seen = 0
        self._personnages()

    def _personnages(self) -> None:
        self.service.join(self.gid, "p1", "Joueur 1")
        create_pregens(self.rules, self.gid, owner="p1")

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
        enc = start_ambush(self.combat, self.gid)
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
