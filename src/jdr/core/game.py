"""Service de partie : valide une commande, produit des événements, les enregistre.

C'est la seule porte d'entrée pour changer une partie. Plus tard, le MJ IA
passera par les mêmes commandes, via ses appels d'outils.
"""

import secrets
import uuid
from collections.abc import Callable

from jdr.core import dice
from jdr.core.events import DiceRolled, Event, GameCreated, PlayerJoined, PlayerLeft
from jdr.core.state import GameState, apply, replay
from jdr.core.store import EventStore


class CommandError(Exception):
    """Commande refusée : l'état de la partie ne la permet pas."""


class Roller:
    """Lance les dés pendant une commande, avec la graine et l'index de la partie.

    Chaque tirage devient un événement `DiceRolled`, ajouté aux événements
    de la commande.
    """

    def __init__(self, state: GameState) -> None:
        self._seed = state.seed
        self._index = state.dice_rolls
        self.events: list[Event] = []

    def roll(self, roller: str, expression: str, reason: str = "") -> DiceRolled:
        try:
            result = dice.roll(expression, seed=self._seed, index=self._index)
        except dice.DiceError as exc:
            raise CommandError(str(exc)) from exc
        self._index += 1
        event = DiceRolled(
            roller=roller,
            expression=result.expression,
            rolls=result.rolls,
            modifier=result.modifier,
            total=result.total,
            reason=reason,
        )
        self.events.append(event)
        return event


Decision = Callable[[GameState, Roller], list[Event]]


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
        self,
        name: str,
        seed: int | None = None,
        game_id: str | None = None,
        rules_system: str = "dnd5e",
        extensions: list[str] | None = None,
    ) -> GameState:
        game_id = game_id or str(uuid.uuid4())
        state = self.load(game_id)
        if state.created:
            raise CommandError("Cette partie existe déjà.")
        seed = seed if seed is not None else secrets.randbits(63)
        created = GameCreated(
            name=name,
            seed=seed,
            rules_system=rules_system,
            extensions=sorted(set(extensions or [])),
        )
        return self._commit(state, [created])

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
        def decide(state: GameState, dice_: Roller) -> list[Event]:
            dice_.roll(roller, expression, reason)
            return []

        return self.execute(game_id, decide)

    def execute(self, game_id: str, decide: Decision) -> GameState:
        """Exécute une commande : `decide` lit l'état, lance des dés et renvoie ses événements.

        Les tirages de dés sont enregistrés avant les événements de la commande.
        `decide` lève `CommandError` pour refuser la commande ; rien n'est alors écrit.
        """
        state = self._existing(game_id)
        roller = Roller(state)
        events = decide(state, roller)
        return self._commit(state, [*roller.events, *events])

    def delete(self, game_id: str) -> None:
        if not self.store.delete(game_id):
            raise CommandError("Partie introuvable.")

    def _existing(self, game_id: str) -> GameState:
        state = self.load(game_id)
        if not state.created:
            raise CommandError("Partie introuvable.")
        return state
