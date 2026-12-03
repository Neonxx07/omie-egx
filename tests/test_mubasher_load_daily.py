"""The daily-history and share-snapshot loader: fake captures in ``tmp_path`` only.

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

from omie_mubasher_load_daily import (  # noqa: E402
    DAILY,
    RAW,
    SNAPSHOTS,
    load_daily,
)

NOW = datetime(2026, 11, 14, 12, 0)
ISIN = "EG0000000001"
CHART_URL = (
    "https://english.mubasher.info/api/v1/tadawuly/companyPrices/chartData?symbol=COMI"
)
INFO_URL = (
    "https://english.mubasher.info/api/v1/tadawuly/companyProfiles/13337/overview/information"
)
# 2024-01-02 00:00 UTC, then two more sessions.
DAY = 86_400
FIRST_DAY = 1_704_153_600


def _endpoint(url: str) -> str:
    if "chartData" in url:
        return "chartData"
    if url.endswith("/overview/information"):
        return "information"
    raise AssertionError(f"unexpected URL {url}")


def _capture(
    root: Path, ticker: str, body: dict[str, Any], url: str, captured_at: datetime
) -> str:
    """File one body the way the capture tool does, and index it."""
    payload = json.dumps(body).encode()
    sha = hashlib.sha256(payload).hexdigest()
    folder = root / RAW / ticker.upper()
    folder.mkdir(parents=True, exist_ok=True)
    (folder / f"{_endpoint(url)}_{sha[:12]}.json.gz").write_bytes(
        gzip.compress(payload, mtime=0)
    )
    index = root / RAW / "index.jsonl"
    index.parent.mkdir(parents=True, exist_ok=True)
    record = {
        "ticker": ticker,
        "url": url,
        "endpoint": _endpoint(url),
        "sha256": sha,
        "bytes": len(payload),
        "captured_at": captured_at.isoformat(),
    }
    with index.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(record) + "\n")
    return sha


def _chart(closes: list[float], market_caps: list[float | None]) -> dict[str, Any]:
    rows = []
    for index, (close, market_cap) in enumerate(zip(closes, market_caps)):
        rows.append(
            {
                "time": FIRST_DAY + index * DAY,
                "open": close - 0.5,
                "highPrice": close + 1.0,
                "lowPrice": close - 1.0,
                "closePrice": close,
                "vwap": close - 0.1,
                "volume": 1_000.0 + index,
                "turnover": 10_000.0 + index,
                "marketTotalCapital": market_cap,
                "numberOfTrades": 20 + index,
                "cashInTurnover": 4_000.0 + index,
                "cashOutTurnover": 6_000.0 + index,
                "totalBidQuantity": 300 + index,
                "totalAskQuantity": 400 + index,
                "previousClose": close - 0.1,
            }
        )
    return {"data": rows}


def _load(root: Path, tickers: dict[str, str] | None = None) -> dict[str, Any]:
    return load_daily(
        root,
        isin_by_ticker={"COMI": ISIN} if tickers is None else tickers,
        now=NOW,
    )


def test_chart_data_becomes_three_dated_rows_with_implied_shares(tmp_path: Path) -> None:
    _capture(
        tmp_path,
        "COMI",
        _chart([10.0, 11.0, 12.0], [1_000_000.0, 1_100_000.0, None]),
        CHART_URL,
        NOW - timedelta(days=1),
    )

    result = _load(tmp_path)

    assert result["daily_tickers"] == 1
    assert result["daily_rows"] == 3
    assert result["snapshots_added"] == 0
    assert result["unknown_tickers"] == []
    assert result["errors"] == {}

    table = pl.read_parquet(tmp_path / DAILY)
    assert table.height == 3
    assert table["trade_date"].to_list() == [
        date(2024, 1, 2),
        date(2024, 1, 3),
        date(2024, 1, 4),
    ]
    assert table["close"].to_list() == [10.0, 11.0, 12.0]
    assert table["high"].to_list() == [11.0, 12.0, 13.0]
    assert table["trades"].to_list() == [20.0, 21.0, 22.0]
    assert table["implied_shares"].to_list() == [100_000.0, 100_000.0, None]
    assert table["market_cap"].to_list() == [1_000_000.0, 1_100_000.0, None]
    assert set(table["isin"].to_list()) == {ISIN}
    assert set(table["ticker"].to_list()) == {"COMI"}


def test_the_newest_capture_replaces_a_tickers_rows_and_an_older_one_changes_nothing(
    tmp_path: Path,
) -> None:
    _capture(
        tmp_path,
        "COMI",
        _chart([10.0, 11.0, 12.0], [1_000_000.0] * 3),
        CHART_URL,
        NOW - timedelta(days=2),
    )
    assert _load(tmp_path)["daily_rows"] == 3

    _capture(
        tmp_path,
        "COMI",
        _chart([20.0, 21.0], [2_000_000.0] * 2),
        CHART_URL,
        NOW,
    )
    newer = _load(tmp_path)

    assert newer["daily_rows"] == 2
    table = pl.read_parquet(tmp_path / DAILY)
    assert table.height == 2
    assert table["close"].to_list() == [20.0, 21.0]

    _capture(
        tmp_path,
        "COMI",
        _chart([5.0], [500_000.0]),
        CHART_URL,
        NOW - timedelta(days=5),
    )
    older = _load(tmp_path)

    assert older["daily_rows"] == 0
    table = pl.read_parquet(tmp_path / DAILY)
    assert table.height == 2
    assert table["close"].to_list() == [20.0, 21.0]


def test_an_information_answer_becomes_one_snapshot_and_is_not_added_twice(
    tmp_path: Path,
) -> None:
    _capture(
        tmp_path,
        "COMI",
        {
            "data": {
                "outstandingShares": "3405139100.0",
                "freeFloatShares": "2023462528.0",
                "freeFloatPercentage": "59.42378",
                "exDividendDate": "16-Jun-2026",
                "dividend": "5.95207",
                "dividendYield": None,
            }
        },
        INFO_URL,
        NOW,
    )

    first = _load(tmp_path)

    assert first["snapshots_added"] == 1
    assert first["daily_rows"] == 0
    table = pl.read_parquet(tmp_path / SNAPSHOTS)
    assert table.height == 1
    row = table.row(0, named=True)
    assert row["isin"] == ISIN
    assert row["ticker"] == "COMI"
    assert row["captured_at"] == NOW.isoformat()
    assert row["outstanding_shares"] == 3_405_139_100.0
    assert row["free_float_shares"] == 2_023_462_528.0
    assert row["free_float_pct"] == 59.42378
    assert row["ex_dividend_date"] == date(2026, 6, 16)
    assert row["dividend"] == 5.95207

    second = _load(tmp_path)

    assert second["snapshots_added"] == 0
    assert pl.read_parquet(tmp_path / SNAPSHOTS).height == 1


def test_an_unknown_ticker_is_reported_and_adds_nothing(tmp_path: Path) -> None:
    _capture(
        tmp_path,
        "ZZZZ",
        _chart([10.0], [1_000_000.0]),
        CHART_URL,
        NOW,
    )

    result = _load(tmp_path, {})

    assert result["unknown_tickers"] == ["ZZZZ"]
    assert result["daily_tickers"] == 0
    assert result["daily_rows"] == 0
    assert not (tmp_path / DAILY).exists()
