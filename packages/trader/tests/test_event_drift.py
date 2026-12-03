"""Event drift: entry after the news, a fixed exit, the universe and the cost taken off."""

from __future__ import annotations

from datetime import date, timedelta

import pytest

from trader.event_drift import (
    Event,
    EventReturn,
    block_bootstrap_mean,
    event_returns,
    quintile_portfolios,
    surprise,
)


def sessions(start: date, count: int) -> list[date]:
    """Consecutive days, each one a market session: simple and unambiguous."""
    return [start + timedelta(days=i) for i in range(count)]


def series(values: list[float], days: list[date]) -> dict[date, float]:
    return dict(zip(days, values))


def flat(price: float, days: list[date]) -> dict[date, float]:
    return {day: price for day in days}


def test_surprise_is_the_change_over_the_comparative_clipped_both_sides() -> None:
    assert surprise(120.0, 100.0) == pytest.approx(0.2)
    assert surprise(80.0, 100.0) == pytest.approx(-0.2)
    assert surprise(1_000.0, 100.0) == 5.0
    assert surprise(-1_000.0, 100.0) == -5.0
    assert surprise(1_000.0, 100.0, clip=2.0) == 2.0
    assert surprise(120.0, 0.0) is None
    assert surprise(None, 100.0) is None
    assert surprise(120.0, None) is None


def test_entry_is_strictly_after_the_announcement_day_even_if_the_stock_trades() -> None:
    days = sessions(date(2020, 1, 1), 10)
    closes = {"A": flat(10.0, days), "B": flat(20.0, days)}

    (row,) = event_returns(closes, [Event("A", days[3], 1.0)],
                           hold=1, cost=0.0, min_history=0)

    assert row.entry == days[4]


def test_an_announcement_on_a_non_trading_day_enters_at_the_next_session() -> None:
    days = [date(2020, 1, 1), date(2020, 1, 2), date(2020, 1, 6), date(2020, 1, 7)]
    announced = date(2020, 1, 3)                  # between sessions: no trading
    closes = {"A": series([10.0, 11.0, 12.0, 13.0], days),
              "B": series([20.0, 21.0, 22.0, 23.0], days)}

    (row,) = event_returns(closes, [Event("A", announced, 1.0)],
                           hold=1, cost=0.0, min_history=0)

    assert row.entry == date(2020, 1, 6)


def test_exit_is_hold_sessions_on_and_a_missing_close_uses_the_prior_one() -> None:
    days = sessions(date(2020, 1, 1), 10)
    a = {day: 10.0 for day in days}
    a[days[4]] = 12.0                             # last close before the exit session
    a[days[6]] = 99.0                             # after the exit: must not be used
    del a[days[5]]                                # the stock misses the exit session
    closes = {"A": a, "B": flat(20.0, days)}

    (row,) = event_returns(closes, [Event("A", days[0], 1.0)],
                           hold=4, cost=0.0, min_history=0)

    assert row.entry == days[1]
    assert row.exit == days[5]
    assert row.stock == pytest.approx(12.0 / 10.0 - 1)


def test_benchmark_excludes_the_event_stock_and_matches_the_hand_mean() -> None:
    days = sessions(date(2020, 1, 1), 10)
    entry, exit_ = days[2], days[4]
    a = flat(10.0, days)
    a[exit_] = 11.0                               # the event stock: +10%
    b = flat(20.0, days)
    b[exit_] = 21.0                               # +5%
    c = flat(30.0, days)
    c[exit_] = 33.0                               # +10%
    late = {days[3]: 100.0, days[4]: 200.0}       # no close on or before entry: excluded
    closes = {"A": a, "B": b, "C": c, "D": late}

    (row,) = event_returns(closes, [Event("A", days[1], 1.0)],
                           hold=2, cost=0.0, min_history=0)

    assert row.stock == pytest.approx(0.10)
    assert row.benchmark == pytest.approx((0.05 + 0.10) / 2)


def test_net_excess_is_stock_minus_benchmark_minus_cost() -> None:
    days = sessions(date(2020, 1, 1), 10)
    a = flat(10.0, days)
    a[days[4]] = 11.0
    b = flat(20.0, days)
    b[days[4]] = 21.0
    closes = {"A": a, "B": b}

    (row,) = event_returns(closes, [Event("A", days[1], 1.0)],
                           hold=2, cost=0.015, min_history=0)

    assert row.net_excess == row.stock - row.benchmark - 0.015


