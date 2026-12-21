"""Le combat d100 raconté ligne à ligne, pour le journal de la TV."""

from jdr.core.events import Event
from jdr.rules.d100.abilities import TALENTS
from jdr.rules.d100.combat.events import (
    AttackResolved,
    EncounterEnded,
    FighterDown,
    PressureChanged,
    StanceTaken,
    TurnStarted,
    WeaponDrawn,
)
from jdr.rules.d100.combat.model import Encounter
from jdr.rules.d100.data import catalog
from jdr.rules.d100.events import DreadEased, Healed, ItemUsed, TalentUsed
from jdr.rules.d100.views import label
from jdr.rules.gadgets import CELL, GadgetUsed

ZONES = {"head": "à la tête", "arms": "au bras", "torso": "au torse", "legs": "à la jambe"}
DEFENCES = {"dodge": "esquive", "parry": "pare"}
STANCES = {
    "aim": "prend le temps de viser",
    "defend": "se met en garde",
    "run": "court",
    "reload": "recharge son arme",
    "pressurize": "branche une cellule de vapeur sur son armure",
}


def narrate(enc: Encounter, e: Event) -> str | None:
    def name(fid: str) -> str:
        f = enc.fighters.get(fid)
        return f.name if f else fid

    match e:
        case ItemUsed() if e.item_id == CELL:
            return None
        case GadgetUsed():
            item = label("items", e.item_id)
            broke = " Il tombe en panne !" if e.broke else ""
            return f"{name(e.character_id)} utilise : {item}.{broke}"
        case AttackResolved() if e.weapon not in catalog().weapons:
            return f"  Les flammes lèchent {name(e.target_id)} : {e.damage} blessures."
        case ItemUsed():
            item = label("items", e.item_id)
            if e.target_id == e.character_id:
                return f"  {name(e.character_id)} utilise : {item}"
            return f"  {name(e.character_id)} utilise {item} sur {name(e.target_id)}"
        case TalentUsed():
            talent = TALENTS[e.talent_id].label
            if e.target_id == e.character_id:
                return f"  {name(e.character_id)} : {talent}"
            return f"  {name(e.character_id)} : {talent} sur {name(e.target_id)}"
        case Healed():
            return f"    {name(e.character_id)} : +{e.amount} blessure(s), à {e.wounds_after}"
        case DreadEased():
            return f"    {name(e.character_id)} : effroi -{e.amount}"
        case TurnStarted():
            return f"— Round {e.round}, tour de {name(e.fighter_id)}"
        case StanceTaken():
            return f"{name(e.fighter_id)} {STANCES[e.stance]}."
        case PressureChanged() if e.reason == "overheat":
            return f"  L'armure de {name(e.fighter_id)} surchauffe : la soupape lâche !"
        case PressureChanged() if e.reason == "tick" and e.pressure == 0:
            return f"  L'armure de {name(e.fighter_id)} n'a plus de pression."
        case WeaponDrawn():
            return f"{name(e.fighter_id)} prend en main : {label('items', e.weapon)}."
        case AttackResolved():
            a, d = name(e.attacker_id), name(e.target_id)
            line = f"{a} attaque {d} : {e.roll} pour {e.target_value}"
            if e.jammed:
                return f"{line}, et l'arme s'enraye !"
            if not e.success:
                return f"{line}, raté."
            if e.defence != "none" and not e.hit:
                return f"{line}, mais {d} {DEFENCES[e.defence]} ({e.defence_roll})."
            if not e.hit:
                return f"{line}, sans effet."
            zone = ZONES.get(e.location or "", "")
            if e.damage == 0:
                return f"{line}, touché {zone} mais l'armure tient."
            return f"{line}, touché {zone} : {e.damage} blessures."
        case FighterDown():
            if e.injury is not None:
                end = " Mort." if e.dead else ""
                return f"{name(e.fighter_id)} s'effondre : {e.injury.name}.{end}"
            return f"{name(e.fighter_id)} est tué."
        case EncounterEnded():
            return "Victoire du groupe !" if e.winner == "party" else "Le groupe est vaincu."
    return None
