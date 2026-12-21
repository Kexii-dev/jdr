"""Extension « Vapeur » : armes à feu, gadgets, armures à vapeur, automates et véhicules.

Sur la 5e, un steampunk lumineux ; sur le d100, une ville industrielle sombre.
"""

from jdr.ext import Extension, register_extension

STEAMPUNK = Extension(
    extension_id="steampunk",
    title="Vapeur",
    pitch="Armes à feu, gadgets capricieux, armures à vapeur, automates et machines de guerre.",
    systems=("dnd5e", "d100"),
)

register_extension(STEAMPUNK)
