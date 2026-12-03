"""Trend-rule regime and the Eye's bottom line — SYNTHETIC series (test-only)."""

from __future__ import annotations

from datetime import date, timedelta

import numpy as np
import pytest

from trader.eye import Brief, OwnerSettings, render
from trader.regime import backtest, regime_state

DAYS = [date(2005, 1, 2) + timedelta(days=i) for i in range(4000)]


def crash_then_recovery() -> np.ndarray:
    """Up 400 sessions, down 40% over 200, flat-up after: the rule should dodge the fall."""
    up = 100 * np.cumprod(np.full(400, 1.002))
    down = up[-1] * np.cumprod(np.full(200, 0.9975))
    rec = down[-1] * np.cumprod(np.full(400, 1.0015))
    return np.concatenate([up, down, rec])


def test_the_rule_dodges_a_long_fall_and_its_drawdown_is_smaller() -> None:
    close = crash_then_recovery()
    r = backtest(DAYS[: len(close)], close, lambda d: 0.10, cost=0.003)
    assert r.trend_max_drawdown > r.buy_hold_max_drawdown
    assert r.trend_per_year > r.buy_hold_per_year and r.switches >= 2


def test_cash_compounds_at_the_given_rate() -> None:
    close = np.full(800, 100.0)
    r = backtest(DAYS[:800], close, lambda d: 0.19)
    assert r.cash_per_year == pytest.approx(0.19, abs=0.002)
    assert r.trend_per_year == pytest.approx(0.19, abs=0.002), "never above its average → always in cash"


def test_state_reads_below_every_average_as_cash() -> None:
    close = crash_then_recovery()[:600]
    s = regime_state(DAYS[:600], close)
    assert s.consensus == "IN CASH" and s.drawdown_from_high < -0.3


def test_the_bottom_line_states_the_yardstick_and_never_claims_certainty() -> None:
    close = crash_then_recovery()[:600]
    s = regime_state(DAYS[:600], close)
    rec = backtest(DAYS[:600], close, lambda d: 0.19)
    brief = Brief(DAYS[599], OwnerSettings(0.19, "test"), s, rec, None, {"rose": 1, "fell": 2, "unchanged": 0},
                  None, {}, [], [], [])
    lines = brief.bottom_line
    assert "≈ 1.46% a month" in lines[0]
    assert any("hold cash" in x for x in lines)
    assert lines[-1].startswith("None of this is certain")
    assert "# OMIE Eye" in render(brief)


def test_flows_are_net_buys_minus_sells(tmp_path) -> None:
    """SYNTHETIC investor-statistics capture: net = buy − sell, labelled as all instruments."""
    import json
    from trader.eye import _latest
    d = tmp_path / "raw" / "daily" / "2026-01-04"
    d.mkdir(parents=True)
    (d / "investor-statistics.json").write_text(json.dumps({"data": {"invsetorsStatistics": {
        "buyEg": 10.0e9, "sellEg": 12.5e9, "buyF": 3.0e9, "sellF": 1.0e9, "egTotal": 22.5e9}}}))
    _, inv = _latest(tmp_path, "investor-statistics")
    stats = inv["data"]["invsetorsStatistics"]
    assert stats["buyEg"] - stats["sellEg"] == -2.5e9 and stats["buyF"] - stats["sellF"] == 2.0e9


def test_holdings_are_valued_on_egx_closes_and_funds_keep_the_entered_price(tmp_path) -> None:
    """SYNTHETIC holdings and capture (test-only): one stock with history, one without, one fund."""
    import json

    from trader.data import Series
    from trader.eye import _portfolio_lines
    from trader.holdings import load_portfolio

    d = tmp_path / "raw" / "daily" / "2026-01-04"
    d.mkdir(parents=True)
    (d / "market-watch.json").write_text(json.dumps({"data": {"data": [
        {"isin": "EGS000000001", "reuters": "AAAA.CA", "closePrice": 12.0, "volume": 1, "writeTime": "202601041530"},
        {"isin": "EGS000000002", "reuters": "BBBB.CA", "closePrice": 3.0, "volume": 1, "writeTime": "202601041530"}]}}))
    (tmp_path / "reference").mkdir()
    (tmp_path / "reference" / "holdings.json").write_text(json.dumps({
        "source": "test", "as_of": "2026-01-04", "cash_egp": 1000, "positions": [
            {"ticker": "AAAA", "kind": "stock", "units": 100, "cost": 10.0},
            {"ticker": "BBBB", "kind": "stock", "units": 100, "cost": 4.0},
            {"ticker": "FUND", "kind": "fund", "units": 500, "cost": 10.0, "price": 11.0}]}))
    close = np.linspace(20.0, 12.0, 300)                      # long fall: below its own 200-day average
    market = [Series("EGS000000001", "AAAA", DAYS[:300], close, np.ones(300), set())]
    p = load_portfolio(tmp_path, market, [])
    assert p is not None
    a, b, f = p.holdings
    assert a.price == 12.0 and a.above_trend is False and a.gain == pytest.approx(200.0)
    assert b.price == 3.0 and b.above_trend is None and b.sessions_held == 1
    assert f.price == 11.0 and f.price_basis.startswith("your broker")
    assert p.total == pytest.approx(1000 + 1200 + 300 + 5500)
    lines = _portfolio_lines(p)
    assert any("cap: FUND (69%)" in x for x in lines)
    assert any("below their own 200-day average: AAAA" in x for x in lines)
    assert any("cannot yet judge the trend of 1 of your 2 stocks: BBBB (no price history yet)" in x for x in lines)


def test_the_switch_names_the_funds_and_how_long_the_state_has_held() -> None:
    """SYNTHETIC series (test-only): a rise, then a fall below the 200-day average."""
    from trader.eye import _switch_line
    from trader.holdings import Portfolio

    close = np.concatenate([np.linspace(100.0, 200.0, 400), np.linspace(200.0, 150.0, 60)])
    g = regime_state(DAYS[:460], close)
    first, sessions = g.since[200]
    assert g.in_market[200] is False and 1 < sessions < 60 and first == DAYS[460 - sessions]
    p = Portfolio("test", DAYS[0], 0.0, (), index_fund="IDX30", cash_fund="MMF")
    line = _switch_line(g, 200, p)
    assert "hold MMF, not IDX30" in line and f"unchanged since {first}" in line and "closes above" in line
    assert "your EGX 30 index fund" in _switch_line(g, 200, None)

    crossed = regime_state(DAYS[:401], np.concatenate([close[:400], [100.0]]))
    assert crossed.since[200][1] == 1 and "crossed its 200-day average today" in _switch_line(crossed, 200, p)
