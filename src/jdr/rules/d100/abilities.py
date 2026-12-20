"""Talents de vocation qui soignent le corps ou l'esprit, avec leurs utilisations limitées.

La rebouteuse remet les os sans rien consommer ; l'inquisiteur prie pour chasser l'effroi.
Leurs utilisations reviennent au repos.
"""

from dataclasses import dataclass
from typing import Literal

from jdr.rules.d100.character import Character

Effect = Literal["wounds", "dread"]


@dataclass(frozen=True)
class Talent:
    talent_id: str
    label: str
    vocation: str
    skill: str
    effect: Effect
    reach: int  # en cases ; 0 : soi-même seulement
    uses: int  # par repos
    help: str


TALENTS: dict[str, Talent] = {
    t.talent_id: t
    for t in (
        Talent(
            "mend",
            "Remettre les os",
            "bonesetter",
            "medicine",
            "wounds",
            1,
            2,
            "Ton action, au contact : test de Médecine sans rien consommer. "
            "Réussite : 1 Blessure rendue, plus 1 par marge.",
        ),
        Talent(
            "prayer",
            "Prière de garde",
            "inquisitor",
            "resolve",
            "dread",
            2,
            1,
            "Ton action, jusqu'à 2 cases : test de Résolution. "
            "Réussite : 1 point d'Effroi chassé, plus 1 par marge.",
        ),
    )
}


def talents_of(c: Character) -> list[Talent]:
    return [t for t in TALENTS.values() if t.vocation == c.vocation]


def remaining(c: Character, talent: Talent) -> int:
    return max(0, talent.uses - c.spent.get(talent.talent_id, 0))


def uses_label(c: Character, talent: Talent) -> str:
    left = remaining(c, talent)
    return f"{left} utilisation{'s' if left > 1 else ''}"


def rest_wounds(c: Character) -> int:
    """Blessures rendues par une nuit de repos : le dixième de l'Endurance, au moins 1."""
    return max(1, c.characteristics["end"] // 10)
