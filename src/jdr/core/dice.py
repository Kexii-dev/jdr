"""Dés à graine.

Les tirages d'une partie viennent d'un générateur initialisé avec la graine
de la partie et l'index du tirage. Deux conséquences :

- une partie se rejoue à l'identique : le n-ième tirage donne toujours le
  même résultat pour une graine donnée ;
- le résultat est enregistré dans l'événement `DiceRolled`, donc rejouer le
  journal ne relance jamais les dés.
"""

import random
import re
from dataclasses import dataclass

_TERM = re.compile(r"([+-]?)\s*(?:(\d*)d(\d+)(kh1|kl1)?|(\d+))", re.IGNORECASE)
_VALID = re.compile(
    r"^\s*[+-]?\s*(\d*d\d+(kh1|kl1)?|\d+)(\s*[+-]\s*(\d*d\d+(kh1|kl1)?|\d+))*\s*$", re.I
)

MAX_DICE = 100
MAX_SIDES = 1000


class DiceError(ValueError):
    """Expression de dés invalide."""


@dataclass(frozen=True)
class DiceResult:
    expression: str
    rolls: list[int]
    modifier: int
    total: int


def _rng(seed: int, index: int) -> random.Random:
    return random.Random(f"{seed}:{index}")


def roll(expression: str, seed: int, index: int) -> DiceResult:
    """Lance `expression` (ex. `1d20+5`, `2d6-1`, `2d20kh1` pour l'avantage).

    `index` est le numéro du tirage dans la partie ; il rend chaque tirage
    unique et reproductible.
    """
    if not _VALID.match(expression):
        raise DiceError(f"Expression de dés invalide : {expression!r}")
    rng = _rng(seed, index)
    rolls: list[int] = []
    modifier = 0
    total = 0
    for sign_s, count_s, sides_s, keep, const in _TERM.findall(expression):
        sign = -1 if sign_s == "-" else 1
        if const:
            modifier += sign * int(const)
            continue
        count = int(count_s) if count_s else 1
        sides = int(sides_s)
        if not (1 <= count <= MAX_DICE and 2 <= sides <= MAX_SIDES):
            raise DiceError(f"Nombre ou taille de dés hors limites : {expression!r}")
        faces = [rng.randint(1, sides) for _ in range(count)]
        rolls.extend(faces)
        kept = faces
        if keep.lower() == "kh1":
            kept = [max(faces)]
        elif keep.lower() == "kl1":
            kept = [min(faces)]
        total += sign * sum(kept)
    total += modifier
    return DiceResult(
        expression=expression.replace(" ", ""), rolls=rolls, modifier=modifier, total=total
    )
