"""Bilan chiffré d'une rencontre, par combattant, commun aux systèmes de règles.

Chaque système lit ses propres événements et remplit le décompte ; les écrans
n'affichent que le résultat.
"""

from dataclasses import asdict, dataclass
from typing import Any


@dataclass
class Tally:
    id: str
    name: str
    team: str
    attacks: int = 0  # coups portés, touchés ou non
    hits: int = 0
    dealt: int = 0
    taken: int = 0
    healed: int = 0  # soins prodigués, à soi ou aux autres


class Tallies:
    """Décompte d'une rencontre. Un identifiant inconnu du combat est ignoré."""

    def __init__(self, fighters: list[tuple[str, str, str]]) -> None:
        self.rows = {fid: Tally(fid, name, team) for fid, name, team in fighters}

    def attack(self, attacker_id: str, hit: bool) -> None:
        if row := self.rows.get(attacker_id):
            row.attacks += 1
            row.hits += hit

    def damage(self, attacker_id: str | None, target_id: str, amount: int) -> None:
        if attacker_id is not None and (row := self.rows.get(attacker_id)):
            row.dealt += amount
        if row := self.rows.get(target_id):
            row.taken += amount

    def heal(self, healer_id: str, amount: int) -> None:
        if row := self.rows.get(healer_id):
            row.healed += amount

    def view(self, names: dict[str, str]) -> list[dict[str, Any]]:
        """`names` : noms actuels, un joueur ayant pu renommer son personnage en plein combat."""
        return [asdict(row) | {"name": names.get(row.id, row.name)} for row in self.rows.values()]
