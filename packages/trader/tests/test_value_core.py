"""The v2 ranking on a panel (trader.value_core) must equal the live screen — SYNTHETIC data (test-only)."""

from __future__ import annotations

from datetime import date
from pathlib import Path

import polars as pl
import pytest

from test_value_v2 import SESSIONS, T, fy, isin, write  # type: ignore[import-not-found]
from trader.filed_earnings import FiledEarnings, filed_earnings
from trader.value import ValueRow, _results_flags
from trader.value_core import filed_value_from_panel
from trader.value_v2 import filed_value_screen


def core(root: Path, as_of: date | None = None,
         quarantined: dict[str, date] | None = None) -> list[ValueRow]:
    hist = pl.read_parquet(root / "silver" / "stock_info_history" / "stock_info_history.parquet")
    if as_of is not None:
        hist = hist.filter(pl.col("trade_date") <= as_of)
    return filed_value_from_panel(
        hist,
        earnings_at=lambda d: filed_earnings(root, as_of=d),
        results_at=lambda d: _results_flags(root, as_of=d),
        quarantined_since=quarantined,
    )


def test_same_ranking_as_the_live_screen(tmp_path: Path) -> None:
    write(tmp_path, pe={1: 2.0}, forms=[fy(1, 50e6), fy(2, 200e6), fy(3, 120e6), fy(4, 80e6), fy(5, 60e6),
                                        fy(6, 40e6)])
    rows = core(tmp_path)
    assert len(rows) > 0 and rows == filed_value_screen(tmp_path)


def test_same_with_illiquid_and_rarely_traded_stocks(tmp_path: Path) -> None:
    write(tmp_path, vt={7: 1e5}, skip={8: 5}, forms=[fy(k, 100e6) for k in range(1, 9)])
    rows = core(tmp_path)
    assert len(rows) > 0 and rows == filed_value_screen(tmp_path)


def test_same_flags_with_a_quarantine_and_a_low_pe(tmp_path: Path) -> None:
    write(tmp_path, forms=[fy(1, 100e6), fy(2, 100e6), fy(3, 400e6), fy(4, 100e6)])
    quarantined = {isin(2): SESSIONS[3]}
    rows = core(tmp_path, quarantined=quarantined)
    assert len(rows) > 0 and rows == filed_value_screen(tmp_path, quarantined_since=quarantined)
    flags = {r.isin: r.flags for r in rows}
    assert flags[isin(2)] and flags[isin(3)]


def test_same_on_an_earlier_data_date(tmp_path: Path) -> None:
    write(tmp_path, forms=[fy(1, 100e6), fy(2, 200e6), fy(3, 120e6), fy(4, 80e6)])
    rows = core(tmp_path, as_of=SESSIONS[6])
    assert len(rows) > 0 and rows == filed_value_screen(tmp_path, as_of=SESSIONS[6])


def test_data_is_asked_for_only_at_the_data_date(tmp_path: Path) -> None:
    write(tmp_path, forms=[fy(1, 100e6), fy(2, 200e6)])
    hist = pl.read_parquet(tmp_path / "silver" / "stock_info_history" / "stock_info_history.parquet")
    asked_earnings: list[date] = []
    asked_results: list[date] = []

    def earnings_at(d: date) -> dict[str, FiledEarnings]:
        asked_earnings.append(d)
        return filed_earnings(tmp_path, as_of=d)

    def results_at(d: date) -> dict[str, list[str]]:
        asked_results.append(d)
        return _results_flags(tmp_path, as_of=d)

    rows = filed_value_from_panel(hist, earnings_at=earnings_at, results_at=results_at)
    assert len(rows) > 0 and rows == filed_value_screen(tmp_path)
    assert asked_earnings == [T] and asked_results == [T]


def test_missing_columns_are_named(tmp_path: Path) -> None:
    write(tmp_path, forms=[fy(1, 100e6)])
    hist = pl.read_parquet(tmp_path / "silver" / "stock_info_history" / "stock_info_history.parquet")
    with pytest.raises(ValueError) as err:
        filed_value_from_panel(hist.drop("market_cap", "close"),
                               earnings_at=lambda d: {}, results_at=lambda d: {})
    assert "market_cap" in str(err.value) and "close" in str(err.value)


def test_an_empty_panel_gives_nothing(tmp_path: Path) -> None:
    write(tmp_path, forms=[fy(1, 100e6)])
    hist = pl.read_parquet(tmp_path / "silver" / "stock_info_history" / "stock_info_history.parquet")
    assert filed_value_from_panel(hist.head(0), earnings_at=lambda d: {}, results_at=lambda d: {}) == []
