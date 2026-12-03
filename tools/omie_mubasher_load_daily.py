"""Turn the overview answers task 009 captured into daily history and share snapshots.

    omie-mubasher-load-daily                  # egx_data -> silver/mubasher_daily etc.
    omie-mubasher-load-daily --root DIR

The overview page loads a company's daily price history and one share-snapshot
answer. This command parses both and writes them to two tables. Mubasher
back-adjusts old prices after bonus shares, so the history is stored exactly as
Mubasher gives it and the newest capture replaces all of that company's rows
rather than merging: a mix of two adjustment bases would be wrong. It makes no
network request and deletes no capture.
"""

from __future__ import annotations

import argparse
import gzip
import json
import os
import re
from collections.abc import Mapping
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import polars as pl

from egxdata.mubasher_capture import CHART_MARK, PROFILE_MARK
from omie_mubasher_load_api import security_map
from warehouse.layout import Warehouse

RAW = Path("raw") / "mubasher_api"
INDEX = RAW / "index.jsonl"
DAILY = Path("silver") / "mubasher_daily" / "mubasher_daily.parquet"
SNAPSHOTS = (
    Path("silver") / "mubasher_share_snapshots" / "mubasher_share_snapshots.parquet"
)

#: Fixed types keep a replaced batch identical to the one it replaces, even
#: when a column is entirely null in the new rows.
DAILY_SCHEMA: dict[str, pl.DataType] = {
    "isin": pl.Utf8,
    "ticker": pl.Utf8,
    "trade_date": pl.Date,
    "open": pl.Float64,
    "high": pl.Float64,
    "low": pl.Float64,
    "close": pl.Float64,
    "vwap": pl.Float64,
    "volume": pl.Float64,
    "turnover": pl.Float64,
    "trades": pl.Float64,
    "market_cap": pl.Float64,
    "cash_in_turnover": pl.Float64,
    "cash_out_turnover": pl.Float64,
    "total_bid_qty": pl.Float64,
    "total_ask_qty": pl.Float64,
    "previous_close": pl.Float64,
    "implied_shares": pl.Float64,
    "file_sha256": pl.Utf8,
    "captured_at": pl.Utf8,
}

SNAPSHOT_SCHEMA: dict[str, pl.DataType] = {
    "isin": pl.Utf8,
    "ticker": pl.Utf8,
    "captured_at": pl.Utf8,
    "outstanding_shares": pl.Float64,
    "free_float_shares": pl.Float64,
    "free_float_pct": pl.Float64,
    "ex_dividend_date": pl.Date,
    "dividend": pl.Float64,
    "file_sha256": pl.Utf8,
}

_DATE_RE = re.compile(r"^(\d{1,2})-([A-Za-z]{3})-(\d{4})$")
_MONTH_NAMES = {
    "jan": 1, "feb": 2, "mar": 3, "apr": 4, "may": 5, "jun": 6,
    "jul": 7, "aug": 8, "sep": 9, "oct": 10, "nov": 11, "dec": 12,
}


def _moment(value: object) -> datetime | None:
    """A stored ``captured_at`` as a naive datetime, so wall-clock values compare."""
    if not isinstance(value, str):
        return None
    try:
        return datetime.fromisoformat(value).replace(tzinfo=None)
    except ValueError:
        return None


def _records(path: Path) -> list[dict[str, Any]]:
    """The index lines we can read; a line we cannot parse is not a capture."""
    if not path.exists():
        return []
    out: list[dict[str, Any]] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        try:
            record = json.loads(line)
        except ValueError:
            continue
        if isinstance(record, dict):
            out.append(record)
    return out


def _kind(url: str) -> str | None:
    """``chartData`` or ``information`` for the answers this loader reads."""
    path = urlsplit(url).path
    if CHART_MARK in path:
        return "chartData"
    if PROFILE_MARK in path and path.endswith("/overview/information"):
        return "information"
    return None


def _capture_file(root: Path, ticker: str, sha: str) -> Path | None:
    """The file for one indexed body: the endpoint plus the hash prefix."""
    folder = root / RAW / ticker.strip().upper()
    if not sha or not folder.is_dir():
        return None
    suffix = f"_{sha[:12]}.json.gz"
    for path in sorted(folder.iterdir()):
        if path.name.endswith(suffix):
            return path
    return None


