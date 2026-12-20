import pytest

from jdr.core.events import DiceRolled
from jdr.core.game import CommandError, GameService
from jdr.core.store import EventStore, InMemoryEventStore


def _partie(service: GameService, game_id: str) -> None:
    service.create_game("Crypte", seed=42, game_id=game_id)
    service.join(game_id, "p1", "Aria")
    service.join(game_id, "p2", "Borin")
    service.roll(game_id, "p1", "1d20+3", "initiative")
    service.leave(game_id, "p2")
    service.roll(game_id, "p1", "2d20kh1+5", "attaque")


def test_rechargement_identique(store: EventStore, game_id: str) -> None:
    service = GameService(store)
    _partie(service, game_id)
    state = service.load(game_id)
    assert state.version == 6
    assert list(state.players) == ["p1"]
    assert state.dice_rolls == 2
    # Un nouveau service, comme après un redémarrage du serveur.
    assert GameService(store).load(game_id) == state


def test_deux_parties_meme_graine_memes_tirages(game_id: str) -> None:
    a, b = GameService(InMemoryEventStore()), GameService(InMemoryEventStore())
    _partie(a, game_id)
    _partie(b, game_id)

    def tirages(s: GameService) -> list[DiceRolled]:
        return [e.event for e in s.store.load(game_id) if isinstance(e.event, DiceRolled)]

    assert [r.rolls for r in tirages(a)] == [r.rolls for r in tirages(b)]


def test_commandes_refusees(game_id: str) -> None:
    service = GameService(InMemoryEventStore())
    with pytest.raises(CommandError):
        service.join(game_id, "p1", "Aria")
    service.create_game("Crypte", seed=1, game_id=game_id)
    with pytest.raises(CommandError):
        service.create_game("Crypte", game_id=game_id)
    service.join(game_id, "p1", "Aria")
    with pytest.raises(CommandError):
        service.join(game_id, "p1", "Aria")
    with pytest.raises(CommandError):
        service.leave(game_id, "p9")
    with pytest.raises(CommandError):
        service.roll(game_id, "p1", "trois dés")
    assert service.load(game_id).version == 2
