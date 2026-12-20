"""Système d100 maison, pour un univers sombre (grimdark) original.

Importer ce paquet enregistre le système `d100` et ses événements.
"""

from jdr.rules.d100 import plugin as _plugin  # noqa: F401  (branche le système)
from jdr.rules.d100 import state as _state  # noqa: F401  (enregistre les réducteurs)
from jdr.rules.d100.commands import D100, CharacterSpec

__all__ = ["D100", "CharacterSpec"]
