"""The quarterly loader and its reconciliation: fake captures in ``tmp_path`` only.

No file outside the temporary directory is read, no network request is made, and
the tool's own ``main`` is never run.
"""

from __future__ import annotations

import gzip
import hashlib
import json
import sys
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

import polars as pl

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))

from omie_mubasher_load_quarterly import (  # noqa: E402
    QUARTERLY,
    RAW,
    load_quarterly,
    reconcile,
)

NOW = datetime(2026, 11, 14, 12, 0)
ISIN = "EG0000000001"
MARK = "https://english.mubasher.info/api/v1/tadawuly/companyFinancials"
URL = f"{MARK}/financials/13337?from=2022-01-01&to=2026-12-31&viewType=Q&amountScaleEnum=MILLION"
ANNUAL_URL = URL.replace("viewType=Q", "viewType=A")


def _body(points: list[tuple[str, str]]) -> dict[str, Any]:
    """A quarterly answer with only the net-income series."""
    return {
        "status": 200,
        "data": {"netIncome": [{"time": time, "value": value} for time, value in points]},
    }


def _capture(
    root: Path, ticker: str, body: dict[str, Any], url: str, captured_at: datetime
) -> str:
    """File one body the way the capture tool does, and index it."""
    payload = json.dumps(body).encode()
    sha = hashlib.sha256(payload).hexdigest()
    folder = root / RAW / ticker.upper()
    folder.mkdir(parents=True, exist_ok=True)
    (folder / f"financials_{sha[:12]}.json.gz").write_bytes(
        gzip.compress(payload, mtime=0)
    )
    index = root / RAW / "index.jsonl"
    index.parent.mkdir(parents=True, exist_ok=True)
    record = {
        "ticker": ticker,
        "url": url,
        "endpoint": "financials",
        "sha256": sha,
        "bytes": len(payload),
        "captured_at": captured_at.isoformat(),
    }
    with index.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(record) + "\n")
    return sha


def _load(root: Path, tickers: dict[str, str] | None = None) -> dict[str, Any]:
    return load_quarterly(
        root,
        isin_by_ticker={"COMI": ISIN} if tickers is None else tickers,
        now=NOW,
    )


def _quarters(rows: list[tuple[str, int, int, float]]) -> pl.DataFrame:
    """A quarterly table with the columns ``reconcile`` reads."""
    return pl.DataFrame(
        {
            "isin": [isin for isin, _, _, _ in rows],
            "series": ["netIncome"] * len(rows),
            "year": [year for _, year, _, _ in rows],
            "quarter": [quarter for _, _, quarter, _ in rows],
            "value": [value for *_, value in rows],
        }
    )


def test_a_quarterly_file_becomes_rows_with_the_right_isin(tmp_path: Path) -> None:
    _capture(
        tmp_path,
        "COMI",
        _body([("Q1 2025", "10.0"), ("Q2 2025", "20.0")]),
        URL,
        NOW - timedelta(days=1),
    )

    result = _load(tmp_path)

    assert result["quarterly_tickers"] == 1
    assert result["quarterly_rows"] == 2
    assert result["skipped"] == 0
    assert result["unknown_tickers"] == []
    assert result["errors"] == {}

    table = pl.read_parquet(tmp_path / QUARTERLY)
    assert table.height == 2
    assert set(table["isin"].to_list()) == {ISIN}
    assert set(table["ticker"].to_list()) == {"COMI"}
    assert set(table["series"].to_list()) == {"netIncome"}
    assert table["year"].to_list() == [2025, 2025]
    assert table["quarter"].to_list() == [1, 2]
    assert table["value"].to_list() == [10e6, 20e6]
    assert table["captured_at"].to_list() == [
        (NOW - timedelta(days=1)).isoformat()
    ] * 2


def test_the_newest_capture_replaces_a_tickers_rows_and_an_older_one_changes_nothing(
    tmp_path: Path,
) -> None:
    _capture(
        tmp_path,
        "COMI",
        _body([("Q1 2025", "10.0"), ("Q2 2025", "20.0")]),
        URL,
        NOW - timedelta(days=2),
    )
    assert _load(tmp_path)["quarterly_rows"] == 2

    _capture(tmp_path, "COMI", _body([("Q1 2025", "11.0")]), URL, NOW)
    newer = _load(tmp_path)

    assert newer["quarterly_rows"] == 1
    table = pl.read_parquet(tmp_path / QUARTERLY)
    assert table.height == 1
    assert table["value"].to_list() == [11e6]

    _capture(tmp_path, "COMI", _body([("Q1 2025", "99.0")]), URL, NOW - timedelta(days=5))
    older = _load(tmp_path)

    assert older["quarterly_rows"] == 0
    table = pl.read_parquet(tmp_path / QUARTERLY)
    assert table.height == 1
    assert table["value"].to_list() == [11e6]


def test_another_financials_view_is_skipped_and_an_unknown_ticker_adds_nothing(
    tmp_path: Path,
) -> None:
    _capture(tmp_path, "COMI", _body([("Q1 2025", "10.0")]), ANNUAL_URL, NOW)
    _capture(tmp_path, "ZZZZ", _body([("Q1 2025", "10.0")]), URL, NOW)

    result = _load(tmp_path, {})

    assert result["skipped"] == 1
    assert result["unknown_tickers"] == ["ZZZZ"]
    assert result["quarterly_tickers"] == 0
    assert result["quarterly_rows"] == 0
    assert not (tmp_path / QUARTERLY).exists()


def test_reconcile_tries_both_readings_and_skips_a_year_short_of_a_quarter() -> None:
    quarterly = pl.concat(
        [
            _quarters(
                [
                    ("A", 2025, 1, 10.0),
                    ("A", 2025, 2, 20.0),
                    ("A", 2025, 3, 30.0),
                    ("A", 2025, 4, 40.0),
                    ("B", 2025, 1, 10.0),
                    ("B", 2025, 2, 20.0),
                    ("B", 2025, 3, 30.0),
                    ("B", 2025, 4, 60.0),
                ]
            ),
            # A balance-sheet line must not be mistaken for the yearly profit.
            pl.DataFrame(
                {
                    "isin": ["A"],
                    "series": ["totalAssets"],
                    "year": [2025],
                    "quarter": [4],
                    "value": [999.0],
                }
            ),
        ]
    )
    yearly = pl.DataFrame(
        {
            "isin": ["A", "B", "C"],
            "period_to": [date(2025, 12, 31)] * 3,
            "value": [100.0, 60.0, 50.0],
        }
    )

    table = reconcile(quarterly, yearly)

    assert table.height == 2
    by_isin = {row["isin"]: row for row in table.iter_rows(named=True)}
    assert set(by_isin) == {"A", "B"}

    assert by_isin["A"]["year"] == 2025
    assert by_isin["A"]["annual"] == 100.0
    assert by_isin["A"]["sum_q"] == 100.0
    assert by_isin["A"]["q4"] == 40.0
    assert by_isin["A"]["matches_sum"] is True
    assert by_isin["A"]["matches_q4"] is False

    assert by_isin["B"]["sum_q"] == 120.0
    assert by_isin["B"]["q4"] == 60.0
    assert by_isin["B"]["matches_sum"] is False
    assert by_isin["B"]["matches_q4"] is True

    assert "C" not in by_isin
