"""Turn the captured quarterly summaries into one table, and check them against the year.

    omie-mubasher-load-quarterly           # egx_data -> silver/mubasher_quarterly
    omie-mubasher-load-quarterly --check   # do the quarters add up to the year?

The overview page loads a quarterly summary under the same API mark as the
statements, so task 009's capture already keeps it. This command parses those
answers into one table. Mubasher may restate a quarter, so the newest capture of
a company replaces all of that company's rows rather than mixing two vintages.
``--check`` compares each year's four net-income quarters with the yearly Income
Statement under both readings -- standalone quarters or year-to-date -- and
prints the counts; which reading is right is the planner's call, not this
command's. It makes no network request and deletes no capture.
"""

from __future__ import annotations

import argparse
import gzip
import json
import os
from collections.abc import Mapping
from datetime import date, datetime
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import polars as pl

from egxdata.mubasher_capture import API_MARK
from egxdata.mubasher_export import is_quarterly_summary, parse_quarterly
from omie_mubasher_load_api import security_map
from warehouse.layout import Warehouse

RAW = Path("raw") / "mubasher_api"
INDEX = RAW / "index.jsonl"
QUARTERLY = Path("silver") / "mubasher_quarterly" / "mubasher_quarterly.parquet"
STATEMENTS = Path("silver") / "mubasher_statements" / "mubasher_statements.parquet"

#: Fixed types keep a replaced batch identical to the one it replaces, even
#: when a column is entirely null in the new rows.
SCHEMA: dict[str, pl.DataType] = {
    "isin": pl.Utf8,
    "ticker": pl.Utf8,
    "series": pl.Utf8,
    "year": pl.Int64,
    "quarter": pl.Int64,
    "value": pl.Float64,
    "file_sha256": pl.Utf8,
    "captured_at": pl.Utf8,
}

#: One row per (isin, year): the yearly figure beside both quarterly readings.
RECONCILE_SCHEMA: dict[str, pl.DataType] = {
    "isin": pl.Utf8,
    "year": pl.Int64,
    "annual": pl.Float64,
    "sum_q": pl.Float64,
    "q4": pl.Float64,
    "matches_sum": pl.Boolean,
    "matches_q4": pl.Boolean,
}

#: The yearly line and statement the reconciliation compares against.
ANNUAL_LINE = "Net income (loss)"
ANNUAL_STATEMENT = "Income Statement"
ANNUAL_MONTHS = 12
#: A match within one percent of the year; a zero year must match exactly.
TOLERANCE = 0.01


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


def _is_financials(url: str) -> bool:
    """True for any answer of the summary endpoint, quarterly or not."""
    path = urlsplit(url).path
    if API_MARK not in path:
        return False
    after = path.split(API_MARK, 1)[1]
    return after.split("/", 1)[0].strip() == "financials"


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


def _quarterly_rows(
    path: Path,
    *,
    url: str,
    isin: str,
    ticker: str,
    sha: str,
    captured_at: str,
) -> list[dict[str, Any]]:
    """One row per non-empty figure; the URL supplies the scale for every value."""
    values = parse_quarterly(gzip.decompress(path.read_bytes()), url)
    return [
        {
            "isin": isin,
            "ticker": ticker,
            "series": value.series,
            "year": value.year,
            "quarter": value.quarter,
            "value": value.value,
            "file_sha256": sha,
            "captured_at": captured_at,
        }
        for value in values
    ]


