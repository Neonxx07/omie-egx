"""The card case counter (trader.case_count) — SYNTHETIC data (test-only)."""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any

import polars as pl
import pytest

from trader.case_count import (
    CAP,
    CHECK_DRIFT,
    COUNT_SCHEMA,
    QUALIFY_EDGE,
    TICKET_EGP,
    Case,
    cases,
    episodes,
    outcome,
    round_trip_cost,
    summarize,
    usual_rates,
    verdicts,
)
from trader.costs import BROKER_2026_LAW153, order_cost

DAILY_SCHEMA = {
    "isin": pl.Utf8,
    "trade_date": pl.Date,
    "high": pl.Float64,
    "low": pl.Float64,
    "close": pl.Float64,
}

FRAME_SCHEMA = {
    "isin": pl.Utf8,
    "trade_date": pl.Date,
    "types": pl.List(pl.Utf8),
}

START = date(2023, 1, 2)


def _sessions(count: int) -> list[date]:
    return [START + timedelta(days=i) for i in range(count)]


def _bar(isin: str, day: date, close: float, *, spread: float = 0.0) -> dict[str, Any]:
    return {
        "isin": isin, "trade_date": day,
        "high": close + spread, "low": close - spread, "close": close,
    }


# ---------------------------------------------------------------- test 1


def test_round_trip_cost_is_both_sides_of_law_153_fees_plus_the_spread() -> None:
    fee_share = order_cost(TICKET_EGP, BROKER_2026_LAW153) / TICKET_EGP
    assert round_trip_cost([10.0] * 20, [10.0] * 20) == pytest.approx(2 * fee_share)
    assert round_trip_cost([11.0, 10.5] * 10, [9.0, 9.5] * 10) > 2 * fee_share


# ---------------------------------------------------------------- test 2


def test_episodes_need_a_quiet_stretch_and_separated_windows() -> None:
    days = _sessions(160)
    daily = pl.DataFrame(
        [_bar(isin, day, 10.0) for isin in ("TEN", "NINETEEN", "TWENTY", "SOON") for day in days],
        schema=DAILY_SCHEMA,
    )
    inside = {
        "TEN": set(range(20, 30)),           # in for ten sessions: one episode
        "NINETEEN": {20, 61, 81},            # 19 quiet sessions before 81: no new episode
        "TWENTY": {20, 81},                  # 20 quiet and entry + 60: a new episode
        "SOON": {20, 41},                    # 20 quiet but only 40 sessions since entry
    }
    frame = pl.DataFrame(
        [{"isin": isin, "trade_date": days[index], "types": ["R1"]}
         for isin, indexes in inside.items() for index in sorted(indexes)],
        schema=FRAME_SCHEMA,
    )

    assert episodes(frame, daily, "R1") == [
        ("NINETEEN", days[20]),
        ("SOON", days[20]),
        ("TEN", days[20]),
        ("TWENTY", days[20]),
        ("TWENTY", days[81]),
    ]


# ---------------------------------------------------------------- test 3


def test_outcome_needs_more_than_the_move_after_costs_and_a_finished_window() -> None:
    exact = outcome([100.0, 110.0], 0, 1, "rise", 0.01)
    assert exact is not None
    assert exact[0] is False                 # exactly 10% does not clear the cost
    assert exact[1] == pytest.approx(0.10)
    assert exact[2] == pytest.approx(0.10)

    beyond = outcome([100.0, 112.0], 0, 1, "rise", 0.01)
    assert beyond is not None and beyond[0] is True

    exact_fall = outcome([100.0, 90.0], 0, 1, "fall", 0.01)
    assert exact_fall is not None and exact_fall[0] is False
    beyond_fall = outcome([100.0, 88.0], 0, 1, "fall", 0.01)
    assert beyond_fall is not None and beyond_fall[0] is True
    assert beyond_fall[2] == pytest.approx(-0.12)

    assert outcome([100.0, 110.0], 0, 2, "rise", 0.0) is None


def test_cases_enter_on_the_session_after_the_signal() -> None:
    days = _sessions(50)
    closes = [100.0] * 22 + [112.0] * 28
    daily = pl.DataFrame(
        [_bar("S", day, close) for day, close in zip(days, closes)],
        schema=DAILY_SCHEMA,
    )
    frame = pl.DataFrame(
        [{"isin": "S", "trade_date": days[20], "types": ["R1"]}],
        schema=FRAME_SCHEMA,
    )

    counted = cases(frame, daily, "R1", 20)
    assert len(counted) == 1
    case = counted[0]
    assert case.signal == days[20]
    assert case.entry == days[21]
    assert case.entry_close == 100.0
    assert case.hit is True


# ---------------------------------------------------------------- test 4


def test_usual_rates_count_every_pool_stock_on_the_months_first_session() -> None:
    days = _sessions(40)
    rows = []
    for index, day in enumerate(days):
        rows.append(_bar("A", day, 112.0 if index >= 2 else 100.0))
        rows.append(_bar("B", day, 100.0))
    daily = pl.DataFrame(rows, schema=DAILY_SCHEMA)
    frame = pl.DataFrame(
        [{"isin": isin, "trade_date": days[0], "types": []} for isin in ("A", "B")],
        schema=FRAME_SCHEMA,
    )

    assert usual_rates(frame, daily, ["2023-01"], 20, "rise") == {"2023-01": 0.5}


# ---------------------------------------------------------------- test 5


def _case(day: date, hit: bool, *, isin: str = "A") -> Case:
    return Case("R1", isin, day, day, 10.0, 0.0, hit, 0.0, 0.0)


