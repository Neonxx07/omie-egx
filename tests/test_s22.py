"""S22 event dating on made-up data: entry must be the cum close, and only for notices already public."""

from __future__ import annotations

import sys
from datetime import date
from pathlib import Path

import polars as pl
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))

import omie_s22_dividend_exday as s22  # noqa: E402


def test_the_event_enters_at_the_last_session_before_ex_and_needs_a_public_notice(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    (tmp_path / "dividends").mkdir()
    pl.DataFrame({"isin": ["A", "A"], "kind": ["cash", "cash"], "use": [True, True],
                  "ex_session": [date(2024, 3, 11), date(2024, 6, 10)],
                  "notice_day": [date(2024, 3, 1), date(2024, 6, 9)]}
                 ).write_parquet(tmp_path / "dividends" / "dividends_2026-12-06.parquet")
    monkeypatch.setattr(s22, "S", tmp_path)
    days = [date(2024, 3, 6), date(2024, 3, 7), date(2024, 3, 11), date(2024, 6, 6), date(2024, 6, 9), date(2024, 6, 10)]
    evs, skipped = s22.events(pl.DataFrame({"isin": ["A"] * 6, "trade_date": days}))
    assert evs == [("A", date(2024, 3, 6))]                 # outcomes enters after it: 2024-03-07, the cum close
    assert skipped == {"notice not public before the cum session": 1}