def load_quarterly(
    root: Path,
    *,
    isin_by_ticker: Mapping[str, str],
    now: datetime,
) -> dict[str, Any]:
    """Load every quarterly summary not yet filed, replacing a ticker's old rows.

    The newest quarterly capture of a ticker wins in full: an older one is
    skipped, and a capture no newer than what the table holds changes nothing,
    because a mix of two vintages of the same quarter would be wrong. A company
    missing from the securities table is reported and adds nothing, because the
    table is keyed by ISIN and a guessed one would be wrong.
    """
    root = Path(root)
    fallback = now.isoformat()
    records = _records(root / INDEX)
    table_path = root / QUARTERLY

    existing = (
        pl.read_parquet(table_path) if table_path.exists() else pl.DataFrame(schema=SCHEMA)
    )
    latest_in_table = _latest_captured(existing)

    unknown: list[str] = []
    seen_unknown: set[str] = set()
    errors: dict[str, str] = {}
    skipped = 0

    groups: dict[str, list[dict[str, Any]]] = {}
    for record in records:
        url = str(record.get("url") or "")
        if is_quarterly_summary(url):
            ticker = str(record.get("ticker") or "").strip()
            if ticker:
                groups.setdefault(ticker.upper(), []).append(record)
        elif _is_financials(url):
            skipped += 1

    def isin_for(ticker: str) -> str | None:
        return isin_by_ticker.get(ticker) or isin_by_ticker.get(ticker.upper())

    def report_unknown(ticker: str) -> None:
        key = ticker.upper()
        if key not in seen_unknown:
            seen_unknown.add(key)
            unknown.append(ticker)

    replaced: dict[str, list[dict[str, Any]]] = {}
    for ticker, group in groups.items():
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
            errors[str(root / RAW / ticker / f"financials_{sha[:12]}.json.gz")] = (
                "capture file not found"
            )
            continue
        try:
            rows = _quarterly_rows(
                path,
                url=str(newest.get("url") or ""),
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

    if replaced:
        kept = existing.filter(~pl.col("ticker").is_in(list(replaced)))
        fresh = pl.DataFrame(
            [row for rows in replaced.values() for row in rows], schema=SCHEMA
        )
        _write(pl.concat([kept, fresh], how="vertical"), table_path)

    return {
        "quarterly_tickers": len(replaced),
        "quarterly_rows": sum(len(rows) for rows in replaced.values()),
        "skipped": skipped,
        "unknown_tickers": unknown,
        "errors": errors,
    }


# ------------------------------------------------------- check the quarters


def reconcile(quarterly: pl.DataFrame, yearly: pl.DataFrame) -> pl.DataFrame:
    """Compare each year's four net-income quarters with its yearly figure.

    Only a year with all four quarters and a yearly figure is compared: a
    missing quarter is not a zero. Both readings are tested because the answer
    alone cannot say whether a quarter is standalone or year-to-date.
    """
    by_quarter: dict[tuple[str, int], dict[int, float]] = {}
    if quarterly.height:
        for row in quarterly.iter_rows(named=True):
            if row.get("series") != "netIncome":
                continue
            isin, year, quarter, value = (
                row.get("isin"),
                row.get("year"),
                row.get("quarter"),
                row.get("value"),
            )
            if isin is None or year is None or quarter is None or value is None:
                continue
            by_quarter.setdefault((str(isin), int(year)), {})[int(quarter)] = float(value)

    annuals: dict[tuple[str, int], float] = {}
    if yearly.height:
        for row in yearly.iter_rows(named=True):
            isin, period_to, value = row.get("isin"), row.get("period_to"), row.get("value")
            if isin is None or not isinstance(period_to, date) or value is None:
                continue
            annuals[(str(isin), period_to.year)] = float(value)

    out: list[dict[str, Any]] = []
    for (isin, year), quarters in sorted(by_quarter.items()):
        if set(quarters) != {1, 2, 3, 4}:
            continue
        annual = annuals.get((isin, year))
        if annual is None:
            continue
        sum_q = quarters[1] + quarters[2] + quarters[3] + quarters[4]
        q4 = quarters[4]
        tolerance = TOLERANCE * abs(annual)
        out.append(
            {
                "isin": isin,
                "year": year,
                "annual": annual,
                "sum_q": sum_q,
                "q4": q4,
                "matches_sum": abs(sum_q - annual) <= tolerance,
                "matches_q4": abs(q4 - annual) <= tolerance,
            }
        )
    return pl.DataFrame(out, schema=RECONCILE_SCHEMA)


def _annual_rows(frame: pl.DataFrame) -> pl.DataFrame:
    """The statements table narrowed to the yearly net-income line."""
    columns = set(frame.columns)
    if not {"months", "line", "statement"} <= columns:
        return frame
    return frame.filter(
        (pl.col("months") == ANNUAL_MONTHS)
        & (pl.col("line") == ANNUAL_LINE)
        & (pl.col("statement") == ANNUAL_STATEMENT)
    )


def check(root: Path) -> None:
    """Print how the quarters line up with the year, under each reading."""
    quarterly_path = root / QUARTERLY
    yearly_path = root / STATEMENTS
    if not quarterly_path.exists() or not yearly_path.exists():
        print("Nothing to compare: load the quarterly and statements tables first.")
        return
    table = reconcile(
        pl.read_parquet(quarterly_path), _annual_rows(pl.read_parquet(yearly_path))
    )
    compared = table.height
    sum_matches = table.filter(pl.col("matches_sum")).height
    q4_matches = table.filter(pl.col("matches_q4")).height
    neither = table.filter(~pl.col("matches_sum") & ~pl.col("matches_q4")).height
    print(f"Years compared: {compared}")
    print(f"Matching as standalone quarters (Q1+Q2+Q3+Q4): {sum_matches}")
    print(f"Matching as year-to-date (Q4 equals the year): {q4_matches}")
    print(f"Matching neither: {neither}")


# ---------------------------------------------------------------- main


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Load captured Mubasher quarterly summaries and check them. No network request."
    )
    parser.add_argument("--root", type=Path, default=Path("egx_data"))
    parser.add_argument(
        "--check",
        action="store_true",
        help="compare the loaded quarters with the yearly statements and print the counts",
    )
    args = parser.parse_args()

    root: Path = args.root
    if args.check:
        check(root)
        return

    result = load_quarterly(
        root,
        isin_by_ticker=security_map(Warehouse(root=root).silver_securities()),
        now=datetime.now(),
    )
    print(
        f"Quarterly figures: {result['quarterly_tickers']} ticker(s), "
        f"{result['quarterly_rows']} row(s); {result['skipped']} skipped."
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
