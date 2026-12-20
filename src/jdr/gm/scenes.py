"""Scènes jouables par le MJ IA.

Une scène donne au MJ une trame écrite (le secret du MJ), les cartes de
combat possibles et les monstres prévus. Il improvise autour. Le J6
remplacera cette scène codée en dur par des packs d'aventure en données.
"""

from functools import cache
from importlib import resources

from pydantic import BaseModel, ConfigDict

from jdr.rules.dnd5e.combat import MapSpec
from jdr.rules.dnd5e.combat.model import Cell
from jdr.rules.dnd5e.pregens import AMBUSH_MAP


class BattleMap(BaseModel):
    """Carte de combat préparée, avec les cases de départ de chaque camp."""

    model_config = ConfigDict(frozen=True)

    map_id: str
    description: str
    spec: MapSpec
    party_spawns: list[Cell]
    enemy_spawns: list[Cell]


class Scene(BaseModel):
    model_config = ConfigDict(frozen=True)

    scene_id: str
    title: str
    brief_file: str
    maps: list[BattleMap]

    def battle_map(self, map_id: str) -> BattleMap | None:
        return next((m for m in self.maps if m.map_id == map_id), None)

    def brief(self, locale: str = "fr") -> str:
        return prompt_text(self.brief_file, locale)


@cache
def prompt_text(name: str, locale: str = "fr") -> str:
    folder = resources.files("jdr.gm").joinpath("prompts")
    path = folder.joinpath(locale, name)
    if not path.is_file():
        path = folder.joinpath("fr", name)
    return path.read_text(encoding="utf-8")


BRUMEVAL = Scene(
    scene_id="brumeval",
    title="Le col de Brumeval",
    brief_file="scene_brumeval.md",
    maps=[
        BattleMap(
            map_id="col",
            description=(
                "Le chemin du col : 12 cases sur 8. Un muret de pierres sèches coupe la carte "
                "en x=5, avec une brèche au milieu (y=3 à 5). Le groupe arrive par l'ouest, "
                "les ennemis attendent à l'est."
            ),
            spec=AMBUSH_MAP,
            party_spawns=[(2, 4), (1, 5), (2, 3), (1, 3), (1, 4), (2, 5)],
            enemy_spawns=[(9, 3), (10, 5), (8, 6), (10, 2), (9, 5), (11, 4), (8, 1), (11, 6)],
        ),
        BattleMap(
            map_id="bergerie",
            description=(
                "L'intérieur de la bergerie en ruine : 8 cases sur 6, murs tout autour sauf "
                "la porte à l'ouest (x=0, y=2 à 3). Le groupe entre par la porte."
            ),
            spec=MapSpec(
                width=8,
                height=6,
                walls=[
                    *[(x, 0) for x in range(8)],
                    *[(x, 5) for x in range(8)],
                    (0, 1),
                    (0, 4),
                    *[(7, y) for y in range(1, 5)],
                ],
            ),
            party_spawns=[(0, 2), (0, 3), (1, 2), (1, 3)],
            enemy_spawns=[(5, 2), (6, 3), (5, 4), (6, 1), (4, 1)],
        ),
    ],
)

SCENES = {s.scene_id: s for s in [BRUMEVAL]}
