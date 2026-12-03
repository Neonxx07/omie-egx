"""Market cleanliness, verified on worlds where the answer is planted.

A leak is planted as an abnormal move in the sessions before an announcement;
a market-wide shock is planted as the same move in every stock. The test must
find the first and, in its market-comparison form, refuse the second.
"""

from __future__ import annotations

from datetime import date, timedelta

import numpy as np
import pytest

from eventstudy.cleanliness import (
    CleanlinessConfig,
    Side,
    log_returns_from_prices,
    measure_cleanliness,
)

N_DAYS = 400
N_SEC = 40


def grid() -> list[date]:
    start = date(2020, 1, 5)
    return [start + timedelta(days=i) for i in range(N_DAYS)]


def world(seed: int = 1, vol: float = 0.015):
    rng = np.random.default_rng(seed)
    g = grid()
    market = rng.normal(0.0, 0.01, N_DAYS)
    returns, traded = {}, {}
    for k in range(N_SEC):
        returns[f"S{k:02d}"] = 1.0 * market + rng.normal(0.0, vol, N_DAYS)
        traded[f"S{k:02d}"] = np.ones(N_DAYS, dtype=bool)
    return g, returns, traded, market


EVENT_DAYS = list(range(120, 380, 25))   # day-0 indices, well clear of each other


def events_for(sec: str, g: list[date]) -> list[tuple[str, str, date]]:
    return [(f"{sec}-{t}", sec, g[t]) for t in EVENT_DAYS]


def plant(returns, sec: str, size: float, days=(-2, -1)) -> None:
    for t in EVENT_DAYS:
        for d in days:
            returns[sec][t + d] += size


# ---------------------------------------------------------------- detection


#: Planted per-session move. Two sessions of +4% against 1.5% daily noise is
#: a CAR about 3.8 standard deviations out. Detection is still probabilistic
#: -- an unlucky day can cancel a plant -- so tests assert a rate, not 100%.
LEAK = 0.04


def test_a_planted_leak_is_found_by_both_tests() -> None:
    g, returns, traded, market = world()
    plant(returns, "S00", +LEAK)
    result = measure_cleanliness(g, returns, traded, events_for("S00", g), market=market)
    assert result.n_usable == len(EVENT_DAYS)
    assert result.mcs_own is not None and result.mcs_own >= 0.9
    assert result.mcs_market is not None and result.mcs_market >= 0.9


def test_no_leak_gives_roughly_the_nominal_rate() -> None:
    """Pooled over many securities, an honest world lands near 10%."""
    g, returns, traded, market = world(seed=3)
    events = [e for k in range(N_SEC) for e in events_for(f"S{k:02d}", g)]
    result = measure_cleanliness(g, returns, traded, events, market=market)
    assert result.mcs_own is not None and 0.04 < result.mcs_own < 0.17


def test_a_market_wide_move_fools_the_own_test_but_not_the_market_test() -> None:
    """The reason the FCA revised its method (Nov 2024). Without a market
    model, every stock moving together looks like every stock leaking."""
    g, returns, traded, _ = world(seed=4)
    for k in range(N_SEC):
        plant(returns, f"S{k:02d}", +LEAK)
    result = measure_cleanliness(g, returns, traded, events_for("S00", g), market=None)
    assert result.mcs_own is not None and result.mcs_own >= 0.9, "own-history test is fooled"
    assert result.mcs_market is not None and result.mcs_market < 0.5, \
        "market comparison sees everyone moved"


def test_the_side_is_respected() -> None:
    g, returns, traded, market = world(seed=5)
    plant(returns, "S00", -LEAK)
    events = events_for("S00", g)
    up = measure_cleanliness(g, returns, traded, events, market=market,
                             config=CleanlinessConfig(side=Side.UP))
    down = measure_cleanliness(g, returns, traded, events, market=market,
                               config=CleanlinessConfig(side=Side.DOWN))
    assert down.mcs_own is not None and down.mcs_own >= 0.9
    assert up.mcs_own == 0.0


def test_a_move_after_the_announcement_is_not_a_leak() -> None:
    g, returns, traded, market = world(seed=6)
    plant(returns, "S00", +0.05, days=(0, 1))
    result = measure_cleanliness(g, returns, traded, events_for("S00", g), market=market)
    assert result.mcs_own is not None and result.mcs_own < 0.5


# ---------------------------------------------------------------- refusals


def test_thin_trading_is_excluded_not_scored() -> None:
    g, returns, traded, market = world()
    traded["S00"][:] = False
    traded["S00"][::5] = True
    result = measure_cleanliness(g, returns, traded, events_for("S00", g), market=market)
    assert result.n_usable == 0
    assert all(e.excluded and e.excluded.startswith("thin") for e in result.events)


def test_an_unadjusted_bonus_issue_is_excluded_not_called_a_leak() -> None:
    """A −28% one-day step inside the window is an action, not a leak."""
    g, returns, traded, market = world()
    t = EVENT_DAYS[0]
    returns["S00"][t - 30] = np.log(1 / 1.33)
    result = measure_cleanliness(g, returns, traded, [("e", "S00", g[t])], market=market)
    assert result.events[0].excluded and result.events[0].excluded.startswith("jump")


