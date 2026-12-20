"""Service de partie : valide une commande, produit des événements, les enregistre.

C'est la seule porte d'entrée pour changer une partie. Plus tard, le MJ IA
passera par les mêmes commandes, via ses appels d'outils.
"""

import secrets
import uuid

from jdr.core import dice
from jdr.core.events import DiceRolled, Event, GameCreated, PlayerJoined, PlayerLeft
from jdr.core.state import GameState, apply, replay
from jdr.core.store import EventStore


class CommandError(Exception):
    """Commande refusée : l'état de la partie ne la permet pas."""


class GameService:
    def __init__(self, store: EventStore) -> None:
        self.store = store

    def load(self, game_id: str) -> GameState:
        return replay(game_id, [s.event for s in self.store.load(game_id)])

    def _commit(self, state: GameState, events: list[Event]) -> GameState:
        self.store.append(state.game_id, state.version, events)
        for event in events:
            state = apply(state, event)
        return state

    def create_game(
        self, name: str, seed: int | None = None, game_id: str | None = None
    ) -> GameState:
        game_id = game_id or str(uuid.uuid4())
        state = self.load(game_id)
        if state.created:
            raise CommandError("Cette partie existe déjà.")
        seed = seed if seed is not None else secrets.randbits(63)
        return self._commit(state, [GameCreated(name=name, seed=seed)])

    def join(self, game_id: str, player_id: str, name: str) -> GameState:
        state = self._existing(game_id)
        if player_id in state.players:
            raise CommandError("Ce joueur est déjà dans la partie.")
        return self._commit(state, [PlayerJoined(player_id=player_id, name=name)])

    def leave(self, game_id: str, player_id: str) -> GameState:
        state = self._existing(game_id)
        if player_id not in state.players:
            raise CommandError("Ce joueur n'est pas dans la partie.")
        return self._commit(state, [PlayerLeft(player_id=player_id)])

    def roll(self, game_id: str, roller: str, expression: str, reason: str = "") -> GameState:
        state = self._existing(game_id)
        try:
            result = dice.roll(expression, seed=state.seed, index=state.dice_rolls)
        except dice.DiceError as exc:
            raise CommandError(str(exc)) from exc
        event = DiceRolled(
            roller=roller,
            expression=result.expression,
            rolls=result.rolls,
            modifier=result.modifier,
            total=result.total,
            reason=reason,
        )
        return self._commit(state, [event])

    def _existing(self, game_id: str) -> GameState:
        state = self.load(game_id)
        if not state.created:
            raise CommandError("Partie introuvable.")
        return state
