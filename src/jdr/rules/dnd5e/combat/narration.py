"""Narration en français des événements de combat (journal de la TV et démo)."""

from jdr.core.events import Event
from jdr.rules.dnd5e.combat.events import (
    ActionTaken,
    AttackMade,
    ConditionChanged,
    DamageDealt,
    DeathSaveMade,
    EncounterEnded,
    EncounterStarted,
    Moved,
    PressureChanged,
    TurnStarted,
    WeaponJammed,
)
from jdr.rules.dnd5e.combat.model import Encounter
from jdr.rules.dnd5e.data import label
from jdr.rules.dnd5e.events import Healed, LevelGained, XpGained
from jdr.rules.dnd5e.features import FEATURES
from jdr.rules.gadgets import GadgetUsed

CONDITIONS = {"dead": "meurt", "unconscious": "tombe inconscient", "stable": "est stabilisé"}
ACTIONS = {
    "dash": "fonce",
    "dodge": "se met en garde",
    "disengage": "se désengage",
    "clear": "remet son arme en état",
    "pressurize": "branche une cellule de vapeur sur son armure",
}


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
        case PressureChanged() if e.reason == "overheat":
            return f"    L'armure de {name(enc, e.combatant_id)} surchauffe : la soupape lâche !"
        case PressureChanged() if e.reason == "tick" and e.pressure == 0:
            return f"    L'armure de {name(enc, e.combatant_id)} n'a plus de pression."
        case GadgetUsed():
            arme = label("items", e.item_id, e.item_id)
            panne = " — panne !" if e.broke else ""
            cible = f" sur {name(enc, e.target_id)}" if e.target_id in enc.combatants else ""
            return f"  {name(enc, e.character_id)} utilise : {arme}{cible}{panne}"
        case WeaponJammed() if e.jammed:
            arme = label("items", e.weapon, e.weapon)
            return f"    {arme} de {name(enc, e.combatant_id)} s'enraye !"
        case DamageDealt() if e.amount >= 0:
            return f"    {e.amount} dégâts, {name(enc, e.target_id)} à {e.hp_after} PV"
        case DamageDealt():
            return f"    {name(enc, e.target_id)} se relève avec {e.hp_after} PV"
        case ConditionChanged() if e.present and e.condition in CONDITIONS:
            return f"    {name(enc, e.combatant_id)} {CONDITIONS[e.condition]}"
        case Healed() if e.character_id in enc.combatants:
            item = FEATURES[e.source].label if e.source in FEATURES else label("items", e.source)
            return f"  {name(enc, e.character_id)} : {item}, +{e.amount} PV ({e.hp_after} PV)"
        case XpGained() if e.character_id in enc.combatants:
            return f"  {name(enc, e.character_id)} gagne {e.amount} XP"
        case LevelGained() if e.character_id in enc.combatants:
            return f"  {name(enc, e.character_id)} passe au niveau {e.level} !"
        case DeathSaveMade():
            return (
                f"  {name(enc, e.combatant_id)} lutte contre la mort : "
                f"{e.successes} réussite(s), {e.failures} échec(s)"
            )
        case EncounterEnded():
            return "\nVictoire du groupe !" if e.winner == "party" else "\nLe groupe est vaincu."
    return None
