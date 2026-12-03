"""The API-answer loader: fake captures in ``tmp_path`` only.

No file outside the temporary directory is read, no network request is made, and
the tool's own ``main`` is never run.
"""

from __future__ import annotations

import gzip
import hashlib
import json
import sys
from datetime import date, datetime
from pathlib import Path
from typing import Any

import polars as pl

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))

from omie_mubasher_load_api import RAW, SILVER, load_captures  # noqa: E402

NOW = datetime(2026, 11, 14, 12, 0)
ISIN = "EG0000000001"
FORM = "https://english.mubasher.info"
MARK = "/api/v1/tadawuly/companyFinancials/"
BALANCE_URL = (
    f"{FORM}{MARK}v2/financials/balance-sheet"
    "?companyId=13337&from=2016&to=2026&viewType=A"
    "&amountScaleEnum=MILLION&periodBasis=C"
)
INITIAL_URL = f"{FORM}{MARK}13337/financials/initialData?companyId=13337"

BALANCE: dict[str, Any] = {
    "status": 200,
    "message": "ok",
    "data": [
        {"name": "Calendar Year", "level": 0, "values": ["2025", "2024"], "children": []},
        {"name": "From Date", "level": 0, "values": ["01-Jan-2025", "01-Jan-2024"], "children": []},
        {"name": "To Date", "level": 0, "values": ["31-Dec-2025", "31-Dec-2024"], "children": []},
        {"name": "Period Length", "level": 0, "values": ["12 Months", "12 Months"], "children": []},
        {
            "name": "Disclosure URL",
            "level": 0,
            "values": ["https://a.pdf", "https://b.pdf"],
            "children": [],
        },
        {
            "name": "Total Assets",
            "level": 1,
            "values": ["1442494.12", "1300000.00"],
            "children": [
                {
                    "name": "Net loans",
                    "level": 3,
                    "values": ["542394.54", ""],
                    "children": [
                        {
                            "name": "(Loan loss allowances)",
                            "level": 4,
                            "values": ["(38306.47)", "(30000.00)"],
                            "children": [],
                        }
                    ],
                }
            ],
        },
    ],
}
INITIAL: dict[str, Any] = {"status": 200, "message": "ok", "data": {"currency": "EGP"}}

CSV_SCHEMA: dict[str, pl.DataType] = {
    "isin": pl.Utf8,
    "ticker": pl.Utf8,
    "statement": pl.Utf8,
    "line": pl.Utf8,
    "period_from": pl.Date,
    "period_to": pl.Date,
    "months": pl.Int64,
    "value": pl.Float64,
    "currency": pl.Utf8,
    "disclosure_url": pl.Utf8,
    "file_sha256": pl.Utf8,
    "imported_at": pl.Utf8,
}


def _endpoint(url: str) -> str:
    return url.split(MARK, 1)[1].split("/", 1)[0].split("?", 1)[0]


def _capture(root: Path, ticker: str, body: bytes, url: str) -> str:
    """File one body the way task 007 does, and index it."""
    sha = hashlib.sha256(body).hexdigest()
    folder = root / RAW / ticker.upper()
    folder.mkdir(parents=True, exist_ok=True)
    name = f"{_endpoint(url)}_{sha[:12]}.json.gz"
    (folder / name).write_bytes(gzip.compress(body, mtime=0))
    index = root / RAW / "index.jsonl"
    index.parent.mkdir(parents=True, exist_ok=True)
    record = {
        "ticker": ticker,
        "url": url,
        "endpoint": _endpoint(url),
        "sha256": sha,
        "bytes": len(body),
        "captured_at": NOW.isoformat(),
    }
    with index.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(record) + "\n")
    return sha


def _load(root: Path, tickers: dict[str, str] | None = None) -> dict[str, Any]:
    return load_captures(
        root,
        isin_by_ticker={"COMI": ISIN} if tickers is None else tickers,
        now=NOW,
    )


