"""Rencontre, carte et combattants."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from jdr.core.grid import PASSABLE_DECOR, Cell, Decor, DecorKind, Size, footprint, rect_gap

__all__ = ["PASSABLE_DECOR", "Cell", "Decor", "DecorKind"]

Team = Literal["party", "enemies"]
FEET_PER_CELL = 5
DEFLATED_SLOW = 10


def distance(a: Cell, b: Cell) -> int:
    """Distance en pieds : chaque case, diagonale comprise, vaut 5 pieds."""
    return max(abs(a[0] - b[0]), abs(a[1] - b[1])) * FEET_PER_CELL


class Combatant(BaseModel):
    model_config = ConfigDict(frozen=True)

    combatant_id: str
    name: str
    team: Team
    kind: Literal["pc", "monster"]
    ref: str = Field(description="Identifiant du personnage ou du monstre du SRD")
    pos: Cell
    w: int = 1  # largeur en cases (grandes créatures, véhicules)
    h: int = 1
    hp: int
    hp_max: int
    ac: int
    speed: int
    initiative: int = 0
    conditions: frozenset[str] = frozenset()
    jammed: frozenset[str] = Field(default=frozenset(), description="Armes enrayées")
    shield: int = Field(default=0, description="CA en plus (gadget), jusqu'à son tour")
    pressure: int = Field(default=0, description="Rounds de pression de l'armure à vapeur")
    pressure_max: int = 0
    boost: int = 0  # dégâts en plus au corps à corps sous pression
    movement_left: int = 0
    action_used: bool = False
    bonus_used: bool = False
    reaction_used: bool = False
    death_successes: int = 0
    death_failures: int = 0

    @property
    def size(self) -> Size:
        return (self.w, self.h)

    @property
    def cells(self) -> list[Cell]:
        return footprint(self.pos, self.size)

    def feet_to(self, other: "Combatant") -> int:
        """Distance en pieds jusqu'à un autre combattant (5 = au contact)."""
        return rect_gap(self.pos, self.size, other.pos, other.size) * FEET_PER_CELL

    @property
    def deflated(self) -> bool:
        """Armure à vapeur sans pression : lourde et lente."""
        return self.pressure_max > 0 and self.pressure <= 0

    @property
    def pace(self) -> int:
        """Vitesse en pieds : 10 de moins avec une armure à vapeur à plat."""
        return max(FEET_PER_CELL, self.speed - (DEFLATED_SLOW if self.deflated else 0))

    @property
    def dead(self) -> bool:
        return "dead" in self.conditions

    @property
    def down(self) -> bool:
        """Hors de combat : mort ou à 0 PV."""
        return self.dead or self.hp <= 0

    @property
    def can_act(self) -> bool:
        return not self.down


class Encounter(BaseModel):
    model_config = ConfigDict(frozen=True)

    width: int
    height: int
    walls: frozenset[Cell] = frozenset()
    decor: tuple[Decor, ...] = ()
    combatants: dict[str, Combatant]
    order: list[str] = Field(default_factory=list, description="Ordre d'initiative")
    turn: int = 0
    round: int = 1
    winner: Team | None = None

    @property
    def active(self) -> Combatant:
        return self.combatants[self.order[self.turn]]

    @property
    def over(self) -> bool:
        return self.winner is not None

    def at(self, cell: Cell) -> Combatant | None:
        for c in self.combatants.values():
            if not c.dead and cell in c.cells:
                return c
        return None

    def inside(self, cell: Cell) -> bool:
        return 0 <= cell[0] < self.width and 0 <= cell[1] < self.height

    def enemies_of(self, c: Combatant) -> list[Combatant]:
        return [o for o in self.combatants.values() if o.team != c.team and not o.down]

    def render(self, coords: bool = True) -> str:
        """Carte en texte : # mur, lettre = combattant (majuscule = groupe), _ = à terre."""
        rows = ["   " + "".join(str(x % 10) for x in range(self.width))] if coords else []
        for y in range(self.height):
            row = ""
            for x in range(self.width):
                who = self.at((x, y))
                if (x, y) in self.walls:
                    row += "#"
                elif who is not None:
                    letter = who.name[0]
                    letter = letter.upper() if who.team == "party" else letter.lower()
                    row += "_" if who.down else letter
                else:
                    row += "."
            rows.append(f"{y:2} {row}" if coords else row)
        return "\n".join(rows)
