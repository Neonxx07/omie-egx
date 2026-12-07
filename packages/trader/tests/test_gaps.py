"""S23 gap maths on made-up series: same-date returns, the equal-weighted market, episodes, features, BH."""

from __future__ import annotations

import numpy as np
import pytest

from trader.gaps import bh_qvalues, episodes, ew_index, price_features, window_return


def test_the_equal_weighted_market_ignores_carried_forward_closes() -> None:
    closes = np.array([[10.0, 11.0, 11.0], [20.0, 20.0, 22.0]])
    traded = np.array([[True, True, False], [True, True, True]])
    idx = ew_index(closes, traded)
    # day 1: mean(+10%, 0%) = +5%; day 2: only stock 2 traded both days: +10%
    assert idx == pytest.approx([1.0, 1.05, 1.155])


def test_a_window_with_too_few_trades_or_no_price_has_no_return() -> None:
    s = np.array([np.nan, 10.0, 10.0, 10.0, 12.0])
    assert window_return(s, 0, 4) is None
    assert window_return(s, 1, 4) == pytest.approx(0.2)
    assert window_return(s, 1, 4, np.array([True, True, False, False, False])) is None


def test_a_relative_move_is_one_episode_however_long_it_runs() -> None:
    rng = np.random.default_rng(1)
    n = 400
    market = np.cumprod(1 + rng.normal(0, 0.005, n)).astype(np.float64)
    stock = market * np.cumprod(1 + rng.normal(0, 0.005, n))
    stock[300:360] *= np.linspace(1.0, 2.0, 60)          # a steady doubling against the market
    stock[360:] *= 2.0
    eps = episodes(stock, np.ones(n, dtype=bool), market, horizon=60, threshold=0.4)
    assert len(eps) == 1 and 295 <= eps[0].start <= 300 and eps[0].relative > 0.8


def test_features_use_only_sessions_up_to_t() -> None:
    n = 300
    stock = np.linspace(10, 20, n)
    market = np.ones(n)
    traded = np.ones(n, dtype=bool)
    value = np.ones(n)
    before = price_features(stock, traded, value, market, 260)
    stock[261:] = 1.0                                      # a later crash must not change the past
    assert price_features(stock, traded, value, market, 260) == before
    assert before["off_high"] == pytest.approx(0.0) and before["turnover_trend"] == pytest.approx(1.0)


def test_bh_q_values() -> None:
    assert bh_qvalues([0.01, 0.04, 0.03, 0.5]) == pytest.approx([0.04, 0.0533333, 0.0533333, 0.5], rel=1e-4)


def test_a_split_seen_in_egx_prev_close_back_adjusts_earlier_prices_but_a_dividend_does_not() -> None:
    from trader.gaps import action_factors

    closes = [120.0, 118.0, 49.7, 50.0, 45.0]
    prev = [None, 120.0, 41.42, 49.7, 50.0 - 5.0]        # 2.85-for-1 on day 2; a 5.0 dividend on day 4
    f = action_factors(closes, prev, [0.0, 0.0, 0.0, 0.0, 5.0])
    adjusted = [c * k for c, k in zip(closes, f, strict=True)]
    assert f[2:] == [1.0, 1.0, 1.0]
    assert adjusted[2] / adjusted[1] - 1 == pytest.approx(49.7 / 41.42 - 1)   # +20%, not -58%


def test_a_one_day_glitch_is_dropped_and_a_wrong_reference_adjusts_nothing() -> None:
    from trader.gaps import action_factors, glitches

    assert glitches([14.04, 14.06, 0.037, 14.03, 13.89]) == [False, False, True, False, False]
    # ODIN 2023-07-26: a smooth day (1.24 -> 1.17) under a wrong reference (0.208): no adjustment
    assert action_factors([1.24, 1.17], [None, 0.208], [0.0, 0.0]) == [1.0, 1.0]


def test_independent_runs_merge_consecutive_quarters() -> None:
    from trader.gaps import independent_runs
    dates = [1, 2, 3, 4, 5]
    members = [("A", 1), ("A", 2), ("A", 4), ("B", 2), ("B", 3), ("B", 4)]
    assert independent_runs(members, dates) == 3        # A 1-2, A 4, B 2-4


def test_s23_flags_on_a_made_up_quarter() -> None:
    from trader.gaps import s23_flags
    isins = [f"S{k:02d}" for k in range(40)]
    cuts = {"value": {i: k % 3 for k, i in enumerate(isins)}, "quality": {i: 1 for i in isins},
            "rs_1m": {i: 2 for i in isins}, "off_high": {i: 2 for i in isins}}
    rs3 = {i: float(k) for k, i in enumerate(isins)}
    now = {i: 0.1 for i in isins}
    before = {"S00": 0.5, "S03": 0.3, "S01": 0.9}
    f = s23_flags(cuts, rs3, now, before)
    assert f["value low & quality mid"] == sorted(i for k, i in enumerate(isins) if k % 3 == 0)
    assert f["value mid & rs_1m low"] == [] and f["quality high & rs_1m low"] == []
    assert f["top 5% three-month gainers"] == ["S38", "S39"]          # 2 of 40
    assert f["became expensive within a year"] == ["S00"]             # S03 fell 0.2; S01 is not in the dearest third
