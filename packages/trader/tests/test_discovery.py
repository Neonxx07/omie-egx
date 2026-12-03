from datetime import date, timedelta

import numpy as np
import pytest

from trader.discovery import (
    align, classify_move, cluster_bootstrap, find_moves, forward_excess, sample_firings,
)

GRID = [date(2020, 1, 1) + timedelta(days=i) for i in range(400)]


def flat_with_noise(seed: int = 1, n: int = 400, vol: float = 0.01) -> np.ndarray:
    rng = np.random.default_rng(seed)
    return 10 * np.exp(np.cumsum(rng.normal(0, vol, n)))


def test_align_carries_closes_and_marks_trades() -> None:
    a = align(GRID[:5], [GRID[0], GRID[2]], [10.0, 11.0], [100.0, 50.0], quarantined=[GRID[2]])
    assert a.close.tolist() == [10.0, 10.0, 11.0, 11.0, 11.0]
    assert a.traded.tolist() == [True, False, True, False, False]
    assert a.volume.tolist() == [100.0, 0.0, 50.0, 0.0, 0.0]
    assert a.blocked.tolist() == [False, False, True, False, False]


def test_a_quarantined_session_off_the_grid_blocks_the_next_grid_session() -> None:
    # The index held no close on GRID[2] (POUL's 2026-09-27 split fell in such a gap).
    grid = [GRID[0], GRID[1], GRID[3], GRID[4]]
    a = align(grid, GRID[:5], [10.0, 10.0, 2.5, 2.5, 2.5], [1.0] * 5, quarantined=[GRID[2]])
    assert a.blocked.tolist() == [False, False, True, False]


def test_find_moves_takes_the_jump_once_and_not_overlapping() -> None:
    close = flat_with_noise()
    close[300:] *= 1.5                    # a +50% repricing on session 300
    a = align(GRID, GRID, close.tolist(), [1.0] * len(GRID))
    moves = find_moves(a, 20)
    assert len(moves) == 1
    m = moves[0]
    assert m.start < 300 <= m.end and m.ret > 0.4
    assert all(x.end <= y.start for x, y in zip(moves, moves[1:]))


def test_a_quarantined_session_is_not_a_move() -> None:
    close = flat_with_noise()
    close[300:] *= 1.5
    a = align(GRID, GRID, close.tolist(), [1.0] * len(GRID), quarantined=[GRID[300]])
    assert find_moves(a, 20) == []


def test_ordinary_swings_of_a_volatile_stock_are_not_moves() -> None:
    a = align(GRID, GRID, flat_with_noise(vol=0.05).tolist(), [1.0] * len(GRID))
    # 30% in 20 sessions is under two of this stock's own 20-session sigmas.
    assert all(abs(np.log1p(m.ret)) >= 2 * m.sigma * np.sqrt(20) for m in find_moves(a, 20, 0.30))


def test_carried_over_closes_do_not_make_a_move() -> None:
    close = flat_with_noise()
    close[300:] *= 1.5
    days = GRID[:290] + [GRID[305]]       # untraded from 290 to 304, one trade at 305, then nothing
    a = align(GRID, days, close[:290].tolist() + [close[305]], [1.0] * 291)
    assert find_moves(a, 20) == []


@pytest.mark.parametrize(("ret", "market", "sector", "who"), [
    (0.30, 0.25, None, "market"),
    (0.30, 0.02, 0.25, "sector"),
    (0.30, 0.02, 0.01, "company"),
    (0.30, 0.10, 0.05, "mixed"),
    (-0.30, -0.30, None, "market"),
    (-0.30, 0.10, None, "company"),      # the market rose: the fall was all the company's
])
def test_classify_move(ret: float, market: float, sector: float | None, who: str) -> None:
    assert classify_move(ret, np.log1p(market), sector) == who


def test_a_small_cap_sell_off_is_broad_not_the_companys() -> None:
    # EGX 30 flat, every other covered stock down 20%: not this company's own news.
    assert classify_move(-0.30, 0.0, -0.10, broad=-0.20) == "broad"
    assert classify_move(-0.30, 0.0, -0.10, broad=-0.02) == "company"


def test_forward_excess_enters_the_next_day_and_nets_the_cost() -> None:
    stock = np.array([10.0, 10.0, 11.0, 12.1, 12.1])
    market = np.array([100.0, 100.0, 100.0, 110.0, 110.0])
    a = align(GRID[:5], GRID[:5], stock.tolist(), [1.0] * 5)
    out = forward_excess(a, market, 2, cost=0.01)
    # signal on day 0 -> enter day 1 (10.0), exit day 3 (12.1): stock +ln1.21, market +ln1.1
    assert out[0] == pytest.approx(np.log(1.21) - np.log(1.1) + np.log(0.99))
    assert np.isnan(out[2]) and np.isnan(out[4])


def test_firings_are_independent_and_excluded_windows_are_consumed() -> None:
    fired = np.array([True, True, False, True, True, False, False, True])
    outcome = np.array([np.nan, 1, 1, 1, 1, 1, 1, 1])
    # 0 is ineligible but consumes 0..2; 3 is taken; 4 is inside its window; 7 is taken
    assert sample_firings(fired, outcome, 3) == [3, 7]


def test_cluster_bootstrap_finds_a_real_difference_and_not_a_fake_one() -> None:
    rng = np.random.default_rng(3)
    clusters = np.repeat(np.arange(60), 10)
    shifted = rng.normal(0.02, 0.05, 600)
    assert cluster_bootstrap(shifted, clusters, 0.0).p_value < 0.01
    null = rng.normal(0.0, 0.05, 600)
    assert cluster_bootstrap(null, clusters, 0.0).p_value > 0.05


def test_cluster_bootstrap_widens_for_correlated_months() -> None:
    rng = np.random.default_rng(4)
    month_effect = np.repeat(rng.normal(0, 0.05, 30), 20)
    values = month_effect + rng.normal(0, 0.01, 600)
    clustered = cluster_bootstrap(values, np.repeat(np.arange(30), 20), 0.0)
    naive = cluster_bootstrap(values, np.arange(600), 0.0)
    assert clustered.high - clustered.low > 2 * (naive.high - naive.low)
