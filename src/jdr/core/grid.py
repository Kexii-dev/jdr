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


def place(
    spawns: list[Cell], sizes: list[Size], spec: MapSpec, taken: list[Cell] | None = None
) -> list[Cell]:
    """Choisit une case de départ pour chaque combattant, dans l'ordre de `sizes`.

    Les plus grands sont placés d'abord, sur la première case de départ où tout leur
    rectangle tient (dans la carte, hors murs et décor, sans chevaucher personne).
    Lève ValueError si l'un d'eux ne trouve pas de place.
    """
    blocked = set(spec.blocked) | set(taken or [])
    free = list(spawns)
    chosen: dict[int, Cell] = {}
    order = sorted(range(len(sizes)), key=lambda i: -sizes[i][0] * sizes[i][1])
    for i in order:
        for pos in free:
            cells = footprint(pos, sizes[i])
            if all(
                0 <= x < spec.width and 0 <= y < spec.height and (x, y) not in blocked
                for x, y in cells
            ):
                chosen[i] = pos
                free.remove(pos)
                blocked |= set(cells)
                break
        else:
            raise ValueError("Pas assez de place sur cette carte pour ce combattant.")
    return [chosen[i] for i in range(len(sizes))]


def party_cells(spawns: list[Cell], count: int, spec: MapSpec, avoid: list[Cell]) -> list[Cell]:
    """Cases de départ du groupe : celles prévues, puis les cases libres les plus proches.

    `avoid` garde libres les cases de départ des adversaires. Lève ValueError sans place.
    """
    chosen = spawns[:count]
    blocked = {*spec.blocked, *avoid, *spawns}
    queue = list(spawns)
    while len(chosen) < count and queue:
        x, y = queue.pop(0)
        for cell in [(x - 1, y), (x, y - 1), (x, y + 1), (x + 1, y)]:
            if (
                0 <= cell[0] < spec.width
                and 0 <= cell[1] < spec.height
                and cell not in blocked
                and len(chosen) < count
            ):
                blocked.add(cell)
                queue.append(cell)
                chosen.append(cell)
    if len(chosen) < count:
        raise ValueError("Trop de personnages pour cette carte.")
    return chosen
