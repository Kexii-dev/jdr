"""Caractéristiques d'un objet du d100, lues avant de l'acheter ou de le vendre."""

from jdr.i18n import t
from jdr.rules.d100.combat.engine import PARRY_BONUS
from jdr.rules.d100.combat.model import DEFLATED_SLOW
from jdr.rules.d100.data import Armor, Weapon, catalog
from jdr.rules.gadgets import CELL, gadgets, help_text
from jdr.rules.system import Fact, fact

ZONES = {"head": "tête", "torso": "torse", "arms": "bras", "legs": "jambes"}


def _name(kind: str, item_id: str) -> str:
    return t(f"d100.{kind}.{item_id}")


def _weapon(w: Weapon) -> list[Fact]:
    melee = w.skill == "melee"
    facts = [
        fact("Type", "Arme de corps à corps" if melee else "Arme à distance"),
        fact("Dégâts", f"{w.damage} + bonus de Force" if melee else str(w.damage)),
        fact("Portée", "au contact" if w.reach == 1 else f"{w.reach} cases"),
        fact("Compétence", _name("skills", w.skill)),
    ]
    if w.ammo:
        facts.append(fact("Munitions", _name("items", w.ammo)))
    notes = [f"+{PARRY_BONUS} pour parer"] if "parry" in w.qualities else []
    for quality in w.qualities:
        key = f"d100.help.qualities.{quality}"
        if (text := t(key)) != key:
            notes.append(text)
    return [*facts, *(fact("Particularité", n) for n in notes)]


def _armor(a: Armor) -> list[Fact]:
    facts = [
        fact("Type", "Armure"),
        fact("Protection", f"{a.protection} par coup reçu"),
        fact("Couvre", ", ".join(ZONES[z] for z in a.covers)),
    ]
    if a.pressure:
        facts += [
            fact("Sous pression", f"+{a.boost} en Force"),
            fact("Autonomie", f"{a.pressure} rounds par cellule de vapeur"),
            fact("À plat", f"-{DEFLATED_SLOW} cases de déplacement"),
        ]
    return facts


def item_facts(item_id: str) -> list[Fact]:
    data = catalog()
    if (weapon := data.weapons.get(item_id)) is not None:
        return _weapon(weapon)
    if (armor := data.armor.get(item_id)) is not None:
        return _armor(armor)
    if (effect := data.consumables.get(item_id)) is not None:
        if effect.skill is not None:
            skill = _name("skills", effect.skill)
            what = f"test de {skill} : soigne 1 blessure + la marge"
        elif effect.heal is not None:
            what = f"soigne {effect.heal} blessures"
        else:
            what = f"retire {effect.calm} d'effroi"
        return [fact("Type", "Objet à usage unique"), fact("Effet", what)]
    if (gadget := gadgets("d100").get(item_id)) is not None:
        facts = [fact("Description", help_text(gadget))]
        if gadget.effect == "flame":
            facts.append(fact("Dégâts", f"{gadget.power}, ignore l'armure"))
        elif gadget.effect == "shield":
            facts.append(fact("Protection", f"+{gadget.power} partout"))
        else:
            facts.append(fact("Soin", f"{gadget.power} blessures"))
        return facts
    if item_id == CELL:
        return [fact("Usage", "alimente les gadgets et les armures à vapeur")]
    if users := [i for i, w in data.weapons.items() if w.ammo == item_id]:
        names = ", ".join(_name("items", i) for i in users)
        return [fact("Type", "Munitions"), fact("Pour", names)]
    return []
