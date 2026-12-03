"""D2: suspect one-day spikes and the fixed verdict rules. Made-up data only."""

from __future__ import annotations

from datetime import date, timedelta

import polars as pl
import pytest

from warehouse.prints import judge, reversals

DAYS = [date(2026, 1, 1) + timedelta(days=i) for i in range(8)]


def test_a_spike_that_comes_back_is_suspect_and_a_held_move_is_not() -> None:
    frame = pl.DataFrame({"isin": ["A"] * 8, "trade_date": DAYS,
                          "close": [10.0, 10.0, 12.0, 10.1, 10.0, 12.0, 12.5, 12.5],
                          "volume": [100.0] * 8})
    found = reversals(frame)
    assert found["trade_date"].to_list() == [DAYS[2]]                 # day 5's rise held
    row = found.row(0, named=True)
    assert (row["before"], row["close"], row["after"], row["before_date"]) == (10.0, 12.0, 10.1, DAYS[1])


def test_egx_decides_first_and_by_ratio_so_a_later_split_is_not_a_bad_print() -> None:
    # DTPP-like: EGX is not back-adjusted (4x Mubasher's level) but shows the same move.
    v = judge(65.15, 57.59, egx_before=260.6, egx_close=230.35)
    assert (v.verdict, v.grade, v.source) == ("confirmed", "A", "egx")
    v = judge(10.0, 12.0, egx_before=40.0, egx_close=40.2, tv_before=10.0, tv_close=12.0)
    assert (v.verdict, v.grade, v.source) == ("corrected", "A", "egx")
    assert v.corrected_close == pytest.approx(10.05)
    # EGX holds only the day, not the session before: it is not used.
    assert judge(10.0, 12.0, egx_close=99.0).verdict == "unresolved"


def test_tradingview_is_compared_by_ratio_so_an_adjustment_factor_does_not_matter() -> None:
    # TradingView adjusted by a factor of 2: the same +20% day.
    assert judge(10.0, 12.0, tv_before=5.0, tv_close=6.0).verdict == "confirmed"
    v = judge(10.0, 12.0, tv_before=5.0, tv_close=5.05)               # flat at TradingView
    assert (v.verdict, v.grade, v.source) == ("corrected", "B", "tradingview")
    assert v.corrected_close == pytest.approx(10.1)
    assert judge(10.0, 12.0, tv_before=5.0, tv_close=5.4).verdict == "unresolved"   # +8%: neither
    assert judge(10.0, 12.0).verdict == "unresolved"                                # no source
