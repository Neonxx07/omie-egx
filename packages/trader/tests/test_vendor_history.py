"""Vendor history for securities EGX's archive has not supplied — SYNTHETIC data (test-only)."""

from __future__ import annotations

import json
from datetime import date, timedelta

import polars as pl

from trader.data import UNCHECKED_INPUTS, VENDOR_DIR, VENDOR_INPUTS, load_market, source_disagreements

DAYS = [date(2026, 1, 1) + timedelta(days=i) for i in range(30)]


def _warehouse(tmp_path, vendor_close: list[float], live_close: float) -> None:  # type: ignore[no-untyped-def]
    (tmp_path / "gold" / "adjusted_prices").mkdir(parents=True)
    pl.DataFrame({"isin": ["EGS000000009"], "trade_date": [DAYS[0]], "close": [1.0], "volume": [1.0],
                  "actions_checked": [True]}).write_parquet(tmp_path / "gold/adjusted_prices/adjusted_prices.parquet")
    (tmp_path / "silver" / "securities").mkdir(parents=True)
    pl.DataFrame({"isin": ["EGS000000001", "EGS000000009"], "ticker": ["AAAA", "ZZZZ"]}).write_parquet(
        tmp_path / "silver/securities/securities.parquet")
    (tmp_path / VENDOR_DIR).mkdir(parents=True)
    n = len(vendor_close)
    pl.DataFrame({"trade_date": DAYS[:n], "close": vendor_close, "volume": [1.0] * n}).write_parquet(
        tmp_path / VENDOR_DIR / "EGS000000001.parquet")
    d = tmp_path / "raw" / "daily" / "x"
    d.mkdir(parents=True)
    rows = [{"isin": "EGS000000001", "closePrice": c, "volume": 1, "writeTime": day.strftime("%Y%m%d") + "1530"}
            for day, c in ((DAYS[n - 1], vendor_close[-1]), (DAYS[n], live_close))]
    (d / "market-watch.json").write_text(json.dumps({"data": {"data": rows}}))


def test_a_vendor_history_is_spliced_to_the_captures_and_names_its_source(tmp_path) -> None:
    _warehouse(tmp_path, [10.0] * 20, 10.5)
    s = next(x for x in load_market(tmp_path) if x.isin == "EGS000000001")
    assert len(s.close) == 21 and s.close[-1] == 10.5 and s.inputs == VENDOR_INPUTS


def test_a_move_beyond_egx_limits_cuts_the_vendor_history(tmp_path) -> None:
    _warehouse(tmp_path, [10.0] * 10 + [5.0] * 10, 5.0)                    # a 2-for-1 split, unadjusted
    s = next(x for x in load_market(tmp_path) if x.isin == "EGS000000001")
    assert s.dates[0] == DAYS[10] and len(s.close) == 11 and any("cut at" in n for n in s.notes)


def test_egx_history_wins_over_a_vendor_file(tmp_path) -> None:
    _warehouse(tmp_path, [10.0] * 20, 10.0)
    (tmp_path / VENDOR_DIR / "EGS000000009.parquet").write_bytes(
        (tmp_path / VENDOR_DIR / "EGS000000001.parquet").read_bytes())
    s = next(x for x in load_market(tmp_path) if x.isin == "EGS000000009")
    assert s.inputs != VENDOR_INPUTS and len(s.close) == 1


def _with_unchecked_egx(tmp_path, closes: list[float]) -> None:  # type: ignore[no-untyped-def]
    """EGX history for the vendor's security, with no vendor action list to check it against."""
    path = tmp_path / "gold/adjusted_prices/adjusted_prices.parquet"
    n = len(closes)
    extra = pl.DataFrame({"isin": ["EGS000000001"] * n, "trade_date": DAYS[:n], "close": closes,
                          "volume": [1.0] * n, "actions_checked": [False] * n})
    pl.concat([pl.read_parquet(path), extra]).write_parquet(path)


def test_a_longer_unchecked_egx_history_replaces_the_vendors(tmp_path) -> None:
    _warehouse(tmp_path, [10.0] * 10 + [5.0] * 10, 5.0)                   # vendor: cut to 10 sessions
    _with_unchecked_egx(tmp_path, [5.0] * 20)                              # EGX: the split documented and applied
    s = next(x for x in load_market(tmp_path) if x.isin == "EGS000000001")
    assert s.inputs == UNCHECKED_INPUTS and s.dates[0] == DAYS[0] and len(s.close) == 21


def test_an_unchecked_egx_history_is_cut_by_the_same_rule(tmp_path) -> None:
    _warehouse(tmp_path, [10.0] * 20, 10.0)                                # vendor: 20 clean sessions
    _with_unchecked_egx(tmp_path, [20.0] * 5 + [10.0] * 15)                # an undocumented action at day 5
    s = next(x for x in load_market(tmp_path) if x.isin == "EGS000000001")
    assert s.inputs == VENDOR_INPUTS, "the cut EGX series (15) is shorter than the vendor's (20)"


def _egx_raw(tmp_path, closes: list[float]) -> None:  # type: ignore[no-untyped-def]
    path = tmp_path / "silver" / "daily_prices" / "daily_prices.parquet"
    path.parent.mkdir(parents=True, exist_ok=True)
    n = len(closes)
    pl.DataFrame({"isin": ["EGS000000001"] * n, "trade_date": DAYS[:n], "close": closes}).write_parquet(path)


def test_sources_that_agree_raise_nothing(tmp_path) -> None:
    _warehouse(tmp_path, [10.0] * 20, 10.0)
    _egx_raw(tmp_path, [10.0] * 19 + [10.15])                             # 1.5%: a tick, not an error
    assert source_disagreements(tmp_path) == []


def test_a_close_the_sources_disagree_on_is_named(tmp_path) -> None:
    _warehouse(tmp_path, [10.0] * 20, 10.0)
    _egx_raw(tmp_path, [10.0] * 19 + [10.5])               # 5%
    (line,) = source_disagreements(tmp_path)
    assert line.startswith("AAAA") and "1 of the last 20" in line and "EGX 10.5" in line
