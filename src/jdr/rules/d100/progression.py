"""Expérience et progression d100 : on gagne de l'XP, puis on la dépense librement.

Pas de niveaux : chaque survivant d'un combat gagné reçoit l'XP des créatures
abattues, le MJ récompense le reste, et le joueur choisit sur son téléphone
où l'investir. Monter un rang de compétence coûte 100 XP par rang visé ; +5 à
une caractéristique coûte 100 XP, puis 50 de plus à chaque achat suivant, trois
fois au plus. Plus de Force, d'Endurance ou de Volonté donne plus de blessures.
"""

from jdr.rules.d100.character import Character
from jdr.rules.d100.events import Advanced
from jdr.rules.d100.rules import MAX_RANK, SKILLS

SKILL_COST = 100
CHARACTERISTIC_STEP = 5
CHARACTERISTIC_BASE_COST = 100
CHARACTERISTIC_EXTRA_COST = 50
MAX_CHARACTERISTIC_ADVANCES = 3


def wounds_for(characteristics: dict[str, int]) -> int:
    """Seuil de blessures : la carrure et le cran comptent, l'endurance deux fois."""
    c = characteristics
    return c["str"] // 10 + 2 * (c["end"] // 10) + c["wil"] // 10


def skill_cost(c: Character, skill: str) -> int | None:
    rank = c.skills.get(skill, 0)
    return None if rank >= MAX_RANK else SKILL_COST * (rank + 1)


def characteristic_cost(c: Character, characteristic: str) -> int | None:
    done = c.advances.get(characteristic, 0)
    if done >= MAX_CHARACTERISTIC_ADVANCES:
        return None
    return CHARACTERISTIC_BASE_COST + CHARACTERISTIC_EXTRA_COST * done


def advance_event(c: Character, kind: str, key: str) -> Advanced | None:
    """L'événement d'un achat d'XP, ou None si l'achat est impossible."""
    if kind == "skill" and key in SKILLS:
        cost = skill_cost(c, key)
        if cost is None or cost > c.xp:
            return None
        return Advanced(character_id=c.character_id, kind="skill", key=key, cost=cost)
    if kind == "characteristic" and key in c.characteristics:
        cost = characteristic_cost(c, key)
        if cost is None or cost > c.xp:
            return None
        raised = {**c.characteristics, key: c.characteristics[key] + CHARACTERISTIC_STEP}
        gain = wounds_for(raised) - wounds_for(c.characteristics)
        return Advanced(
            character_id=c.character_id, kind="characteristic", key=key, cost=cost, wounds_gain=gain
        )
    return None
