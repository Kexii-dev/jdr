"""Fiche de personnage 5e, construite à partir des événements."""

from pydantic import BaseModel, ConfigDict, Field

from jdr.core.identity import Gender
from jdr.rules.dnd5e.data import ArmorData, srd
from jdr.rules.dnd5e.rules import ABILITIES, SKILLS, modifier, proficiency_bonus


class InventoryItem(BaseModel):
    model_config = ConfigDict(frozen=True)

    item_id: str
    quantity: int
    equipped: bool = False


class Character(BaseModel):
    model_config = ConfigDict(frozen=True)

    character_id: str
    player_id: str | None
    name: str
    gender: Gender | None = None
    class_id: str
    species_id: str
    background_id: str
    level: int
    xp: int = 0
    spent: dict[str, int] = Field(default_factory=dict, description="Utilisations dépensées")
    base_scores: dict[str, int]
    ability_bonus: dict[str, int]
    skills: frozenset[str]
    hp_max: int
    hp: int
    inventory: dict[str, InventoryItem] = Field(default_factory=dict)

    # --- Valeurs dérivées ------------------------------------------------

    def score(self, ability: str) -> int:
        return self.base_scores[ability] + self.ability_bonus.get(ability, 0)

    def mod(self, ability: str) -> int:
        return modifier(self.score(ability))

    @property
    def proficiency(self) -> int:
        return proficiency_bonus(self.level)

    @property
    def saving_throws(self) -> list[str]:
        return srd().classes[self.class_id].saving_throws

    def save_bonus(self, ability: str) -> int:
        prof = self.proficiency if ability in self.saving_throws else 0
        return self.mod(ability) + prof

    def skill_bonus(self, skill: str) -> int:
        prof = self.proficiency if skill in self.skills else 0
        return self.mod(SKILLS[skill]) + prof

    @property
    def passive_perception(self) -> int:
        return 10 + self.skill_bonus("perception")

    @property
    def speed(self) -> int:
        return srd().species[self.species_id].speed

    def equipped_armor(self) -> list[ArmorData]:
        data = srd()
        return [
            data.armor[i.item_id]
            for i in self.inventory.values()
            if i.equipped and i.item_id in data.armor
        ]

    @property
    def armor_class(self) -> int:
        """CA : 10 + Dex sans armure ; sinon base de l'armure + Dex plafonnée ; +2 au bouclier.

        Défense sans armure : le barbare ajoute sa Constitution, le moine sans bouclier
        sa Sagesse.
        """
        armors = self.equipped_armor()
        body = next((a for a in armors if a.category != "shield"), None)
        dex = self.mod("dex")
        if body is None:
            ac = 10 + dex
            if self.class_id == "barbarian":
                ac += self.mod("con")
            elif self.class_id == "monk" and not armors:
                ac += self.mod("wis")
        elif body.add_dex:
            ac = body.base_ac + (min(dex, body.max_dex) if body.max_dex is not None else dex)
        else:
            ac = body.base_ac
        shield = next((a for a in armors if a.category == "shield"), None)
        return ac + (shield.base_ac if shield else 0)

    def summary(self) -> dict[str, object]:
        return {
            "name": self.name,
            "ac": self.armor_class,
            "hp": f"{self.hp}/{self.hp_max}",
            "scores": {a: self.score(a) for a in ABILITIES},
            "skills": sorted(self.skills),
        }
