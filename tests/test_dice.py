import pytest

from jdr.core.dice import DiceError, roll


def test_meme_graine_meme_tirage() -> None:
    assert roll("4d6+2", seed=7, index=3) == roll("4d6+2", seed=7, index=3)


def test_index_different_tirage_different() -> None:
    results = {tuple(roll("10d20", seed=7, index=i).rolls) for i in range(5)}
    assert len(results) == 5


def test_modificateurs_et_bornes() -> None:
    for i in range(200):
        r = roll("2d6-1", seed=1, index=i)
        assert len(r.rolls) == 2
        assert all(1 <= x <= 6 for x in r.rolls)
        assert r.modifier == -1
        assert r.total == sum(r.rolls) - 1


def test_avantage_et_desavantage() -> None:
    for i in range(100):
        adv = roll("2d20kh1", seed=3, index=i)
        dis = roll("2d20kl1", seed=3, index=i)
        assert adv.total == max(adv.rolls)
        assert dis.total == min(dis.rolls)


def test_d_seul_vaut_un_de() -> None:
    assert len(roll("d20", seed=0, index=0).rolls) == 1


@pytest.mark.parametrize("expr", ["", "abc", "1d1", "0d6", "101d6", "1d20+", "1d20*2"])
def test_expressions_invalides(expr: str) -> None:
    with pytest.raises(DiceError):
        roll(expr, seed=0, index=0)
