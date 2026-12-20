"""Zones de portée sur la grille, pour les montrer sur le téléphone."""

from jdr.core.grid import Cell


def zone(
    origin: Cell, radius: int, width: int, height: int, walls: frozenset[Cell] | set[Cell]
) -> list[list[int]]:
    """Cases à `radius` cases au plus (diagonales comprises), hors murs et hors origine."""
    ox, oy = origin
    return [
        [x, y]
        for x in range(max(0, ox - radius), min(width, ox + radius + 1))
        for y in range(max(0, oy - radius), min(height, oy + radius + 1))
        if (x, y) != origin and (x, y) not in walls
    ]
