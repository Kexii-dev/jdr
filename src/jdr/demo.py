"""Démos en ligne de commande.

uv run python -m jdr.demo                 # J2 : création de personnages, jets, inventaire
uv run python -m jdr.demo --postgres      # idem, journal dans PostgreSQL
uv run python -m jdr.demo --journal       # J1 : replay du journal et des dés
"""

import argparse

from jdr.config import get_settings
from jdr.core import dice
from jdr.core.events import DiceRolled
from jdr.core.game import GameService
from jdr.core.store import EventStore, InMemoryEventStore, PostgresEventStore
from jdr.i18n import t
from jdr.rules.dnd5e import CharacterSpec, Dnd5e
from jdr.rules.dnd5e.character import Character
from jdr.rules.dnd5e.data import label, srd
from jdr.rules.dnd5e.events import CheckMade
from jdr.rules.dnd5e.rules import ABILITIES


def item_name(item_id: str) -> str:
    item = srd().item(item_id)
    return label("items", item_id, item.name if item else None)


def fiche(c: Character) -> str:
    scores = "  ".join(
        f"{label('abilities', a)[:3].upper()} {c.score(a)} ({c.mod(a):+d})" for a in ABILITIES
    )
    skills = ", ".join(label("skills", s) for s in sorted(c.skills))
    stuff = ", ".join(
        f"{item_name(i.item_id)}"
        f"{' x' + str(i.quantity) if i.quantity > 1 else ''}{' (équipé)' if i.equipped else ''}"
        for i in c.inventory.values()
    )
    return (
        f"{c.name} — {label('species', c.species_id)} {label('classes', c.class_id)} niveau "
        f"{c.level}, {label('backgrounds', c.background_id).lower()}\n"
        f"  PV {c.hp}/{c.hp_max}   CA {c.armor_class}   Vitesse {c.speed} pi   "
        f"Maîtrise +{c.proficiency}   Perception passive {c.passive_perception}\n"
        f"  {scores}\n"
        f"  Compétences : {skills}\n"
        f"  Inventaire : {stuff or '—'}"
    )


def jet(c: Character, r: CheckMade) -> str:
    ability = label("abilities", r.ability)
    if r.kind == "save":
        what = t("dnd5e.check.save", ability=ability)
    elif r.skill:
        what = t("dnd5e.check.skill", skill=label("skills", r.skill), ability=ability)
    else:
        what = t("dnd5e.check.ability", ability=ability)
    verdict = ""
    if r.success is not None:
        outcome = t("dnd5e.check.success" if r.success else "dnd5e.check.failure")
        verdict = f" contre DD {r.dc} : {outcome}"
    return f"{c.name:9} {what:32} d20={r.natural:2} {r.bonus:+d} = {r.total:2}{verdict}"


def demo_personnages(store: EventStore, seed: int) -> None:
    service = GameService(store)
    rules = Dnd5e(service)
    gid = service.create_game("La crypte oubliée", seed=seed).game_id
    service.join(gid, "p1", "David")
    service.join(gid, "p2", "Invité")

    rules.create_character(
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
    rules.create_character(
        gid,
        CharacterSpec(
            character_id="elandril",
            player_id="p2",
            name="Elandril",
            class_id="wizard",
            species_id="elf",
            background_id="sage",
            base_scores={"str": 8, "dex": 14, "con": 13, "int": 15, "wis": 12, "cha": 10},
            ability_bonus={"int": 2, "con": 1},
            class_skills=["investigation", "medicine"],
        ),
    )
    for item, qty in [
        ("chain-mail", 1),
        ("longsword", 1),
        ("shield", 1),
        ("javelin", 4),
        ("torch", 3),
    ]:
        rules.give_item(gid, "aria", item, qty)
    for item in ("chain-mail", "longsword", "shield"):
        rules.equip(gid, "aria", item)
    for item, qty in [("quarterstaff", 1), ("dagger", 2)]:
        rules.give_item(gid, "elandril", item, qty)

    for cid in ("aria", "elandril"):
        print(fiche(rules.character(gid, cid)), end="\n\n")

    aria, elandril = rules.character(gid, "aria"), rules.character(gid, "elandril")
    print(jet(aria, rules.check(gid, "aria", skill="athletics", dc=12)))
    print(jet(elandril, rules.check(gid, "elandril", skill="arcana", dc=15)))
    print(jet(elandril, rules.check(gid, "elandril", skill="stealth", advantage="advantage")))
    print(jet(aria, rules.saving_throw(gid, "aria", "con", dc=13)))
    print(
        jet(elandril, rules.saving_throw(gid, "elandril", "str", dc=13, advantage="disadvantage"))
    )

    reloaded = GameService(store).load(gid)
    print(
        f"\n{reloaded.version} événements ; partie rechargée identique : "
        f"{reloaded == service.load(gid)}"
    )


def demo_journal(store: EventStore, seed: int) -> None:
    service = GameService(store)
    state = service.create_game("La crypte oubliée", seed=seed)
    gid = state.game_id
    service.join(gid, "p1", "Aria")
    for expr in ("1d20+3", "2d20kh1+5", "1d8+3"):
        state = service.roll(gid, "p1", expr)
        r = state.last_roll
        assert r is not None
        print(f"{r.expression:10} {r.rolls} -> {r.total}")
    print("État rechargé identique :", service.load(gid) == state)
    logged = [s.event for s in store.load(gid) if isinstance(s.event, DiceRolled)]
    rerolled = [dice.roll(e.expression, seed=seed, index=i) for i, e in enumerate(logged)]
    print("Même graine, mêmes tirages :", [r.total for r in rerolled] == [e.total for e in logged])


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--postgres", action="store_true", help="utiliser PostgreSQL")
    parser.add_argument("--journal", action="store_true", help="démo du J1")
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args()

    store: EventStore
    if args.postgres:
        pg = PostgresEventStore(get_settings().database_url)
        pg.migrate()
        store = pg
    else:
        store = InMemoryEventStore()
    (demo_journal if args.journal else demo_personnages)(store, args.seed)


if __name__ == "__main__":
    main()
