"""Identité d'un personnage : le nom et le genre choisis par son joueur.

Le nom entre dans le prompt du MJ et s'affiche sur tous les écrans : on n'y
accepte que des lettres, des espaces, des apostrophes, des tirets et des points.
"""

import re
from typing import Literal

Gender = Literal["f", "m"]

MAX_NAME = 30
_NAME = re.compile(r"[^\W\d_](?:[^\W\d_]|[ '\u2019.\-])*")


def clean_name(raw: str) -> str:
    """Nom sans espaces superflus ; ValueError s'il est vide, trop long ou mal formé."""
    name = " ".join(raw.split())
    if not name or len(name) > MAX_NAME:
        raise ValueError(f"Le nom doit faire entre 1 et {MAX_NAME} caractères.")
    if not _NAME.fullmatch(name):
        raise ValueError("Le nom ne peut contenir que des lettres, espaces, tirets et apostrophes.")
    return name
