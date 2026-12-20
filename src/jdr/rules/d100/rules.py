"""Cœur du système d100 : jet sous la valeur, marges, doubles.

Un test se fait au d100 (1 à 100) contre une valeur cible de 1 à 100 :
caractéristique, plus le palier de compétence, plus la difficulté. On réussit
si le dé est inférieur ou égal à la cible. La marge compare les dizaines du
dé et de la cible : elle mesure l'ampleur de la réussite ou de l'échec.
"""

from dataclasses import dataclass
from typing import Literal

CHARACTERISTICS = ("str", "agi", "end", "per", "int", "wil", "pre")

# Chaque compétence s'appuie sur une caractéristique.
SKILLS: dict[str, str] = {
    "melee": "str",
    "athletics": "str",
    "ranged": "agi",
    "dodge": "agi",
    "stealth": "agi",
    "sleight": "agi",
    "stamina": "end",
    "awareness": "per",
    "search": "per",
    "survival": "per",
    "lore": "int",
    "medicine": "int",
    "craft": "int",
    "resolve": "wil",
    "occult": "wil",
    "persuade": "pre",
    "intimidate": "pre",
    "deceive": "pre",
}

Difficulty = Literal["trivial", "easy", "routine", "normal", "hard", "harsh", "dire"]
DIFFICULTIES: dict[str, int] = {
    "trivial": 30,
    "easy": 20,
    "routine": 10,
    "normal": 0,
    "hard": -10,
    "harsh": -20,
    "dire": -30,
}

RANK_BONUS = 10  # par palier de compétence (1 à 3)
MAX_RANK = 3
UNTRAINED = -20  # compétence jamais apprise
AUTO_SUCCESS = 5  # 01-05 : toujours une réussite
AUTO_FAILURE = 96  # 96-00 : toujours un échec


def clamp(target: int) -> int:
    return max(1, min(100, target))


@dataclass(frozen=True)
class Outcome:
    roll: int
    target: int
    success: bool
    margin: int  # > 0 : marge de réussite ; < 0 : marge d'échec ; 0 : de justesse
    double: bool  # 11, 22… 99, 100 : coup de chance (réussite) ou fiasco (échec)

    @property
    def lucky(self) -> bool:
        return self.double and self.success

    @property
    def fiasco(self) -> bool:
        return self.double and not self.success


def resolve(roll: int, target: int) -> Outcome:
    """Résout un jet de d100 (`roll` de 1 à 100) contre `target`."""
    if not 1 <= roll <= 100:
        raise ValueError("Un d100 donne de 1 à 100.")
    target = clamp(target)
    if roll <= AUTO_SUCCESS:
        success = True
    elif roll >= AUTO_FAILURE:
        success = False
    else:
        success = roll <= target
    gap = target // 10 - roll // 10
    margin = max(gap, 0) if success else min(gap, 0)
    double = roll == 100 or (roll >= 11 and roll % 11 == 0)
    return Outcome(roll=roll, target=target, success=success, margin=margin, double=double)


def opposed(a: Outcome, b: Outcome) -> Literal["a", "b", "tie"]:
    """Test opposé : la réussite bat l'échec, puis la meilleure marge, puis le dé le plus bas."""
    if a.success != b.success:
        return "a" if a.success else "b"
    if a.margin != b.margin:
        return "a" if a.margin > b.margin else "b"
    if a.roll != b.roll:
        return "a" if a.roll < b.roll else "b"
    return "tie"
