"""Apparence des personnages : un portrait dessiné par le navigateur.

Le serveur ne garde que les choix (numéros de variantes et couleurs) ; le
dessin est fait côté client avec DiceBear, style « Lorelei » (dessins CC0,
bibliothèque MIT). L'apparence ne dépend d'aucun système de règles.
"""

from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field

Color = Annotated[str, Field(pattern=r"^[0-9a-f]{6}$")]


class Appearance(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    style: str = Field(default="lorelei", pattern=r"^lorelei$")
    head: int = Field(default=1, ge=1, le=4)
    hair: int = Field(default=1, ge=1, le=48)
    eyes: int = Field(default=1, ge=1, le=24)
    eyebrows: int = Field(default=1, ge=1, le=13)
    mouth: int = Field(default=1, ge=1, le=27)
    nose: int = Field(default=1, ge=1, le=6)
    beard: int = Field(default=0, ge=0, le=2, description="0 = sans barbe")
    glasses: int = Field(default=0, ge=0, le=5, description="0 = sans lunettes")
    earrings: int = Field(default=0, ge=0, le=3, description="0 = sans boucles")
    freckles: bool = False
    flowers: bool = False
    skin: Color = "f2d3b1"
    hair_color: Color = "2c1b18"
    background: Color = "3f7fbf"