def _number(value: object) -> float | None:
    """A JSON number or a numeric string; null and "" mean "no value", not zero."""
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value)
    if isinstance(value, str):
        text = value.strip().replace(",", "")
        if not text:
            return None
        try:
            return float(text)
        except ValueError:
            return None
    return None


def _day(value: object) -> date | None:
    """``16-Jun-2026``. The month map is explicit so the machine's locale cannot change it."""
    if not isinstance(value, str) or not value.strip():
        return None
    match = _DATE_RE.match(value.strip())
    if match is None:
        raise ValueError(f"unknown layout: {value!r} is not a date like 16-Jun-2026")
    month = _MONTH_NAMES.get(match.group(2).lower())
    if month is None:
        raise ValueError(f"unknown layout: {value!r} has an unknown month")
    try:
        return date(int(match.group(3)), month, int(match.group(1)))
    except ValueError:
        raise ValueError(f"unknown layout: {value!r} is not a real date") from None


def _document(path: Path) -> dict[str, Any]:
    """The gzipped JSON body as an object; a body of another shape is an error."""
    document = json.loads(gzip.decompress(path.read_bytes()))
    if not isinstance(document, dict):
        raise ValueError("unknown layout: the answer is not a JSON object")
    return document


def _daily_rows(
    path: Path, *, isin: str, ticker: str, sha: str, captured_at: str
) -> list[dict[str, Any]]:
    """One row per session; prices are kept as Mubasher gives them, not as raw."""
    data = _document(path).get("data")
    if not isinstance(data, list):
        raise ValueError("unknown layout: the answer's data is not a list")
    rows: list[dict[str, Any]] = []
    for raw in data:
        if not isinstance(raw, dict):
            raise ValueError("unknown layout: a row is not a JSON object")
        seconds = _number(raw.get("time"))
        if seconds is None:
            raise ValueError("unknown layout: a row has no time")
        close = _number(raw.get("closePrice"))
        market_cap = _number(raw.get("marketTotalCapital"))
        implied = (
            market_cap / close
            if market_cap is not None and close is not None and market_cap > 0 and close > 0
            else None
        )
        rows.append(
            {
                "isin": isin,
                "ticker": ticker,
                "trade_date": datetime.fromtimestamp(int(seconds), tz=timezone.utc).date(),
                "open": _number(raw.get("open")),
                "high": _number(raw.get("highPrice")),
                "low": _number(raw.get("lowPrice")),
                "close": close,
                "vwap": _number(raw.get("vwap")),
                "volume": _number(raw.get("volume")),
                "turnover": _number(raw.get("turnover")),
                "trades": _number(raw.get("numberOfTrades")),
                "market_cap": market_cap,
                "cash_in_turnover": _number(raw.get("cashInTurnover")),
                "cash_out_turnover": _number(raw.get("cashOutTurnover")),
                "total_bid_qty": _number(raw.get("totalBidQuantity")),
                "total_ask_qty": _number(raw.get("totalAskQuantity")),
                "previous_close": _number(raw.get("previousClose")),
                "implied_shares": implied,
                "file_sha256": sha,
                "captured_at": captured_at,
            }
        )
    return rows


def _snapshot_row(
    path: Path, *, isin: str, ticker: str, sha: str, captured_at: str
) -> dict[str, Any]:
    """One share snapshot; its numbers arrive as strings and may be null or ""."""
    data = _document(path).get("data")
    if not isinstance(data, dict):
        raise ValueError("unknown layout: the answer's data is not an object")
    return {
        "isin": isin,
        "ticker": ticker,
        "captured_at": captured_at,
        "outstanding_shares": _number(data.get("outstandingShares")),
        "free_float_shares": _number(data.get("freeFloatShares")),
        "free_float_pct": _number(data.get("freeFloatPercentage")),
        "ex_dividend_date": _day(data.get("exDividendDate")),
        "dividend": _number(data.get("dividend")),
        "file_sha256": sha,
    }


def _write(frame: pl.DataFrame, path: Path) -> None:
    """Write atomically: a crash cannot leave a half-written table."""
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    frame.write_parquet(temporary)
    os.replace(temporary, path)


