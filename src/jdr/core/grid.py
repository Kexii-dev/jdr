"""Carte de combat commune à tous les systèmes : cases, murs et décor."""

from typing import Literal

from pydantic import BaseModel, ConfigDict

Cell = tuple[int, int]


DecorKind = Literal[
    "barrel",
    "crate",
    "shelf",
    "table",
    "stool",
    "anvil",
    "chest",
    "sack",
    "tombstone",
    "grave",
    "well",
    "fountain",
    "statue",
    "fence",
    "cart",
    "rocks",
    "door",
    "banner",
]
# Décor qu'on traverse (dessiné, sans gêner le déplacement) ; le reste bloque comme un mur.
PASSABLE_DECOR: frozenset[str] = frozenset({"rocks", "door", "banner", "stool"})


class Decor(BaseModel):
    """Objet du décor posé sur une case : il habille la carte (tonneau, porte…)."""

    model_config = ConfigDict(frozen=True)

    kind: DecorKind
    at: Cell

    @property
    def blocks(self) -> bool:
        return self.kind not in PASSABLE_DECOR


class MapSpec(BaseModel):
    model_config = ConfigDict(frozen=True)

    width: int
    height: int
    walls: list[Cell] = []
    decor: list[Decor] = []

    @property
    def blocked(self) -> list[Cell]:
        """Murs et décor qui bloque : les cases où l'on ne peut ni aller ni passer."""
        extra = [d.at for d in self.decor if d.blocks and d.at not in self.walls]
        return [*self.walls, *extra]


# --- Grandes créatures et véhicules ---------------------------------------------
# Un combattant occupe un rectangle de w x h cases ; `pos` est sa case en haut à gauche.

Size = tuple[int, int]


def footprint(pos: Cell, size: Size = (1, 1)) -> list[Cell]:
    """Cases couvertes par un combattant de taille `size` posé en `pos`."""
    return [(pos[0] + dx, pos[1] + dy) for dy in range(size[1]) for dx in range(size[0])]


def rect_gap(a: Cell, a_size: Size, b: Cell, b_size: Size = (1, 1)) -> int:
    """Distance en cases entre deux rectangles, diagonales comprises (1 = au contact)."""
    dx = max(0, b[0] - (a[0] + a_size[0] - 1), a[0] - (b[0] + b_size[0] - 1))
    dy = max(0, b[1] - (a[1] + a_size[1] - 1), a[1] - (b[1] + b_size[1] - 1))
    return max(dx, dy)
