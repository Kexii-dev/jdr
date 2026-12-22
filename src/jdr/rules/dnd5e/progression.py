"""Expérience et montée de niveau (règles SRD 5.2).

Les points d'expérience viennent des monstres vaincus (partagés entre les
survivants) et des récompenses du MJ. Le niveau monte tout seul au seuil :
on gagne les PV moyens du dé de vie plus le modificateur de Constitution, et
le bonus de maîtrise suit le niveau.
"""

from jdr.core.events import Event
from jdr.rules.dnd5e.character import Character
from jdr.rules.dnd5e.data import srd
from jdr.rules.dnd5e.events import LevelGained, XpGained

# XP totale à atteindre pour chaque niveau (index 0 = niveau 1).
XP_THRESHOLDS = [
    0, 300, 900, 2700, 6500, 14000, 23000, 34000, 48000, 64000,
    85000, 100000, 120000, 140000, 165000, 195000, 225000, 265000, 305000, 355000,
]  # fmt: skip
MAX_LEVEL = len(XP_THRESHOLDS)


def level_for(xp: int) -> int:
    return sum(1 for threshold in XP_THRESHOLDS if xp >= threshold)


def next_threshold(level: int) -> int | None:
    return XP_THRESHOLDS[level] if level < MAX_LEVEL else None


def toughness(species_id: str) -> int:
    """Ténacité naine : 1 PV de plus par niveau."""
    return 1 if species_id == "dwarf" else 0


def hp_per_level(c: Character) -> int:
    """PV gagnés à chaque niveau : moyenne du dé de vie (arrondie au-dessus) + Con."""
    die = srd().classes[c.class_id].hit_die
    return max(1, die // 2 + 1 + c.mod("con")) + toughness(c.species_id)


def xp_events(c: Character, amount: int, reason: str) -> list[Event]:
    if amount <= 0:
        return []
    total = c.xp + amount
    events: list[Event] = [
        XpGained(character_id=c.character_id, amount=amount, total=total, reason=reason)
    ]
    gain = hp_per_level(c)
    for level in range(c.level + 1, level_for(total) + 1):
        events.append(LevelGained(character_id=c.character_id, level=level, hp_gain=gain))
    return events