def _latest_captured(frame: pl.DataFrame) -> dict[str, datetime]:
    """Ticker -> the newest ``captured_at`` the table already holds."""
    latest: dict[str, datetime] = {}
    if frame.height == 0:
        return latest
    for ticker, stamp in zip(frame["ticker"].to_list(), frame["captured_at"].to_list()):
        moment = _moment(stamp)
        if ticker is None or moment is None:
            continue
        key = str(ticker)
        if key not in latest or moment > latest[key]:
            latest[key] = moment
    return latest


def _known_hashes(frame: pl.DataFrame) -> set[str]:
    """The hashes already in the snapshot table; the column may be absent."""
    if frame.height == 0:
        return set()
    return {str(value) for value in frame["file_sha256"].to_list() if value is not None}


def load_daily(
    root: Path,
    *,
    isin_by_ticker: Mapping[str, str],
    now: datetime,
    new_only: bool = False,
) -> dict[str, Any]:
    """Load every overview answer not yet filed, replacing a ticker's old history.

    The newest chartData capture of a ticker wins in full: an older one is
    skipped, and a capture no newer than what the table holds changes nothing.
    Share snapshots append, one per new body. A company missing from the
    securities table is reported and adds nothing, because the table is keyed
    by ISIN and a guessed one would be wrong.
    """
    root = Path(root)
    fallback = now.isoformat()
    records = _records(root / INDEX)
    daily_path = root / DAILY
    snapshot_path = root / SNAPSHOTS

    existing_daily = (
        pl.read_parquet(daily_path) if daily_path.exists() else pl.DataFrame(schema=DAILY_SCHEMA)
    )
    existing_snapshots = (
        pl.read_parquet(snapshot_path)
        if snapshot_path.exists()
        else pl.DataFrame(schema=SNAPSHOT_SCHEMA)
    )
    latest_in_table = _latest_captured(existing_daily)
    known_snapshots = _known_hashes(existing_snapshots)

    unknown: list[str] = []
    seen_unknown: set[str] = set()
    errors: dict[str, str] = {}
    skipped = 0

    chart_records: dict[str, list[dict[str, Any]]] = {}
    snapshot_records: list[dict[str, Any]] = []
    for record in records:
        ticker = str(record.get("ticker") or "").strip()
        if not ticker:
            continue
        kind = _kind(str(record.get("url") or ""))
        if kind == "chartData":
            chart_records.setdefault(ticker.upper(), []).append(record)
        elif kind == "information":
            snapshot_records.append(record)

    def isin_for(ticker: str) -> str | None:
        return isin_by_ticker.get(ticker) or isin_by_ticker.get(ticker.upper())

    def report_unknown(ticker: str) -> None:
        key = ticker.upper()
        if key not in seen_unknown:
            seen_unknown.add(key)
            unknown.append(ticker)

    replaced: dict[str, list[dict[str, Any]]] = {}
    held_tickers = set(existing_daily["ticker"].unique().to_list()) if existing_daily.height else set()
    for ticker, group in chart_records.items():
        if new_only and ticker in held_tickers:
            continue                    # D3: add missing tickers, never rewrite a held history
        isin = isin_for(ticker)
        if isin is None:
            report_unknown(ticker)
            continue
        newest = max(group, key=lambda record: _moment(record.get("captured_at")) or datetime.min)
        stamp = _moment(newest.get("captured_at")) or now
        current = latest_in_table.get(ticker)
        if current is not None and stamp <= current:
            skipped += len(group)
            continue
        sha = str(newest.get("sha256") or "").strip()
        path = _capture_file(root, ticker, sha)
        if path is None:
            errors[str(root / RAW / ticker / f"_{sha[:12]}.json.gz")] = "capture file not found"
            continue
        try:
            rows = _daily_rows(
                path,
                isin=isin,
                ticker=ticker,
                sha=sha,
                captured_at=str(newest.get("captured_at") or fallback),
            )
        except (OSError, EOFError, ValueError) as exc:
            errors[str(path)] = str(exc)
            continue
        replaced[ticker] = rows
        skipped += len(group) - 1

    snapshot_rows: list[dict[str, Any]] = []
    for record in snapshot_records:
        ticker = str(record.get("ticker") or "").strip()
        isin = isin_for(ticker)
        if isin is None:
            report_unknown(ticker)
            continue
        sha = str(record.get("sha256") or "").strip()
        if sha in known_snapshots:
            skipped += 1
            continue
        path = _capture_file(root, ticker, sha)
        if path is None:
            errors[str(root / RAW / ticker / f"_{sha[:12]}.json.gz")] = "capture file not found"
            continue
        try:
            row = _snapshot_row(
                path,
                isin=isin,
                ticker=ticker.upper(),
                sha=sha,
                captured_at=str(record.get("captured_at") or fallback),
            )
        except (OSError, EOFError, ValueError) as exc:
            errors[str(path)] = str(exc)
            continue
        snapshot_rows.append(row)
        known_snapshots.add(sha)

    if replaced:
        kept = existing_daily.filter(~pl.col("ticker").is_in(list(replaced)))
        fresh = pl.DataFrame(
            [row for rows in replaced.values() for row in rows], schema=DAILY_SCHEMA
        )
        _write(pl.concat([kept, fresh], how="vertical"), daily_path)

    if snapshot_rows:
        fresh_snapshots = pl.DataFrame(snapshot_rows, schema=SNAPSHOT_SCHEMA)
        _write(pl.concat([existing_snapshots, fresh_snapshots], how="vertical"), snapshot_path)

    return {
        "daily_tickers": len(replaced),
        "daily_rows": sum(len(rows) for rows in replaced.values()),
        "snapshots_added": len(snapshot_rows),
        "skipped": skipped,
        "unknown_tickers": unknown,
        "errors": errors,
    }


