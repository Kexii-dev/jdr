"""Fiche d'un personnage d100."""

from pydantic import BaseModel, ConfigDict

from jdr.core.identity import Gender
from jdr.rules.d100.combat.model import Injury
from jdr.rules.d100.rules import DIFFICULTIES, RANK_BONUS, SKILLS, UNTRAINED, clamp


class InventoryItem(BaseModel):
    model_config = ConfigDict(frozen=True)

    item_id: str
    quantity: int = 1
    equipped: bool = False


class Character(BaseModel):
    model_config = ConfigDict(frozen=True)

    character_id: str
    player_id: str | None
    name: str
    gender: Gender | None = None
    origin: str
    vocation: str
    characteristics: dict[str, int]
    skills: dict[str, int]
    wounds_max: int
    wounds: int
    reprieve: int
    inventory: dict[str, InventoryItem] = {}
    injuries: list[Injury] = []
    dread: int = 0
    taint: int = 0
    troubles: list[str] = []
    xp: int = 0  # à dépenser
    xp_total: int = 0
    advances: dict[str, int] = {}  # achats de +5 par caractéristique
    spent: dict[str, int] = {}  # utilisations de talents depuis le dernier repos
    stigmas: list[str] = []

    @property
    def dread_threshold(self) -> int:
        """Effroi supportable avant un trouble durable : le dixième de la Volonté."""
        return max(1, self.characteristics["wil"] // 10)

    @property
    def alive(self) -> bool:
        return self.wounds > 0

    def skill_value(self, skill: str) -> int:
        """Valeur cible d'une compétence, sans difficulté."""
        base = self.characteristics[SKILLS[skill]]
        rank = self.skills.get(skill, 0)
        return clamp(base + (rank * RANK_BONUS if rank else UNTRAINED))

    def target(self, characteristic: str, skill: str | None, difficulty: str) -> int:
        base = self.skill_value(skill) if skill else self.characteristics[characteristic]
        return clamp(base + DIFFICULTIES[difficulty])
