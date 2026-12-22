"""Caractéristiques d'un objet du 5e, lues avant de l'acheter ou de le vendre.

On ne montre que ce que le moteur applique vraiment : une propriété du SRD
sans effet en jeu (polyvalente, lourde…) tromperait l'acheteur.
"""

from jdr.rules.dnd5e.character import Character
from jdr.rules.dnd5e.combat.model import DEFLATED_SLOW, FEET_PER_CELL
from jdr.rules.dnd5e.data import ArmorData, WeaponData, label, srd
from jdr.rules.gadgets import CELL, gadgets, help_text
from jdr.rules.system import Fact, fact

DAMAGE_TYPES = {"slashing": "tranchants", "piercing": "perforants", "bludgeoning": "contondants"}
WEAPON_KINDS = {
    ("simple", "melee"): "Arme courante de corps à corps",
    ("simple", "ranged"): "Arme courante à distance",
    ("martial", "melee"): "Arme de guerre de corps à corps",
    ("martial", "ranged"): "Arme de guerre à distance",
}
ARMOR_KINDS = {
    "light": "Armure légère",
    "medium": "Armure intermédiaire",
    "heavy": "Armure lourde",
    "shield": "Bouclier",
}


def _feet(feet: int) -> str:
    cells = feet // FEET_PER_CELL
    return f"{feet} pi ({cells} case{'s' if cells > 1 else ''})"


def _weapon(w: WeaponData, c: Character | None) -> list[Fact]:
    facts = [fact("Type", WEAPON_KINDS.get((w.category, w.kind), "Arme"))]
    if w.kind == "ranged":
        ability = "Dextérité"
    elif "finesse" in w.properties:
        ability = "Force ou Dextérité (la meilleure)"
    else:
        ability = "Force"
    if w.damage:
        kind = DAMAGE_TYPES.get(w.damage_type or "", "")
        facts.append(fact("Dégâts", f"{w.damage} {kind}".strip()))
    facts.append(fact("Attaque et dégâts", f"+ {ability}"))
    if w.kind == "melee":
        facts.append(fact("Allonge", _feet(10 if "reach" in w.properties else 5)))
    if w.normal_range is not None:
        name = "Portée" if w.kind == "ranged" else "Portée de lancer"
        facts.append(fact(name, _feet(w.normal_range)))
        if w.long_range is not None and w.long_range > w.normal_range:
            facts.append(fact("Portée longue", f"{_feet(w.long_range)}, avec désavantage"))
    if w.ammo:
        facts.append(fact("Munitions", label("items", w.ammo, w.ammo)))
    if w.misfire:
        facts.append(fact("Défaut", "s'enraye sur un 1 naturel"))
    if c is not None:
        known = w.category in srd().classes[c.class_id].weapons
        facts.append(
            fact(
                f"Maîtrisée par {c.name}",
                f"oui (+{c.proficiency} à l'attaque)"
                if known
                else "non (pas de bonus de maîtrise)",
            )
        )
    return facts


def _armor(a: ArmorData) -> list[Fact]:
    facts = [fact("Type", ARMOR_KINDS.get(a.category, "Armure"))]
    if a.category == "shield":
        facts.append(fact("CA", f"+{a.base_ac}"))
    elif a.add_dex:
        cap = f" (+{a.max_dex} au plus)" if a.max_dex is not None else ""
        facts.append(fact("CA", f"{a.base_ac} + Dextérité{cap}"))
    else:
        facts.append(fact("CA", str(a.base_ac)))
    if a.pressure:
        facts += [
            fact("Sous pression", f"+{a.boost} dégâts au contact"),
            fact("Autonomie", f"{a.pressure} rounds par cellule de vapeur"),
            fact("À plat", f"-{DEFLATED_SLOW} pi de vitesse"),
        ]
    return facts


def item_facts(item_id: str, c: Character | None) -> list[Fact]:
    data = srd()
    if (weapon := data.weapons.get(item_id)) is not None:
        return _weapon(weapon, c)
    if (armor := data.armor.get(item_id)) is not None:
        return _armor(armor)
    if (potion := data.consumables.get(item_id)) is not None:
        return [
            fact("Type", "Potion, à usage unique"),
            fact("Effet", f"rend {potion.dice} PV"),
            fact("En combat", "action bonus, sur toi ou un allié au contact"),
        ]
    if (gadget := gadgets("dnd5e").get(item_id)) is not None:
        facts = [fact("Description", help_text(gadget))]
        if gadget.effect == "flame":
            facts.append(fact("Dégâts", f"{gadget.power} de feu"))
            facts.append(fact("Sauvegarde", f"Dextérité DD {gadget.dc} (moitié des dégâts)"))
        elif gadget.effect == "shield":
            facts.append(fact("CA", f"+{gadget.power}"))
        else:
            facts.append(fact("Soin", f"{gadget.power} PV"))
        return facts
    if item_id == CELL:
        return [fact("Usage", "alimente les gadgets et les armures à vapeur")]
    if users := [w for w in data.weapons.values() if w.ammo == item_id]:
        names = ", ".join(label("items", w.id, w.name) for w in users)
        return [fact("Type", "Munitions"), fact("Pour", names)]
    gear = data.gear.get(item_id)
    if gear is not None and gear.category == "ammunition":
        return [fact("Type", "Munitions")]
    return []
