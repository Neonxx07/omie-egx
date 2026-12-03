"""Order costs and the pre-trade check — SYNTHETIC portfolio and prices (test-only)."""

from __future__ import annotations

from datetime import date, timedelta

import numpy as np
import pytest

from trader.check import check_trade
from trader.costs import order_cost, round_trip_fraction
from trader.data import Series
from trader.holdings import Holding, Portfolio
from trader.signals import Direction


def test_order_cost_adds_the_fixed_fee_the_rates_and_the_regulator_minimum() -> None:
    # 2 + 0.1% + 0.01% + 0.01% + max(0.005%, EGP 1) + 0.025% stamp, on EGP 10,000
    assert order_cost(10_000) == pytest.approx(2 + 10 + 1 + 1 + 1 + 2.5)
    assert order_cost(10_000, same_day=True) == pytest.approx(2 + 10 + 1 + 1 + 1 + 1.25)
    assert round_trip_fraction(500) > 3 * round_trip_fraction(20_000), "small orders are dear"
    with pytest.raises(ValueError):
        order_cost(0)


def portfolio(cash: float = 20_000) -> Portfolio:
    held = Holding("AAAA", "stock", 1000, 4.0, 5.0, "test", 300, True, None, ())
    fund = Holding("FUND", "fund", 1000, 70.0, 75.0, "test", 0, None, None, ())
    return Portfolio("test", date(2026, 1, 4), cash, (held, fund))       # total 100,000


def test_a_buy_is_sized_to_the_risk_budget_and_must_beat_cash() -> None:
    r = check_trade("BBBB", Direction.BUY, 10.0, portfolio(cash=30_000), stop=9.5, target=11.0)
    risk = next(c for c in r.checks if c.name == "risk")
    assert r.shares == 2200 and "lose EGP 1,100" in risk.detail       # 1% of 110,000 ÷ 0.5 a share
    assert r.verdict == "PASS"
    low = check_trade("BBBB", Direction.BUY, 10.0, portfolio(), stop=9.5, target=10.1)
    assert low.verdict == "BLOCK" and any(c.name == "beats cash" and c.level == "block" for c in low.checks)


def test_blocks_no_stop_too_little_cash_and_a_short_sale() -> None:
    assert check_trade("BBBB", Direction.BUY, 10.0, portfolio()).verdict == "BLOCK"
    broke = check_trade("BBBB", Direction.BUY, 10.0, portfolio(cash=100), stop=9.5, target=11.0)
    assert any(c.name == "cash" and c.level == "block" for c in broke.checks)
    short = check_trade("BBBB", Direction.SELL, 10.0, portfolio())
    assert short.verdict == "BLOCK"
    exit_ = check_trade("AAAA", Direction.SELL, 5.0, portfolio())
    assert exit_.verdict == "PASS" and exit_.shares == 1000


def test_the_stop_comes_from_history_when_held_and_same_day_needs_t0() -> None:
    days = [date(2025, 1, 1) + timedelta(days=i) for i in range(60)]
    close = 10 * np.exp(np.cumsum(np.tile([0.004, -0.003], 30)))
    s = Series("EGS000000009", "CCCC", days, close, np.ones(60), set())
    r = check_trade("CCCC", Direction.BUY, float(close[-1]), portfolio(), series=s, same_day=True, tier="categoryC")
    assert r.stop is not None and r.stop < close[-1]
    assert any(c.name == "same day" and c.level == "block" for c in r.checks)


def test_exposure_groups_by_what_the_money_follows_and_money_market_is_not_capped() -> None:
    mm = Holding("MMF", "fund", 1000, 50.0, 50.0, "test", 0, None, None, (), "money_market")
    gold = Holding("GLD", "fund", 100, 10.0, 10.0, "test", 0, None, None, (), "gold")
    p = Portfolio("test", date(2026, 1, 4), 0, (mm, gold, portfolio().holdings[0]))
    e = p.exposure()
    assert e["money market"] == pytest.approx(50_000 / 56_000) and e["shares"] == pytest.approx(5_000 / 56_000)
    assert p.over_cap() == []


def test_law153_stamp_is_005_percent_per_side() -> None:
    from trader.costs import BROKER_2026, BROKER_2026_LAW153, order_cost
    assert abs(order_cost(10_000.0, BROKER_2026_LAW153) - order_cost(10_000.0, BROKER_2026) - 2.5) < 1e-9