# ---------------------------------------------------------------- main


def egx_stock_info_isins(root: Path, known: Mapping[str, str]) -> dict[str, str]:
    """D3 (2026-11-22): ticker -> ISIN from EGX's own stock-info pages for tickers the
    securities table lacks. EGX's Reuters code (``NDRL.CA``) gives the ticker; a ticker with
    more than one ISIN there is left out rather than guessed."""
    path = root / "silver" / "stock_info_history" / "stock_info_history.parquet"
    if not path.exists():
        return {}
    table = pl.read_parquet(path, columns=["reuters", "isin"]).drop_nulls()
    pairs: dict[str, set[str]] = {}
    for reuters, isin in table.unique().iter_rows():
        ticker = str(reuters).split(".")[0].upper()
        pairs.setdefault(ticker, set()).add(str(isin))
    found = {t: next(iter(i)) for t, i in pairs.items() if len(i) == 1 and t not in known}
    # Mubasher writes a few tickers with a trailing dot or a rights suffix of its own.
    for ticker in list(found):
        found.setdefault(ticker + ".", found[ticker])
    return found


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Load captured Mubasher daily history and share snapshots. No network request."
    )
    parser.add_argument("--root", type=Path, default=Path("egx_data"))
    parser.add_argument("--new-only", action="store_true",
                        help="D3: load only tickers absent from the table; never replace a held history")
    parser.add_argument("--egx-isins", action="store_true",
                        help="D3: map tickers missing from the securities table through EGX's own "
                             "stock-info pages (stock_info_history), reported per ticker")
    args = parser.parse_args()

    root: Path = args.root
    isin_by_ticker = dict(security_map(Warehouse(root=root).silver_securities()))
    if args.egx_isins:
        added = egx_stock_info_isins(root, isin_by_ticker)
        if added:
            print("ISIN from EGX stock-info pages: " + ", ".join(f"{t}={i}" for t, i in sorted(added.items())))
        isin_by_ticker.update(added)
    result = load_daily(root, isin_by_ticker=isin_by_ticker, now=datetime.now(), new_only=args.new_only)
    print(
        f"Daily history: {result['daily_tickers']} ticker(s), {result['daily_rows']} row(s); "
        f"{result['snapshots_added']} share snapshot(s); {result['skipped']} skipped."
    )
    unknown = result["unknown_tickers"]
    print(
        "Ticker(s) not in the securities table: " + ", ".join(unknown)
        if unknown
        else "Every ticker is in the securities table."
    )
    for name, message in result["errors"].items():
        print(f"Skipped {name}: {message}")


if __name__ == "__main__":
    main()
