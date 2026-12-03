"""D6 (index refresh) and D8 (quote currency, EGP per USD). Made-up data only."""

from __future__ import annotations

from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import polars as pl
import pytest

from warehouse.currency import BASE_EGP_PER_USD, egp_per_usd, quote_currencies, rate_on, to_egp_return
from warehouse.index_refresh import append_index_rows, page_rows

CAIRO = ZoneInfo("Africa/Cairo")
SCHEMA = pl.Schema({"index_name": pl.Utf8, "trade_date": pl.Date, "open": pl.Float64, "high": pl.Float64,
                    "low": pl.Float64, "close": pl.Float64, "change": pl.Float64, "change_pct": pl.Float64,
                    "source": pl.Utf8, "ingestion_run_id": pl.Utf8, "quality_flag": pl.Utf8})


def _held(tmp_path: Path) -> Path:
    rows = [{"index_name": "CASE30", "trade_date": date(2026, 9, 20), "open": 100.0, "high": 101.0, "low": 99.0,
             "close": 100.0, "change": 0.0, "change_pct": 0.0, "source": "s", "ingestion_run_id": "r0",
             "quality_flag": "ok"}]
    pl.DataFrame(rows, schema=SCHEMA).write_parquet(tmp_path / "index_daily.parquet")
    return tmp_path


def _answer(*days: tuple[str, float]) -> dict[str, object]:
    return {"data": [{"indexDay": f"{d}T00:00:00", "indexOpen": c, "high": c + 1, "low": c - 1,
                      "indexClose": c, "change": 0.0, "changePer": 0.0} for d, c in days]}


def test_the_refresh_appends_new_sessions_and_never_overwrites(tmp_path: Path) -> None:
    silver = _held(tmp_path)
    rows, skipped = page_rows(_answer(("2026-09-21", 102.0), ("2026-09-20", 100.0)), "CASE30", "r1",
                              datetime(2026, 9, 21, 18, 0, tzinfo=CAIRO))
    report = append_index_rows(silver, rows, "CASE30")
    assert report.added == ["2026-09-21"] and report.duplicates == 1 and not skipped

    # EGX later reports a different close for a held session: kept apart, not replaced.
    rows, _ = page_rows(_answer(("2026-09-21", 150.0)), "CASE30", "r2", datetime(2026, 9, 22, 18, 0, tzinfo=CAIRO))
    report = append_index_rows(silver, rows, "CASE30")
    assert report.revisions == ["2026-09-21"] and not report.added
    held = pl.read_parquet(silver / "index_daily.parquet")
    assert held.filter(pl.col("trade_date") == date(2026, 9, 21))["close"].to_list() == [102.0]
    assert pl.read_parquet(silver / "index_daily_revisions.parquet")["close"].to_list() == [150.0]


def test_an_intraday_row_is_skipped_and_a_short_page_is_reported(tmp_path: Path) -> None:
    silver = _held(tmp_path)
    rows, skipped = page_rows(_answer(("2026-11-22", 9.0), ("2026-11-19", 8.0)), "CASE30", "r",
                              datetime(2026, 11, 22, 12, 0, tzinfo=CAIRO))
    assert skipped == ["2026-11-22"] and rows["trade_date"].to_list() == [date(2026, 11, 19)]
    report = append_index_rows(silver, rows, "CASE30")
    assert report.gap_before and "2026-09-20" in report.gap_before[0]
    # The same session twice (overlapping pages) is added once.
    rows, _ = page_rows(_answer(("2026-11-20", 1.0), ("2026-11-20", 1.0)), "CASE30", "r",
                        datetime(2026, 11, 21, 18, 0, tzinfo=CAIRO))
    assert append_index_rows(silver, rows, "CASE30").added == ["2026-11-20"]


def test_egp_per_usd_comes_from_egx_two_index_closes() -> None:
    frame = pl.DataFrame({"index_name": ["CASE30", "CASE30USD", "CASE30", "CASE30USD", "CASE30"],
                          "trade_date": [date(2026, 1, 4)] * 2 + [date(2026, 1, 5)] * 2 + [date(2026, 1, 6)],
                          "close": [50000.0, 3401.5, 51000.0, 3401.5, 52000.0]})
    rates = egp_per_usd(frame)
    assert rates[date(2026, 1, 4)] == pytest.approx(BASE_EGP_PER_USD * 50000 / 3401.5)
    assert date(2026, 1, 6) not in rates                          # no USD close that day
    assert rate_on(rates, date(2026, 1, 6)) == rates[date(2026, 1, 5)]
    assert rate_on(rates, date(2025, 12, 1)) is None


def test_a_dollar_return_in_pounds_carries_the_dollar_move() -> None:
    assert to_egp_return(0.10, 50.0, 55.0) == pytest.approx(1.1 * 1.1 - 1)
    assert to_egp_return(0.0, 50.0, 50.0) == 0.0


def test_quote_currencies_prefer_the_master_and_fill_from_stock_info(tmp_path: Path) -> None:
    (tmp_path / "silver" / "securities").mkdir(parents=True)
    (tmp_path / "silver" / "stock_info_history").mkdir(parents=True)
    pl.DataFrame({"isin": ["A", "B"], "currency": ["USD", "EGP"]}).write_parquet(
        tmp_path / "silver" / "securities" / "securities.parquet")
    pl.DataFrame({"isin": ["A", "C", "D"], "currency": ["L.E", "US$", "L.E"],
                  "trade_date": [date(2026, 1, 1)] * 3}).write_parquet(
        tmp_path / "silver" / "stock_info_history" / "stock_info_history.parquet")
    assert quote_currencies(tmp_path) == {"A": "USD", "B": "EGP", "C": "USD", "D": "EGP"}
