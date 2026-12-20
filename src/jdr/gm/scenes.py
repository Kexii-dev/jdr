"""Packs d'univers et d'aventures, en données.

Un pack d'univers (`packs/<univers>/`) contient :
- `universe.json` : titre, système de règles, nom du fichier de lore ;
- `<lore>.<langue>.md` : ce que le MJ doit savoir du monde ;
- `adventures/<aventure>/adventure.json` : les scènes, leurs cartes de combat
  et les scènes qui peuvent suivre ;
- `adventures/<aventure>/<scène>.<langue>.md` : la trame de chaque scène
  (ce que savent les joueurs, le secret du MJ, la fin de la scène).

Le MJ IA suit la trame et improvise autour. Ajouter une aventure ou une
langue revient à ajouter des fichiers, sans toucher au code.
"""

import json
from functools import cache
from importlib import resources
from importlib.resources.abc import Traversable

from pydantic import BaseModel, ConfigDict

from jdr.core.grid import Cell, Decor, MapSpec


class BattleMap(BaseModel):
    """Carte de combat préparée, avec les cases de départ de chaque camp."""

    model_config = ConfigDict(frozen=True)

    map_id: str
    description: str
    width: int
    height: int
    walls: list[Cell] = []
    decor: list[Decor] = []
    party_spawns: list[Cell]
    enemy_spawns: list[Cell]

    @property
    def spec(self) -> MapSpec:
        return MapSpec(width=self.width, height=self.height, walls=self.walls, decor=self.decor)


class Scene(BaseModel):
    model_config = ConfigDict(frozen=True)

    scene_id: str
    title: str
    brief: str
    next: list[str] = []
    ending: bool = False
    maps: list[BattleMap] = []

    def battle_map(self, map_id: str) -> BattleMap | None:
        return next((m for m in self.maps if m.map_id == map_id), None)


class Universe(BaseModel):
    model_config = ConfigDict(frozen=True)

    universe_id: str
    title: str
    rules_system: str
    lore: str


class Adventure(BaseModel):
    model_config = ConfigDict(frozen=True)

    adventure_id: str
    universe_id: str
    title: str
    pitch: str
    players: str
    first_scene: str
    scenes: list[Scene]

    def scene(self, scene_id: str) -> Scene | None:
        return next((s for s in self.scenes if s.scene_id == scene_id), None)

    def brief(self, scene: Scene, locale: str = "fr") -> str:
        return _localized(
            _packs() / self.universe_id / "adventures" / self.adventure_id, scene.brief, locale
        )

    @property
    def rules_system(self) -> str:
        return universes()[self.universe_id].rules_system

    def lore(self, locale: str = "fr") -> str:
        universe = universes()[self.universe_id]
        return _localized(_packs() / self.universe_id, universe.lore, locale)


def _packs() -> Traversable:
    return resources.files("jdr.gm").joinpath("packs")


def _localized(folder: Traversable, name: str, locale: str) -> str:
    path = folder / f"{name}.{locale}.md"
    if not path.is_file():
        path = folder / f"{name}.fr.md"
    return path.read_text(encoding="utf-8")


@cache
def universes() -> dict[str, Universe]:
    found = {}
    for folder in _packs().iterdir():
        meta = folder / "universe.json"
        if meta.is_file():
            u = Universe.model_validate_json(meta.read_text(encoding="utf-8"))
            found[u.universe_id] = u
    return found


@cache
def adventures() -> dict[str, Adventure]:
    found = {}
    for universe_id in universes():
        folder = _packs() / universe_id / "adventures"
        if not folder.is_dir():
            continue
        for sub in sorted(folder.iterdir(), key=lambda p: p.name):
            meta = sub / "adventure.json"
            if meta.is_file():
                a = Adventure.model_validate(json.loads(meta.read_text(encoding="utf-8")))
                found[a.adventure_id] = a
    return found


DEFAULT_ADVENTURE = "sel-de-brumeval"


@cache
def prompt_text(name: str, locale: str = "fr") -> str:
    """Textes fixes du MJ (`prompts/<langue>/<name>`), avec repli sur le français."""
    folder = resources.files("jdr.gm").joinpath("prompts")
    path = folder.joinpath(locale, name)
    if not path.is_file():
        path = folder.joinpath("fr", name)
    return path.read_text(encoding="utf-8")
