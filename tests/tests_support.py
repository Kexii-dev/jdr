"""Personnages de test partagés."""

from jdr.rules.dnd5e import CharacterSpec

ARIA = CharacterSpec(
    character_id="aria",
    player_id=None,
    name="Aria",
    class_id="fighter",
    species_id="human",
    background_id="soldier",
    base_scores={"str": 15, "dex": 13, "con": 14, "int": 8, "wis": 12, "cha": 10},
    ability_bonus={"str": 2, "con": 1},
    class_skills=["perception", "survival"],
)
