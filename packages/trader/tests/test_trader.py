"""EGX Trader on SYNTHETIC price series with known behaviour (test-only, not market data)."""

from __future__ import annotations

from datetime import date, timedelta

import numpy as np
import pytest

from trader.data import Series
from trader.engine import evaluate, plan_for, signal_today
from trader.scan import scan
from trader.signals import (
    MIN_OCCURRENCES, SETUPS, Direction, Evidence, Signal, SignalStatus, rsi, wilson_interval,
)

BREAKOUT = next(s for s in SETUPS if s.name == "breakout_20d")
DAYS = [date(2010, 1, 3) + timedelta(days=i) for i in range(3000)]


def sawtooth(cycles: int = 60, up: int = 30, down: int = 20) -> np.ndarray:
    """Rise 30 sessions, fall 20, repeat: a breakout always has room to run."""
    out, level = [], 100.0
    for _ in range(cycles):
        for _ in range(up):
            level *= 1.01
            out.append(level)
        for _ in range(down):
            level *= 0.99
            out.append(level)
    return np.asarray(out)


def test_no_lookahead_the_live_day_is_not_its_own_evidence() -> None:
    close = sawtooth()
    n = len(close)
    e_full = evaluate(BREAKOUT, DAYS[:n], close, np.ones(n), set())
    assert e_full.last_date is not None and e_full.last_date <= DAYS[n - 1 - 20]


def test_a_persistent_pattern_is_actionable() -> None:
    close = sawtooth()
    n = len(close)
    e = evaluate(BREAKOUT, DAYS[:n], close, np.ones(n), set())
    assert e.occurrences >= MIN_OCCURRENCES and e.hit_rate is not None and e.base_rate is not None
    assert e.hit_rate_interval[0] > e.base_rate and e.p_value < 0.001


def test_random_noise_has_no_edge() -> None:
    rng = np.random.default_rng(7)
    close = 100 * np.exp(np.cumsum(rng.normal(0, 0.01, 2500)))
    sig_evidence = evaluate(BREAKOUT, DAYS[:2500], close, np.ones(2500), set())
    s = Signal("X", "X", "breakout_20d", Direction.BUY, DAYS[0], sig_evidence, None, ("test",))
    assert s.status is not SignalStatus.ACTIONABLE


def test_occurrences_inside_one_outcome_window_count_once() -> None:
    close = np.linspace(100, 300, 400)                    # breaks out every day
    e = evaluate(BREAKOUT, DAYS[:400], close, np.ones(400), set())
    assert e.occurrences == len(range(20, 380, 20))      # one per 20-session window


def test_quarantined_windows_are_excluded_and_counted() -> None:
    close = sawtooth()
    n = len(close)
    clean = evaluate(BREAKOUT, DAYS[:n], close, np.ones(n), set())
    dirty = evaluate(BREAKOUT, DAYS[:n], close, np.ones(n), set(range(0, n, 25)))
    assert dirty.excluded_quarantine > 0 and dirty.occurrences < clean.occurrences
    assert dirty.occurrences + dirty.excluded_quarantine <= clean.occurrences + 1
    assert dirty.hit_rate is None or dirty.hit_rate > 0.9, "exclusion must not substitute later entries"


def test_too_few_occurrences_is_insufficient_evidence() -> None:
    e = Evidence(20, 5, 5, 1.0, wilson_interval(5, 5), 0.5, 0.1, None, None, 0)
    assert Signal("X", "X", "s", Direction.BUY, DAYS[0], e, None, ("t",)).status is SignalStatus.INSUFFICIENT_EVIDENCE


def test_esthmr_can_never_be_a_signal_input() -> None:
    e = Evidence(20, 50, 40, 0.8, wilson_interval(40, 50), 0.5, 0.1, None, None, 0)
    with pytest.raises(ValueError, match="ESTHMR"):
        Signal("X", "X", "s", Direction.BUY, DAYS[0], e, None, ("ESTHMR investor_flows",))


def test_plan_uses_a_two_sigma_week_stop_and_two_r_target() -> None:
    rng = np.random.default_rng(3)
    close = 100 * np.exp(np.cumsum(rng.normal(0, 0.01, 40)))
    p, why = plan_for(Direction.BUY, close)
    assert p is not None and why == ""
    assert p.stop < p.entry < p.target and p.target - p.entry == pytest.approx(2 * (p.entry - p.stop))
    s, _ = plan_for(Direction.SELL, close)
    assert s is not None and s.target < s.entry < s.stop


