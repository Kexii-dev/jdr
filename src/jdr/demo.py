"""Démo du J1 : une partie se sauvegarde, se recharge et se rejoue à l'identique.

uv run python -m jdr.demo            # journal en mémoire
uv run python -m jdr.demo --postgres # journal dans PostgreSQL (JDR_DATABASE_URL)
"""

import argparse

from jdr.config import get_settings
from jdr.core import dice
from jdr.core.events import DiceRolled
from jdr.core.game import GameService
from jdr.core.store import EventStore, InMemoryEventStore, PostgresEventStore


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--postgres", action="store_true", help="utiliser PostgreSQL")
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args()

    store: EventStore
    if args.postgres:
        pg = PostgresEventStore(get_settings().database_url)
        pg.migrate()
        store = pg
    else:
        store = InMemoryEventStore()

    service = GameService(store)
    state = service.create_game("La crypte oubliée", seed=args.seed)
    gid = state.game_id
    service.join(gid, "p1", "Aria")
    service.join(gid, "p2", "Borin")
    for roller, expr, why in [
        ("p1", "1d20+3", "initiative"),
        ("p2", "1d20+1", "initiative"),
        ("p1", "2d20kh1+5", "attaque avec avantage"),
        ("p1", "1d8+3", "dégâts"),
    ]:
        state = service.roll(gid, roller, expr, why)
        r = state.last_roll
        assert r is not None
        print(f"{state.players[roller].name:6} {why:22} {r.expression:10} {r.rolls} -> {r.total}")

    reloaded = service.load(gid)
    print(f"\nPartie {gid} : {reloaded.version} événements enregistrés.")
    print("État rechargé identique :", reloaded == state)

    # Rejouer les tirages depuis la graine redonne exactement les mêmes résultats.
    logged = [s.event for s in store.load(gid) if isinstance(s.event, DiceRolled)]
    rerolled = [dice.roll(e.expression, seed=args.seed, index=i) for i, e in enumerate(logged)]
    print("Même graine, mêmes tirages :", [r.total for r in rerolled] == [e.total for e in logged])


if __name__ == "__main__":
    main()
