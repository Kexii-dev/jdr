"""Personnages prêts à jouer pour le système d100."""

from jdr.core.identity import Gender
from jdr.ext import pregen_kit
from jdr.rules.creation import STARTING_PURSE
from jdr.rules.d100.commands import D100, build_spec
from jdr.rules.d100.data import catalog
from jdr.rules.d100.state import system_state
from jdr.rules.trade import give_money

# (identifiant, nom, genre, origine, vocation, caractéristiques de base)
PREGENS: list[tuple[str, str, Gender, str, str, dict[str, int]]] = [
    (
        "edda",
        "Edda Brisefer",
        "f",
        "highlands",
        "sellsword",
        {"str": 38, "agi": 34, "end": 36, "per": 30, "int": 25, "wil": 31, "pre": 28},
    ),
    (
        "anselme",
        "Frère Anselme",
        "m",
        "cloister",
        "inquisitor",
        {"str": 28, "agi": 33, "end": 30, "per": 34, "int": 33, "wil": 38, "pre": 30},
    ),
    (
        "tiphaine",
        "Tiphaine la Grise",
        "f",
        "fenlands",
        "bonesetter",
        {"str": 26, "agi": 30, "end": 33, "per": 35, "int": 38, "wil": 33, "pre": 29},
    ),
    (
        "jasse",
        "Jasse",
        "m",
        "lowcity",
        "cutpurse",
        {"str": 27, "agi": 40, "end": 29, "per": 35, "int": 30, "wil": 28, "pre": 33},
    ),
]


STARTING_MONEY = 20  # sous


def create_pregens(rules: D100, game_id: str) -> None:
    existing = system_state(rules.service.load(game_id)).characters
    data = catalog()
    for cid, name, gender, origin, vocation, base in PREGENS:
        if cid in existing:
            continue
        rules.create_character(
            game_id, build_spec(cid, name, origin, vocation, base, gender=gender)
        )
        voc = data.vocations[vocation]
        for item, qty in voc.kit:
            rules.give_item(game_id, cid, item, qty)
        for item in voc.equip:
            rules.equip(game_id, cid, item)
        give_money(rules.service, game_id, cid, STARTING_MONEY, STARTING_PURSE)
        give, equip = pregen_kit(rules.service.load(game_id), "d100", cid)
        for item, qty in give:
            rules.give_item(game_id, cid, item, qty)
        for item in equip:
            rules.equip(game_id, cid, item)
