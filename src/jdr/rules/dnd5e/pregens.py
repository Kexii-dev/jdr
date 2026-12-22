"""Personnages prétirés et rencontre d'exemple (démos et premier test au salon)."""

from jdr.ext import pregen_kit
from jdr.rules.creation import STARTING_PURSE, in_play
from jdr.rules.dnd5e.combat import Combat, CombatantSpec, MapSpec
from jdr.rules.dnd5e.combat.model import Encounter
from jdr.rules.dnd5e.commands import CharacterSpec, Dnd5e
from jdr.rules.dnd5e.state import system_state
from jdr.rules.trade import give_money

PREGENS = [
    (
        CharacterSpec(
            character_id="aria",
            name="Aria",
            gender="f",
            class_id="fighter",
            species_id="human",
            background_id="soldier",
            base_scores={"str": 15, "dex": 13, "con": 14, "int": 8, "wis": 12, "cha": 10},
            ability_bonus={"str": 2, "con": 1},
            class_skills=["perception", "survival"],
        ),
        ["chain-mail", "longsword", "shield"],
    ),
    (
        CharacterSpec(
            character_id="brann",
            name="Brann",
            gender="m",
            class_id="ranger",
            species_id="dwarf",
            background_id="criminal",
            base_scores={"str": 12, "dex": 15, "con": 14, "int": 10, "wis": 13, "cha": 8},
            ability_bonus={"dex": 2, "con": 1},
            class_skills=["perception", "survival", "nature"],
        ),
        ["leather", "longbow", "shortsword"],
    ),
]

STARTING_POTION = "potion-of-healing"
STARTING_MONEY = 1500  # 15 po, en pièces de cuivre
AMBUSH_MAP = MapSpec(width=12, height=8, walls=[(5, 0), (5, 1), (5, 2), (5, 6), (5, 7)])


def create_pregens(rules: Dnd5e, game_id: str, owner: str | None = None) -> None:
    existing = system_state(rules.service.load(game_id)).characters
    for spec, items in PREGENS:
        if spec.character_id in existing:
            continue
        rules.create_character(game_id, spec.model_copy(update={"player_id": owner}))
        for item in items:
            rules.give_item(game_id, spec.character_id, item)
            if item != "shortsword":
                rules.equip(game_id, spec.character_id, item)
        rules.give_item(game_id, spec.character_id, STARTING_POTION)
        give_money(rules.service, game_id, spec.character_id, STARTING_MONEY, STARTING_PURSE)
        give, equip = pregen_kit(rules.service.load(game_id), "dnd5e", spec.character_id)
        for item, qty in give:
            rules.give_item(game_id, spec.character_id, item, qty)
        for item in equip:
            rules.equip(game_id, spec.character_id, item)


def start_ambush(combat: Combat, game_id: str) -> Encounter:
    state = combat.service.load(game_id)
    party = [c for c in in_play(system_state(state).characters.values()) if c.hp > 0]
    starts = [(2, 4), (1, 5), (1, 3), (2, 6), (0, 4), (0, 6)]
    return combat.start(
        game_id,
        AMBUSH_MAP,
        [
            *(
                CombatantSpec(combatant_id=c.character_id, character_id=c.character_id, pos=pos)
                for c, pos in zip(party, starts, strict=False)
            ),
            CombatantSpec(
                combatant_id="g1", monster_id="goblin-warrior", name="Gobelin 1", pos=(9, 3)
            ),
            CombatantSpec(
                combatant_id="g2", monster_id="goblin-warrior", name="Gobelin 2", pos=(10, 5)
            ),
            CombatantSpec(
                combatant_id="g3", monster_id="goblin-warrior", name="Gobelin 3", pos=(8, 6)
            ),
        ],
    )