def test_summarize_averages_monthly_rates_and_holds_the_seed() -> None:
    type_cases = [
        _case(date(2023, 1, 10), True),                    # January: 1 of 1
        _case(date(2023, 2, 10), False),                   # February: 0 of 2
        _case(date(2023, 2, 20), False),
        _case(date(2023, 3, 10), True),                    # March: 1 of 1
    ]
    usual = {"2023-01": 0.4, "2023-02": 0.5, "2023-03": 0.6}

    summary = summarize(type_cases, usual)
    assert summary["chance"] == pytest.approx(2 / 3)       # mean of 1, 0, 1 (not 2 of 4)
    assert summary["usual"] == pytest.approx(0.5)
    assert summary["edge"] == pytest.approx(2 / 3 - 0.5)

    again = summarize(type_cases, usual)
    assert summary["lo90"] == again["lo90"]


def test_summarize_is_not_enough_below_any_minimum() -> None:
    twelves = [_case(date(2023, month, 5), False, isin=f"S{month % 10}") for month in range(1, 13)]
    extras = [_case(date(2023, 1 + i % 12, 20), False, isin=f"S{i % 10}")
              for i in range(17)]
    assert summarize(twelves + extras, {})["enough"] is False        # 29 episodes

    thirty = twelves + extras + [_case(date(2023, 1, 25), False, isin="S0")]
    assert summarize(thirty, {})["enough"] is True                   # 30 / 12 / 10

    eleven_months = [_case(date(2023, 1 + i % 11, 5 + i // 11), False, isin=f"S{i % 10}")
                     for i in range(30)]
    assert summarize(eleven_months, {})["enough"] is False           # only 11 months

    nine_stocks = [_case(date(2023, 1 + i % 12, 5), False, isin=f"S{i % 9}")
                   for i in range(30)]
    assert summarize(nine_stocks, {})["enough"] is False             # only 9 stocks


# ---------------------------------------------------------------- test 6


def _row(
    type_id: str,
    expects: str,
    window: int,
    period: str,
    *,
    chance: float | None,
    usual: float | None,
    edge: float | None,
    lo90: float = 0.05,
    enough: bool = True,
) -> dict[str, Any]:
    return {
        "type": type_id, "expects": expects, "window": window, "period": period,
        "episodes": 40, "months": 14, "stocks": 12, "hits": 20,
        "chance": chance, "usual": usual, "edge": edge, "lo90": lo90, "hi90": 0.2,
        "median_end": 0.0, "q25_end": -0.1, "q75_end": 0.1, "median_peak_hits": 0.2,
        "enough": enough,
    }


def test_verdicts_pick_the_better_window_and_apply_the_pass_rule() -> None:
    rows = [
        # R1: the 60-session build edge is larger, so 60 is chosen; check drifts 15 points.
        _row("R1", "rise", 20, "build", chance=0.60, usual=0.45, edge=0.15),
        _row("R1", "rise", 20, "check", chance=0.60, usual=0.45, edge=0.15),
        _row("R1", "rise", 60, "build", chance=0.70, usual=0.45, edge=0.25),
        _row("R1", "rise", 60, "check", chance=0.55, usual=0.45, edge=0.10),
        # R2: qualifies and passes; shown is capped at 80%.
        _row("R2", "rise", 20, "build", chance=0.90, usual=0.70, edge=0.20),
        _row("R2", "rise", 20, "check", chance=0.95, usual=0.75, edge=0.20),
        _row("R2", "rise", 60, "build", chance=0.60, usual=0.45, edge=0.15),
        _row("R2", "rise", 60, "check", chance=0.60, usual=0.45, edge=0.15),
        # R3: equal build edges choose the 20-session window.
        _row("R3", "rise", 20, "build", chance=0.55, usual=0.35, edge=0.20),
        _row("R3", "rise", 20, "check", chance=0.55, usual=0.35, edge=0.20),
        _row("R3", "rise", 60, "build", chance=0.60, usual=0.40, edge=0.20),
        _row("R3", "rise", 60, "check", chance=0.60, usual=0.40, edge=0.20),
        # R4: enough evidence but an edge under the 10-point qualification.
        _row("R4", "rise", 20, "build", chance=0.50, usual=0.45, edge=0.05),
        _row("R4", "rise", 20, "check", chance=0.50, usual=0.45, edge=0.05),
    ]
    table = pl.DataFrame(rows, schema=COUNT_SCHEMA)

    verdict = {row["type"]: row for row in verdicts(table).rows(named=True)}

    assert verdict["R1"]["window"] == 60
    assert verdict["R1"]["status"] == "fails check"
    assert abs(0.70 - 0.55) > CHECK_DRIFT
    assert verdict["R1"]["shown"] == pytest.approx(0.45 + 0.5 * (0.55 - 0.45))

    assert verdict["R2"]["window"] == 20
    assert verdict["R2"]["status"] == "passes"
    assert verdict["R2"]["passes"] is True
    assert verdict["R2"]["shown"] == pytest.approx(CAP)

    assert verdict["R3"]["window"] == 20

    assert verdict["R4"]["status"] == "does not qualify"
    assert verdict["R4"]["qualifies"] is False
    assert 0.05 < QUALIFY_EDGE

    # A type with no rows in the table says so rather than inventing a chance.
    assert verdict["F1"]["window"] is None
    assert verdict["F1"]["status"] == "not enough evidence"
    assert verdict["F1"]["shown"] is None
