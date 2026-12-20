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
