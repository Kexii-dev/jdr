"""Brouillon de commande : applique les événements au fur et à mesure.

Certaines commandes produisent une suite d'événements où chacun dépend du
précédent (un déplacement provoque une attaque d'opportunité, qui peut faire
tomber la cible…). `Draft` garde un état de travail à jour et l'ordre exact
des événements, dés compris.
"""

from jdr.core.events import DiceRolled, Event
from jdr.core.game import Roller
from jdr.core.state import GameState, apply


class Draft:
    def __init__(self, state: GameState, roller: Roller) -> None:
        self.state = state
        self._roller = roller

    def emit(self, event: Event) -> None:
        self._roller.events.append(event)
        self.state = apply(self.state, event)

    def roll(self, roller: str, expression: str, reason: str = "") -> DiceRolled:
        rolled = self._roller.roll(roller, expression, reason)
        self.state = apply(self.state, rolled)
        return rolled
