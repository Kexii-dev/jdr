"""Résultats d'une rencontre : bilan par combattant et issue de chaque coup ou soin.

Chaque système lit ses propres événements et remplit le décompte ; les écrans
n'affichent que le résultat.
"""

from dataclasses import asdict, dataclass
from typing import Any

# Assez pour un tour complet des monstres, envoyé d'un seul coup aux écrans.
RECENT = 12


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


@dataclass
class Outcome:
    """Un coup ou un soin. `id` est la position de l'événement dans la partie."""

    id: int
    actor: Tally
    target: Tally
    kind: str  # hit, miss ou heal
    amount: int | None = None  # None : coup sur une cible déjà à terre, sans dégâts chiffrés
    down: bool = False
    note: str | None = None  # résultat déjà rédigé par le système de règles

    def text(self, heal_unit: str) -> str:
        if self.note is not None:
            return self.note
        who, whom = self.actor.name, self.target.name
        if self.kind == "miss":
            return f"{who} rate {whom}"
        if self.kind == "heal":
            whose = "se soigne" if self.actor is self.target else f"soigne {whom}"
            return f"{who} {whose} : +{self.amount} {heal_unit}"
        line = f"{who} touche {whom}"
        if self.amount == 0:
            line += " sans le blesser"
        elif self.amount is not None:
            line += f" : {self.amount} dégât{'s' if self.amount > 1 else ''}"
        return f"{line}, {whom} s'effondre" if self.down else line


class Tallies:
    """Décompte d'une rencontre. Un identifiant inconnu du combat est ignoré."""

    def __init__(self, fighters: list[tuple[str, str, str]], heal_unit: str = "PV") -> None:
        self.heal_unit = heal_unit
        self.outcomes: list[Outcome] = []
        self.rows = {fid: Tally(fid, name, team) for fid, name, team in fighters}

    def attack(self, at: int, attacker_id: str, target_id: str, hit: bool) -> None:
        if row := self.rows.get(attacker_id):
            row.attacks += 1
            row.hits += hit
        self._outcome(at, attacker_id, target_id, "hit" if hit else "miss")

    def damage(self, attacker_id: str | None, target_id: str, amount: int) -> None:
        if attacker_id is not None and (row := self.rows.get(attacker_id)):
            row.dealt += amount
        if row := self.rows.get(target_id):
            row.taken += amount
            last = self.outcomes[-1] if self.outcomes else None
            if attacker_id is not None and last is not None and last.target is row:
                last.amount = amount

    def down(self, target_id: str) -> None:
        """La cible du dernier coup s'effondre."""
        last = self.outcomes[-1] if self.outcomes else None
        if last is not None and last.kind == "hit" and last.target.id == target_id:
            last.down = True

    def heal(self, at: int, healer_id: str, target_id: str, amount: int) -> None:
        if row := self.rows.get(healer_id):
            row.healed += amount
        self._outcome(at, healer_id, target_id, "heal", amount)

    def care(self, at: int, actor_id: str, target_id: str, verb: str, result: str | None) -> None:
        """Soin sans points rendus : raté (`result` à None), ou effet propre au système."""
        self._outcome(at, actor_id, target_id, "miss" if result is None else "heal")
        if self.outcomes and self.outcomes[-1].id == at:
            last = self.outcomes[-1]
            alone = last.actor is last.target
            aim = f"s'{verb}" if alone and verb[0] in "aeiou" else f"se {verb}" if alone else verb
            whom = "" if alone else f" {last.target.name}"
            outcome = "échoue à" if result is None else "réussit à"
            last.note = f"{last.actor.name} {outcome} {aim}{whom}"
            if result is not None:
                last.note += f" : {result}"

    def _outcome(
        self, at: int, actor_id: str, target_id: str, kind: str, amount: int | None = None
    ) -> None:
        actor, target = self.rows.get(actor_id), self.rows.get(target_id)
        if actor is not None and target is not None:
            self.outcomes.append(Outcome(at, actor, target, kind, amount))

    def view(self) -> list[dict[str, Any]]:
        return [asdict(row) for row in self.rows.values()]

    def recent(self) -> list[dict[str, Any]]:
        """Derniers coups et soins, du plus ancien au plus récent."""
        return [
            {"id": o.id, "kind": o.kind, "team": o.actor.team, "text": o.text(self.heal_unit)}
            for o in self.outcomes[-RECENT:]
        ]
