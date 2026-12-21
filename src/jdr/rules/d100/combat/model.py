"""Rencontre d100 : combattants sur la grille commune."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from jdr.core.grid import Cell, Decor
from jdr.rules.d100.data import Location

Team = Literal["party", "enemies"]
Severity = Literal["light", "grave", "fatal"]


class Injury(BaseModel):
    """Séquelle : une blessure grave qui marque le corps."""

    model_config = ConfigDict(frozen=True)

    location: Location
    severity: Severity
    name: str


class Fighter(BaseModel):
    model_config = ConfigDict(frozen=True)

    fighter_id: str
    name: str
    team: Team
    kind: Literal["pc", "creature"]
    ref: str  # personnage ou créature
    pos: Cell
    wounds: int
    wounds_max: int
    armor: dict[str, int]  # par zone
    weapon: str
    weapons: list[str] = Field(default_factory=list, description="Armes en main, au choix")
    melee: int
    ranged: int
    dodge: int
    str_bonus: int
    toughness: int
    speed: int
    initiative: int = 0
    # Le tour en cours
    moved: int = 0
    action_used: bool = False
    aiming: bool = False
    defending: bool = False
    shield: int = Field(default=0, description="Armure en plus partout (gadget), jusqu'à son tour")
    defended: bool = Field(default=False, description="A déjà paré ou esquivé ce round")
    unloaded: list[str] = Field(default_factory=list, description="Armes à recharger")
    jammed: list[str] = Field(default_factory=list, description="Armes enrayées")
    down: bool = False
    dead: bool = False
    injuries: list[Injury] = Field(default_factory=list)

    @property
    def can_act(self) -> bool:
        return not self.down and not self.dead

    @property
    def ready(self) -> bool:
        """L'arme en main peut servir (chargée et pas enrayée)."""
        return self.weapon not in self.unloaded and self.weapon not in self.jammed

    @property
    def moves_left(self) -> int:
        return max(0, self.speed - self.moved)


class Encounter(BaseModel):
    model_config = ConfigDict(frozen=True)

    width: int
    height: int
    walls: frozenset[Cell] = frozenset()
    decor: tuple[Decor, ...] = ()
    fighters: dict[str, Fighter]
    order: list[str] = Field(default_factory=list)
    turn: int = 0
    round: int = 1
    winner: Team | None = None

    @property
    def active(self) -> Fighter:
        return self.fighters[self.order[self.turn]]

    @property
    def over(self) -> bool:
        return self.winner is not None

    def at(self, cell: Cell) -> Fighter | None:
        for f in self.fighters.values():
            if f.pos == cell and not f.dead:
                return f
        return None

    def inside(self, cell: Cell) -> bool:
        return 0 <= cell[0] < self.width and 0 <= cell[1] < self.height

    def foes_of(self, f: Fighter) -> list[Fighter]:
        return [o for o in self.fighters.values() if o.team != f.team and o.can_act]


def cells_between(a: Cell, b: Cell) -> int:
    """Distance en cases, diagonales comprises."""
    return max(abs(a[0] - b[0]), abs(a[1] - b[1]))