def test_no_plan_when_the_stop_would_risk_too_much_or_the_target_is_impossible() -> None:
    rng = np.random.default_rng(4)
    wild = 100 * np.exp(np.cumsum(rng.normal(0, 0.08, 40)))     # 8% daily moves
    p, why = plan_for(Direction.SELL, wild)
    assert p is None and "risk" in why


def test_rsi_bounds_and_direction() -> None:
    up = np.linspace(100, 200, 60)
    assert rsi(up)[-1] == 100.0
    down = np.linspace(200, 100, 60)
    assert rsi(down)[-1] < 1


def test_luck_across_many_pairs_is_not_actionable() -> None:
    """124 noise series scanned together: BH keeps lucky pairs out."""
    rng = np.random.default_rng(11)
    market = []
    for i in range(31):
        close = 100 * np.exp(np.cumsum(rng.normal(0, 0.015, 2500)))
        market.append(Series(f"EGSNOISE{i:04d}", f"N{i}", DAYS[:2500], close, np.ones(2500), set(),
                             "categoryA", True))
    assert not [r for r in scan(market) if r.signal.status is SignalStatus.ACTIONABLE]


def test_bh_q_values_are_monotone_and_never_below_p() -> None:
    from trader.signals import benjamini_hochberg
    p = [0.001, 0.04, 0.03, 0.5]
    q = benjamini_hochberg(p)
    assert all(qi >= pi for qi, pi in zip(q, p)) and q[0] == pytest.approx(0.004)


def test_wilson_interval_contains_the_rate() -> None:
    lo, hi = wilson_interval(30, 50)
    assert lo < 0.6 < hi and 0 <= lo and hi <= 1


def test_scan_states_egx_rules_and_ranks_actionable_first() -> None:
    close = sawtooth(cycles=60)[: 50 * 50 + 25]            # 25 sessions into a rise: breakout fires today
    n = len(close)
    tradable = Series("EGSAAAAAA001", "AAAA", DAYS[:n], close, np.ones(n), set(), "categoryA", False)
    illiquid = Series("EGSBBBBBB001", "BBBB", DAYS[:n], close, np.ones(n), set(), "categoryD", False)
    results = scan([tradable, illiquid])
    assert results and all(r.signal.setup == "breakout_20d" for r in results[:2])
    by = {r.signal.ticker: r for r in results if r.signal.setup == "breakout_20d"}
    assert by["AAAA"].t0_eligible and not by["BBBB"].t0_eligible
    assert any("T+0" in c for c in by["BBBB"].caveats)
    assert results[0].signal.status is SignalStatus.ACTIONABLE


def test_no_signal_when_today_is_inside_a_quarantine() -> None:
    close = sawtooth()[:1525]
    n = len(close)
    assert signal_today(BREAKOUT, "X", "X", DAYS[:n], close, np.ones(n), {n - 3}, ("t",)) is None


# ---------------------------------------------------------------- sizing (synthetic numbers)

from trader.sizing import Limits, close_trade, size_position  # noqa: E402


def test_sizing_reports_the_binding_limit() -> None:
    lim = Limits(capital=100_000, max_loss_fraction=0.01, position_cap_fraction=0.20)
    s = size_position(Direction.BUY, entry=50.0, stop=48.0, limits=lim)      # 1,000 EGP risk / 2 per share
    assert (s.shares, s.binding_limit, s.max_loss) == (400, "position cap", 800.0)
    t = size_position(Direction.BUY, entry=10.0, stop=9.0, limits=lim)       # 1,000 / 1 = 1,000; cap 2,000
    assert (t.shares, t.binding_limit) == (1000, "max loss")


def test_sizing_refuses_a_stop_on_the_wrong_side() -> None:
    with pytest.raises(ValueError, match="losing side"):
        size_position(Direction.SELL, entry=50.0, stop=48.0, limits=Limits(10_000))


def test_paper_trade_pnl_and_r_multiple_for_both_directions() -> None:
    assert close_trade(Direction.BUY, 50.0, 54.0, 100, 2.0) == pytest.approx(type(close_trade(Direction.BUY, 1, 1, 1, 1))(400.0, 2.0))
    r = close_trade(Direction.SELL, 50.0, 51.0, 100, 2.0)
    assert r.pnl == pytest.approx(-100.0) and r.r_multiple == pytest.approx(-0.5)
