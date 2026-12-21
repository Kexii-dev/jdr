"""Rencontre d100 : combattants sur la grille commune."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from jdr.core.grid import Cell, Decor, Size, footprint, rect_gap
from jdr.rules.d100.data import Location

Team = Literal["party", "enemies"]
DEFLATED_SLOW = 2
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
    w: int = 1  # largeur en cases (grandes créatures, véhicules)
    h: int = 1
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
    pressure: int = Field(default=0, description="Rounds de pression de l'armure à vapeur")
    pressure_max: int = 0
    boost: int = 0  # Force en plus sous pression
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
    def size(self) -> Size:
        return (self.w, self.h)

    @property
    def cells(self) -> list[Cell]:
        return footprint(self.pos, self.size)

    def gap(self, other: "Fighter") -> int:
        """Distance en cases jusqu'à un autre combattant (1 = au contact)."""
        return rect_gap(self.pos, self.size, other.pos, other.size)

    @property
    def ready(self) -> bool:
        """L'arme en main peut servir (chargée et pas enrayée)."""
        return self.weapon not in self.unloaded and self.weapon not in self.jammed

    @property
    def deflated(self) -> bool:
        """Armure à vapeur sans pression : lourde et lente."""
        return self.pressure_max > 0 and self.pressure <= 0

    @property
    def pace(self) -> int:
        """Cases par déplacement : une armure à vapeur à plat en coûte deux."""
        return max(1, self.speed - (DEFLATED_SLOW if self.deflated else 0))

    @property
    def might(self) -> int:
        """Bonus de Force, plus la poussée de l'armure sous pression."""
        return self.str_bonus + (self.boost if self.pressure > 0 else 0)

    @property
    def moves_left(self) -> int:
        return max(0, self.pace - self.moved)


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
            if not f.dead and cell in f.cells:
                return f
        return None

    def inside(self, cell: Cell) -> bool:
        return 0 <= cell[0] < self.width and 0 <= cell[1] < self.height

    def foes_of(self, f: Fighter) -> list[Fighter]:
        return [o for o in self.fighters.values() if o.team != f.team and o.can_act]


def cells_between(a: Cell, b: Cell) -> int:
    """Distance en cases, diagonales comprises."""
    return max(abs(a[0] - b[0]), abs(a[1] - b[1]))