def test_events_are_skipped_for_unknown_stock_short_history_or_short_data() -> None:
    days = sessions(date(2020, 1, 1), 20)
    closes = {"A": flat(10.0, days), "B": flat(20.0, days)}

    assert event_returns(closes, [Event("ZZZ", days[1], 1.0)],
                         hold=1, cost=0.0, min_history=0) == []
    assert event_returns(closes, [Event("A", days[1], 1.0)],
                         hold=1, cost=0.0, min_history=5) == []
    assert len(event_returns(closes, [Event("A", days[8], 1.0)],
                             hold=1, cost=0.0, min_history=5)) == 1
    assert event_returns(closes, [Event("A", days[8], 1.0)],
                         hold=60, cost=0.0, min_history=0) == []


def test_no_close_before_entry_or_after_exit_can_change_the_row() -> None:
    days = sessions(date(2020, 1, 1), 20)
    announced = days[5]
    closes = {
        "A": series([10.0 + i for i in range(20)], days),
        "B": series([20.0 + 0.5 * i for i in range(20)], days),
        "C": series([30.0 - 0.1 * i for i in range(20)], days),
    }
    event = Event("A", announced, 1.0)
    base = event_returns(closes, [event], hold=3, cost=0.015, min_history=0)
    assert len(base) == 1
    row = base[0]
    assert row.entry == days[6] and row.exit == days[9]

    changed = {isin: dict(series) for isin, series in closes.items()}
    changed["A"][days[10]] *= 5.0                 # strictly after the exit
    changed["A"][days[0]] *= 2.0                  # strictly before entry
    changed["A"][announced] *= 3.0                # the announcement day itself
    changed["B"][days[19]] *= 4.0                 # a benchmark stock after the exit

    assert event_returns(changed, [event], hold=3, cost=0.015, min_history=0) == base


def row(isin: str, announced: date) -> EventReturn:
    return EventReturn(isin, announced, announced, announced, 0.0, 0.0, 0.0)


def test_quintiles_take_the_top_and_bottom_fifths_within_a_quarter() -> None:
    days = [date(2020, 1, day) for day in range(1, 11)]
    rows = [row(f"S{i}", days[i]) for i in range(10)]
    scores = {(f"S{i}", days[i]): float(i) for i in range(10)}

    out = quintile_portfolios(rows, scores)

    assert {r.isin for r in out["top"]} == {"S8", "S9"}
    assert {r.isin for r in out["bottom"]} == {"S0", "S1"}


def test_a_quarter_with_four_rows_contributes_nothing_and_quarters_are_separate() -> None:
    days = [date(2020, 1, day) for day in range(1, 11)]
    rows = [row(f"S{i}", days[i]) for i in range(10)]
    scores = {(f"S{i}", days[i]): float(i) for i in range(10)}

    small_days = [date(2020, 4, day) for day in range(1, 5)]
    small = [row(f"T{i}", small_days[i]) for i in range(4)]
    small_scores = {(f"T{i}", small_days[i]): float(i) for i in range(4)}

    out = quintile_portfolios(rows + small, scores | small_scores)
    assert {r.isin for r in out["top"]} == {"S8", "S9"}
    assert {r.isin for r in out["bottom"]} == {"S0", "S1"}

    third_days = [date(2020, 7, day) for day in range(1, 6)]
    third = [row(f"U{i}", third_days[i]) for i in range(5)]
    third_scores = {(f"U{i}", third_days[i]): float(10 + i) for i in range(5)}

    out = quintile_portfolios(rows + small + third, scores | small_scores | third_scores)
    assert {r.isin for r in out["top"]} == {"S8", "S9", "U4"}
    assert {r.isin for r in out["bottom"]} == {"S0", "S1", "U0"}


def test_quintile_ties_are_broken_by_isin() -> None:
    days = [date(2020, 1, day) for day in range(1, 6)]
    names = ["E", "D", "C", "B", "A"]
    rows = [row(name, days[i]) for i, name in enumerate(names)]
    scores = {(name, days[i]): 1.0 for i, name in enumerate(names)}

    out = quintile_portfolios(rows, scores)

    assert [r.isin for r in out["top"]] == ["E"]
    assert [r.isin for r in out["bottom"]] == ["A"]


def test_block_bootstrap_is_deterministic_and_its_bounds_contain_the_mean() -> None:
    values = {"2020-01": [1.0, 2.0], "2020-02": [0.5], "2020-03": [-1.0, 3.0, 4.0]}

    first = block_bootstrap_mean(values, resamples=2_000, seed=7)
    again = block_bootstrap_mean(values, resamples=2_000, seed=7)
    assert first == again

    point, lower, upper = first
    assert lower <= point <= upper
    assert point == pytest.approx((1.0 + 2.0 + 0.5 - 1.0 + 3.0 + 4.0) / 6)


def test_a_single_month_gives_a_zero_width_interval() -> None:
    point, lower, upper = block_bootstrap_mean({"2020-01": [1.0, 2.0, 3.0]})
    assert point == lower == upper == 2.0


def test_block_bootstrap_rejects_empty_input() -> None:
    with pytest.raises(ValueError):
        block_bootstrap_mean({})
