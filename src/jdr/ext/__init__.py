"""Extensions : des modules qui ajoutent du contenu et des mécaniques à un système de règles.

Une extension se coche à la création d'une partie (`GameCreated.extensions`),
à côté du système de règles. Elle vit dans son sous-paquet `jdr.ext.<id>` :
- ses données par système (`data/<système>.json`), lues par le moteur du système ;
- ses textes (`locales/<langue>.json`), fusionnés avec ceux du jeu ;
- ses univers et aventures (`packs/`), au même format que `jdr/gm/packs/`.

Le contenu d'une extension est toujours chargé ; ce qui n'est pas coché reste
simplement invisible (boutiques, prétirés, aventures, consignes du MJ).
"""

import json
from dataclasses import dataclass
from functools import cache
from importlib import resources
from importlib.resources.abc import Traversable
from typing import Any

from jdr.core.state import GameState

KNOWN = ("steampunk",)


@dataclass(frozen=True)
class Extension:
    extension_id: str
    title: str
    pitch: str
    systems: tuple[str, ...]  # systèmes de règles compatibles

    @property
    def folder(self) -> Traversable:
        return resources.files(f"jdr.ext.{self.extension_id}")

    def data(self, system_id: str) -> dict[str, Any]:
        """Données de l'extension pour un système (vide si elle n'en a pas)."""
        path = self.folder.joinpath("data", f"{system_id}.json")
        if not path.is_file():
            return {}
        data: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
        return data

    def gm_rules(self, system_id: str, locale: str = "fr") -> str:
        """Consignes du MJ pour ce système (`prompts/<langue>/<système>.md`), repli en français."""
        folder = self.folder.joinpath("prompts")
        path = folder.joinpath(locale, f"{system_id}.md")
        if not path.is_file():
            path = folder.joinpath("fr", f"{system_id}.md")
        return path.read_text(encoding="utf-8") if path.is_file() else ""


_EXTENSIONS: dict[str, Extension] = {}


def register_extension(extension: Extension) -> None:
    _EXTENSIONS[extension.extension_id] = extension


def extensions() -> dict[str, Extension]:
    _load_all()
    return dict(_EXTENSIONS)


def for_system(system_id: str) -> list[Extension]:
    return [e for e in extensions().values() if system_id in e.systems]


def check(system_id: str, wanted: list[str]) -> list[str]:
    """Liste d'extensions validée pour un système : inconnues ou incompatibles refusées."""
    known = {e.extension_id for e in for_system(system_id)}
    bad = [e for e in wanted if e not in known]
    if bad:
        raise ValueError(f"Extension indisponible pour ce système : {', '.join(bad)}.")
    return sorted(set(wanted))


def active(state: GameState, extension_id: str) -> bool:
    return extension_id in state.extensions


def merged_data(system_id: str) -> list[dict[str, Any]]:
    """Données de chaque extension pour un système, à fusionner dans son catalogue."""
    return [e.data(system_id) for e in for_system(system_id)]


def pregen_kit(
    state: GameState, system_id: str, key: str
) -> tuple[list[tuple[str, int]], list[str]]:
    """Équipement que les extensions cochées ajoutent au départ : (objets, à équiper).

    `key` est l'identifiant d'un prétiré, ou la classe (5e) ou vocation (d100) d'un
    personnage créé par un joueur.

    Les données d'une extension le décrivent sous `pregen_kits` :
    `{"edda": {"give": [["musket", 1], ["shot", 10]], "equip": ["musket"]}}`.
    """
    give: list[tuple[str, int]] = []
    equip: list[str] = []
    for ext in for_system(system_id):
        if not active(state, ext.extension_id):
            continue
        kit = ext.data(system_id).get("pregen_kits", {}).get(key, {})
        give += [(item, int(qty)) for item, qty in kit.get("give", [])]
        equip += list(kit.get("equip", []))
    return give, equip


@cache
def _load_all() -> None:
    for name in KNOWN:
        __import__(f"jdr.ext.{name}")
