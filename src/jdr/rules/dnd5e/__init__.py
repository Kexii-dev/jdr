"""Système de règles compatible 5e, d'après le SRD 5.2.1 (CC-BY-4.0).

Importer ce paquet enregistre le système `dnd5e` et ses événements.
"""

from jdr.rules.dnd5e import combat as _combat  # noqa: F401  (enregistre le combat)
from jdr.rules.dnd5e import plugin as _plugin  # noqa: F401  (branche le système)
from jdr.rules.dnd5e import state as _state  # noqa: F401  (enregistre les réducteurs)
from jdr.rules.dnd5e.commands import CharacterSpec, Dnd5e

__all__ = ["CharacterSpec", "Dnd5e"]
