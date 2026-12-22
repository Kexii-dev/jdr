import pytest

from jdr.core.events import GameCreated, PlayerJoined, StoredEvent
from jdr.core.store import ConcurrencyError, EventStore


def test_ajout_puis_lecture_dans_l_ordre(store: EventStore, game_id: str) -> None:
    store.append(game_id, 0, [GameCreated(name="Test", seed=1)])
    store.append(game_id, 1, [PlayerJoined(player_id="p1", name="Aria")])
    loaded = store.load(game_id)
    assert [s.seq for s in loaded] == [1, 2]
    assert loaded[0].event == GameCreated(name="Test", seed=1)
    assert loaded[1].event == PlayerJoined(player_id="p1", name="Aria")


def test_version_perimee_refusee(store: EventStore, game_id: str) -> None:
    store.append(game_id, 0, [GameCreated(name="Test", seed=1)])
    with pytest.raises(ConcurrencyError):
        store.append(game_id, 0, [PlayerJoined(player_id="p1", name="Aria")])
    assert len(store.load(game_id)) == 1


def test_partie_inconnue_vide(store: EventStore) -> None:
    assert store.load("n-existe-pas") == []


def test_aller_retour_ligne() -> None:
    stored = StoredEvent(game_id="g", seq=1, event=PlayerJoined(player_id="p", name="N"))
    row = stored.to_row()
    again = StoredEvent.from_row(
        row["game_id"], row["seq"], row["type"], row["payload"], row["recorded_at"]
    )
    assert again == stored


def test_liste_et_suppression(store: EventStore, game_id: str) -> None:
    other = f"{game_id}-bis"
    store.append(game_id, 0, [GameCreated(name="Ancienne", seed=1)])
    store.append(other, 0, [GameCreated(name="Récente", seed=1)])
    mine = [g for g in store.games() if g.game_id in (game_id, other)]
    assert [g.name for g in mine] == ["Récente", "Ancienne"]
    # Rejouer une partie la remet en tête.
    store.append(game_id, 1, [PlayerJoined(player_id="p1", name="Aria")])
    mine = [g for g in store.games() if g.game_id in (game_id, other)]
    assert [g.name for g in mine] == ["Ancienne", "Récente"]
    assert mine[0].started_at < mine[0].played_at

    assert store.delete(game_id)
    assert store.load(game_id) == []
    assert not store.delete(game_id)
    assert len(store.load(other)) == 1
    assert store.delete(other)