def test_missing_prices_exclude_the_event() -> None:
    g, returns, traded, market = world()
    returns["S00"][EVENT_DAYS[0] - 40] = np.nan
    result = measure_cleanliness(g, returns, traded, [("e", "S00", g[EVENT_DAYS[0]])], market=market)
    assert result.events[0].excluded and result.events[0].excluded.startswith("missing")


def test_too_little_history_excludes_the_event() -> None:
    g, returns, traded, market = world()
    result = measure_cleanliness(g, returns, traded, [("e", "S00", g[30])], market=market)
    assert result.events[0].excluded and result.events[0].excluded.startswith("history")


def test_too_few_peers_skips_only_the_market_test() -> None:
    g, returns, traded, market = world()
    small = {k: returns[k] for k in ("S00", "S01", "S02")}
    result = measure_cleanliness(g, small, traded, events_for("S00", g), market=market)
    assert result.n_usable == len(EVENT_DAYS)
    assert result.mcs_market is None
    assert all(e.market_test_excluded for e in result.events)


def test_repeated_events_do_not_hide_each_other() -> None:
    """Events 25 sessions apart put earlier leaks inside later estimation
    windows. Masking keeps the estimation window clean, as the FCA requires;
    without it, each leak makes the next harder to see."""
    g, returns, traded, market = world(seed=12)
    plant(returns, "S00", +LEAK)
    result = measure_cleanliness(g, returns, traded, events_for("S00", g), market=market)
    later = [e for e in result.events if e.event_day >= g[EVENT_DAYS[3]]]
    assert all(e.excluded is None for e in later)
    assert sum(e.appm_own for e in later) >= 0.9 * len(later)


def test_exclusions_are_counted_in_the_summary() -> None:
    g, returns, traded, market = world()
    result = measure_cleanliness(g, returns, traded,
                                 [("a", "S00", g[30]), ("b", "NOPE", g[200])], market=market)
    assert result.summary()["excluded"] == {"history": 1, "missing": 1}


# ---------------------------------------------------------------- baseline


def test_placebo_measures_the_real_baseline() -> None:
    g, returns, traded, market = world(seed=8)
    result = measure_cleanliness(g, returns, traded, events_for("S00", g), market=market,
                                 placebo_draws=400, seed=1)
    assert result.placebo_draws == 400
    assert result.placebo_own is not None and 0.05 < result.placebo_own < 0.16


def test_a_planted_leak_is_significant_against_the_placebo() -> None:
    g, returns, traded, market = world(seed=9)
    plant(returns, "S00", +LEAK)
    result = measure_cleanliness(g, returns, traded, events_for("S00", g), market=market,
                                 placebo_draws=300, seed=2)
    p = result.p_value_own()
    assert p is not None and p < 0.001


def test_an_honest_world_is_not_significant() -> None:
    g, returns, traded, market = world(seed=10)
    events = [e for k in range(10) for e in events_for(f"S{k:02d}", g)]
    result = measure_cleanliness(g, returns, traded, events, market=market,
                                 placebo_draws=400, seed=3)
    p = result.p_value_own()
    assert p is not None and p > 0.01


def test_placebo_draws_avoid_the_events_themselves() -> None:
    """Drawing an event day as a 'placebo' would contaminate the baseline."""
    g, returns, traded, market = world(seed=11)
    plant(returns, "S00", +0.20)   # huge, so any contamination would show
    only = {"S00": returns["S00"]}
    for k in range(1, 25):
        only[f"S{k:02d}"] = returns[f"S{k:02d}"]
    result = measure_cleanliness(g, only, traded, events_for("S00", g), market=market,
                                 placebo_draws=300, seed=4)
    assert result.placebo_own is not None and result.placebo_own < 0.2


# ---------------------------------------------------------------- plumbing


def test_config_rejects_an_event_window_touching_the_announcement() -> None:
    with pytest.raises(ValueError):
        CleanlinessConfig(event=(-2, 0))
    with pytest.raises(ValueError):
        CleanlinessConfig(estimation=(-70, -1), event=(-2, -1))


def test_returns_from_prices_treat_untraded_days_honestly() -> None:
    days = [date(2026, 1, d) for d in range(1, 7)]
    prices = {days[1]: 100.0, days[2]: 110.0, days[4]: 121.0}
    r, traded = log_returns_from_prices(days, prices)
    assert np.isnan(r[0]) and np.isnan(r[1]), "no return before the first trade"
    assert r[2] == pytest.approx(np.log(1.1))
    assert r[3] == 0.0 and not traded[3]
    assert r[4] == pytest.approx(np.log(1.1)), "the move since the last trade lands on the trade"
    assert list(traded) == [False, True, True, False, True, False]


def test_every_result_reports_its_count() -> None:
    """BRIEF §9: n_observations visible on every statistical output."""
    g, returns, traded, market = world()
    summary = measure_cleanliness(g, returns, traded, events_for("S00", g), market=market).summary()
    assert summary["n_usable"] == len(EVENT_DAYS)
    assert summary["side"] == "up"