def test_a_captured_balance_sheet_is_written_with_currency_and_isin(tmp_path: Path) -> None:
    _capture(tmp_path, "COMI", json.dumps(BALANCE).encode(), BALANCE_URL)
    _capture(tmp_path, "COMI", json.dumps(INITIAL).encode(), INITIAL_URL)

    result = _load(tmp_path)

    assert result["files"] == 1
    assert result["rows_added"] == 5
    assert result["skipped_duplicates"] == 0
    assert result["unknown_tickers"] == []
    assert result["errors"] == {}

    table = pl.read_parquet(tmp_path / SILVER)
    assert table.height == 5
    assert set(table["isin"].to_list()) == {ISIN}
    assert set(table["ticker"].to_list()) == {"COMI"}
    assert set(table["currency"].to_list()) == {"EGP"}
    assert set(table["statement"].to_list()) == {"Balance Sheet"}
    assert set(table["path"].to_list()) == {
        "Total Assets",
        "Total Assets > Net loans",
        "Total Assets > Net loans > (Loan loss allowances)",
    }
    assert set(table["disclosure_url"].to_list()) == {"https://a.pdf", "https://b.pdf"}
    assert set(table["file_sha256"].to_list()) == {
        hashlib.sha256(json.dumps(BALANCE).encode()).hexdigest()
    }
    total = table.filter(pl.col("line") == "Total Assets").sort("period_from")
    assert total["value"].to_list() == [1_300_000.00e6, 1_442_494.12e6]
    assert total["period_from"].to_list() == [date(2024, 1, 1), date(2025, 1, 1)]
    assert total["months"].to_list() == [12, 12]


def test_loading_twice_adds_nothing_the_second_time(tmp_path: Path) -> None:
    _capture(tmp_path, "COMI", json.dumps(BALANCE).encode(), BALANCE_URL)
    _capture(tmp_path, "COMI", json.dumps(INITIAL).encode(), INITIAL_URL)
    first = _load(tmp_path)

    second = _load(tmp_path)

    assert first["rows_added"] == 5
    assert second["rows_added"] == 0
    assert second["skipped_duplicates"] == 1
    assert second["files"] == 1
    assert pl.read_parquet(tmp_path / SILVER).height == 5


def test_an_older_csv_style_row_survives_and_the_new_rows_have_a_path(tmp_path: Path) -> None:
    path = tmp_path / SILVER
    path.parent.mkdir(parents=True)
    pl.DataFrame(
        [
            {
                "isin": ISIN,
                "ticker": "COMI",
                "statement": "Balance Sheet",
                "line": "Total assets",
                "period_from": date(2025, 1, 1),
                "period_to": date(2025, 12, 31),
                "months": 12,
                "value": 1.0,
                "currency": "EGP",
                "disclosure_url": None,
                "file_sha256": "old",
                "imported_at": "2026-01-01T00:00:00",
            }
        ],
        schema=CSV_SCHEMA,
    ).write_parquet(path)
    _capture(tmp_path, "COMI", json.dumps(BALANCE).encode(), BALANCE_URL)
    _capture(tmp_path, "COMI", json.dumps(INITIAL).encode(), INITIAL_URL)

    result = _load(tmp_path)

    assert result["rows_added"] == 5
    table = pl.read_parquet(path)
    assert table.height == 6
    old = table.filter(pl.col("file_sha256") == "old")
    assert old.height == 1
    assert old["line"].to_list() == ["Total assets"]
    assert old["path"].to_list() == [None]
    fresh = table.filter(pl.col("file_sha256") != "old")
    assert set(fresh["path"].to_list()) == {
        "Total Assets",
        "Total Assets > Net loans",
        "Total Assets > Net loans > (Loan loss allowances)",
    }


def test_an_unknown_ticker_is_reported_and_adds_nothing(tmp_path: Path) -> None:
    _capture(tmp_path, "ZZZZ", json.dumps(BALANCE).encode(), BALANCE_URL)

    result = _load(tmp_path, {})

    assert result["files"] == 1
    assert result["unknown_tickers"] == ["ZZZZ"]
    assert result["rows_added"] == 0
    assert result["skipped_duplicates"] == 0
    assert not (tmp_path / SILVER).exists()
