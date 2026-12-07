"""S19: the buyback event outcome and pass rule. Made-up prices."""

from __future__ import annotations

import sys
from datetime import date, timedelta
from pathlib import Path

import polars as pl
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))

from omie_s19_buybacks import judge, outcomes  # noqa: E402

from trader.case_count import round_trip_cost

DAYS = [date(2024, 1, 1) + timedelta(days=i) for i in range(100)]


def _daily(a_closes: list[float], bad_a: frozenset[int] = frozenset()) -> pl.DataFrame:
    rows = []
    for isin, closes in (("A", a_closes), ("B", [10.0] * 100), ("C", [20.0] * 100)):
        for i, (d, c) in enumerate(zip(DAYS, closes, strict=True)):
            rows.append({"isin": isin, "trade_date": d, "close": c, "high": c * 1.01, "low": c * 0.99,
                         "bad": isin == "A" and i in bad_a})
    return pl.DataFrame(rows)


def test_outcome_is_return_after_entry_minus_other_stocks_minus_cost() -> None:
    a = [10.0] * 30 + [11.0] * 70                     # rises after the entry session (index 25)
    evs, skipped = outcomes(_daily(a), [("A", DAYS[24]), ("Z", DAYS[24])])
    assert skipped["no prices"] == 1
    (e,) = evs
    assert e["entry"] == DAYS[25]                     # strictly after the publication day
    cost = round_trip_cost([x * 1.01 for x in a[6:26]], [x * 0.99 for x in a[6:26]])
    assert e["cost"] == pytest.approx(cost) and cost > 0
    assert e["net_20"] == pytest.approx(0.10 - 0.0 - cost)
    assert e["net_60"] == pytest.approx(0.10 - 0.0 - cost)


def test_bad_print_at_exit_and_short_history_are_skipped_and_counted() -> None:
    a = [10.0] * 100
    evs, skipped = outcomes(_daily(a, bad_a=frozenset({25 + 60})), [("A", DAYS[24]), ("A", DAYS[5])])
    assert skipped["fewer than 20 sessions before entry"] == 1
    assert skipped["h=60: bad print at entry or exit"] == 1
    (e,) = evs
    assert e["net_60"] is None and e["net_20"] is not None


def _evs(n: int, net: float) -> list[dict[str, object]]:
    return [{"day": date(2020 + (i % 5), 1 + i % 12, 1), "net_20": net, "net_60": net} for i in range(n)]


def test_pass_needs_enough_events_and_a_positive_interval_in_both_halves() -> None:
    assert judge(_evs(60, 0.05))[0] == "PASS"
    assert judge(_evs(60, -0.05))[0] == "FAIL"
    assert judge(_evs(20, 0.05))[0] == "INCONCLUSIVE"
