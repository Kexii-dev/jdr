"""Traductions des textes du jeu.

Tous les textes affichés aux joueurs passent par `t()` et vivent dans
`locales/<langue>.json`. Le jeu est en français ; ajouter une langue revient
à ajouter un fichier, sans toucher au code.
"""

import json
from functools import cache
from importlib import resources
from typing import Any

DEFAULT_LOCALE = "fr"


@cache
def _catalog(locale: str) -> dict[str, str]:
    """Textes du jeu, puis ceux de chaque extension (`jdr/ext/<id>/locales/`)."""
    paths = [resources.files("jdr").joinpath("locales", f"{locale}.json")]
    for folder in sorted(resources.files("jdr.ext").iterdir(), key=lambda p: p.name):
        paths.append(folder.joinpath("locales", f"{locale}.json"))
    data: dict[str, str] = {}
    for path in paths:
        if path.is_file():
            data.update(json.loads(path.read_text(encoding="utf-8")))
    return data


def available_locales() -> list[str]:
    folder = resources.files("jdr").joinpath("locales")
    return sorted(
        p.name.removesuffix(".json") for p in folder.iterdir() if p.name.endswith(".json")
    )


def t(key: str, locale: str = DEFAULT_LOCALE, **params: Any) -> str:
    """Traduit `key` ; repli sur le français, puis sur la clé elle-même."""
    text = _catalog(locale).get(key) or _catalog(DEFAULT_LOCALE).get(key) or key
    return text.format(**params) if params else text


def gendered(key: str, gender: str | None) -> str:
    """Forme accordée d'un nom (`<key>.f` ou `<key>.m`) ; sans elle, la forme de base."""
    full = f"{key}.{gender}"
    text = t(full)
    return t(key) if text == full else text
