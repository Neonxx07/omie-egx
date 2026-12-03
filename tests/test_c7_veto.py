"""C7 veto window and vetoed-buy count. Made-up rows."""

from __future__ import annotations

import sys
from datetime import date, timedelta
from pathlib import Path

import polars as pl

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))

from omie_c7_veto import veto_by_month, vetoed_buys  # noqa: E402


def test_window_is_the_20_sessions_to_month_end_and_only_new_buys_count() -> None:
    sessions = [date(2024, 1, 1) + timedelta(days=i) for i in range(60)]   # Jan 1 .. Feb 29
    frame = pl.DataFrame({"isin": ["A", "B"], "trade_date": [date(2024, 1, 5), date(2024, 1, 20)],
                          "types": [["F5"], ["F5"]]})
    veto = veto_by_month(frame, sessions)
    assert veto["2024-01"] == {"B"}             # Jan 5 is outside the last 20 sessions of January
    assert veto["2024-02"] == frozenset()
    base = pl.DataFrame({"month": ["2023-12", "2024-01"], "held": ["B", "B,C"]})
    assert vetoed_buys(base, veto | {"2023-12": frozenset({"B"})}) == 1   # B bought in Dec, kept in Jan
