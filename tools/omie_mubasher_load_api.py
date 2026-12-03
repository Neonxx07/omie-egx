"""Turn the statement answers task 007 captured into rows in the statements table.

    omie-mubasher-load-api                  # egx_data -> silver/mubasher_statements
    omie-mubasher-load-api --root DIR

Task 007 keeps, per company, the JSON answers Mubasher's own page loaded, with an
``index.jsonl`` naming each file. This command parses the three statement
answers and appends them to the same table the hand-export importer writes,
carrying each row's ``path`` through the nesting. A file whose bytes are already
in the table is skipped, so running it twice adds nothing. It makes no network
request and deletes no capture.
"""

from __future__ import annotations

import argparse
import gzip
import json
import os
from collections.abc import Mapping, Sequence
from datetime import datetime
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import polars as pl

from egxdata.mubasher_export import StatementValue, parse_api_tree, statement_kind
from warehouse.layout import Warehouse

SILVER = Path("silver") / "mubasher_statements" / "mubasher_statements.parquet"
SECURITIES = Path("silver") / "securities" / "securities.parquet"
RAW = Path("raw") / "mubasher_api"
INDEX = RAW / "index.jsonl"

#: Fixed types keep an appended batch identical to the first one, even when a
#: column is entirely null in the new rows. ``path`` is new: older rows from the
#: CSV importer simply have no nesting.
SCHEMA: dict[str, pl.DataType] = {
    "isin": pl.Utf8,
    "ticker": pl.Utf8,
    "statement": pl.Utf8,
    "line": pl.Utf8,
    "path": pl.Utf8,
    "period_from": pl.Date,
    "period_to": pl.Date,
    "months": pl.Int64,
    "value": pl.Float64,
    "currency": pl.Utf8,
    "disclosure_url": pl.Utf8,
    "file_sha256": pl.Utf8,
    "imported_at": pl.Utf8,
}


def _moment(value: object) -> datetime | None:
    """A stored ``captured_at`` as a naive datetime, so a wall-clock now compares."""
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


def _latest_initial(records: Sequence[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """Ticker -> its newest ``initialData`` answer, where the currency lives."""
    newest: dict[str, dict[str, Any]] = {}
    for record in records:
        url = str(record.get("url") or "")
        if not urlsplit(url).path.rstrip("/").endswith("/financials/initialData"):
            continue
        ticker = str(record.get("ticker") or "").strip().upper()
        stamp = _moment(record.get("captured_at"))
        if not ticker or stamp is None:
            continue
        current = newest.get(ticker)
        if current is None or stamp > (_moment(current.get("captured_at")) or stamp):
            newest[ticker] = record
    return newest


def _currency(root: Path, record: Mapping[str, Any] | None) -> str:
    """``data.currency`` from an initialData answer; "" when there is none."""
    if record is None:
        return ""
    path = _capture_file(
        root, str(record.get("ticker") or ""), str(record.get("sha256") or "")
    )
    if path is None:
        return ""
    try:
        document = json.loads(gzip.decompress(path.read_bytes()))
    except (OSError, EOFError, ValueError):
        return ""
    if not isinstance(document, dict):
        return ""
    data = document.get("data")
    if not isinstance(data, dict):
        return ""
    currency = data.get("currency")
    return str(currency).strip() if currency else ""


def _known_hashes(path: Path) -> set[str]:
    """The hashes already in the table; an older table may not have the column."""
    if not path.exists():
        return set()
    if "file_sha256" not in pl.read_parquet_schema(path):
        return set()
    frame = pl.read_parquet(path, columns=["file_sha256"])
    return {str(value) for value in frame["file_sha256"].to_list() if value is not None}


def _append(path: Path, records: list[dict[str, Any]]) -> None:
    """Append and replace atomically: a crash cannot leave a half-written table.

    ``how="diagonal"`` keeps the older rows that were written before ``path``
    existed; their ``path`` is null, and a new row's is its nesting.
    """
    existing = pl.read_parquet(path) if path.exists() else pl.DataFrame(schema=SCHEMA)
    fresh = pl.DataFrame(
        {column: [record[column] for record in records] for column in SCHEMA},
        schema=SCHEMA,
    )
    combined = pl.concat([existing, fresh], how="diagonal")
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    combined.write_parquet(temporary)
    os.replace(temporary, path)


def _rows(
    rows: Sequence[StatementValue],
    *,
    isin: str,
    ticker: str,
    sha: str,
    now: datetime,
) -> list[dict[str, Any]]:
    stamped = now.isoformat()
    return [
        {
            "isin": isin,
            "ticker": ticker,
            "statement": row.statement,
            "line": row.line,
            "path": row.path,
            "period_from": row.period_from,
            "period_to": row.period_to,
            "months": row.months,
            "value": row.value,
            "currency": row.currency,
            "disclosure_url": row.disclosure_url,
            "file_sha256": sha,
            "imported_at": stamped,
        }
        for row in rows
    ]


def load_captures(
    root: Path,
    *,
    isin_by_ticker: Mapping[str, str],
    now: datetime,
) -> dict[str, Any]:
    """Append every captured statement answer we have not already filed.

    A company whose ticker is not in the securities table is reported and adds
    nothing: the table is keyed by ISIN, and a guessed one would be wrong. A
    file already in the table's ``file_sha256`` column is skipped for the same
    reason a repeated capture is a duplicate, not new evidence.
    """
    root = Path(root)
    records = _records(root / INDEX)
    initial = _latest_initial(records)
    table = root / SILVER
    known = _known_hashes(table)

    files = 0
    skipped = 0
    unknown: list[str] = []
    errors: dict[str, str] = {}
    captured: list[dict[str, Any]] = []

    for record in records:
        url = str(record.get("url") or "")
        if statement_kind(url) is None:
            continue
        files += 1
        ticker = str(record.get("ticker") or "").strip()
        sha = str(record.get("sha256") or "").strip()
        endpoint = str(record.get("endpoint") or "unknown")
        expected = root / RAW / ticker.upper() / f"{endpoint}_{sha[:12]}.json.gz"
        path = _capture_file(root, ticker, sha)
        if path is None:
            errors[str(expected)] = "capture file not found"
            continue

        isin = isin_by_ticker.get(ticker) or isin_by_ticker.get(ticker.upper())
        if isin is None:
            if ticker not in unknown:
                unknown.append(ticker)
            continue
        if sha in known:
            skipped += 1
            continue

        currency = _currency(root, initial.get(ticker.upper()))
        try:
            rows = parse_api_tree(gzip.decompress(path.read_bytes()), url, currency)
        except (OSError, EOFError, ValueError) as exc:
            errors[str(path)] = str(exc)
            continue

        captured.extend(_rows(rows, isin=isin, ticker=ticker, sha=sha, now=now))
        known.add(sha)

    if captured:
        _append(table, captured)

    return {
        "files": files,
        "rows_added": len(captured),
        "skipped_duplicates": skipped,
        "unknown_tickers": unknown,
        "errors": errors,
    }


# ---------------------------------------------------------------- main


def security_map(path: Path) -> dict[str, str]:
    """Ticker -> ISIN from the securities table, read the way ``tools/tv_trial.py`` does."""
    if not path.exists():
        return {}
    frame = pl.read_parquet(path)
    if not {"isin", "ticker"} <= set(frame.columns):
        return {}
    return {
        str(ticker): str(isin)
        for isin, ticker in zip(frame["isin"].to_list(), frame["ticker"].to_list())
        if isin is not None and ticker is not None
    }


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Load captured Mubasher statement API answers. No network request."
    )
    parser.add_argument("--root", type=Path, default=Path("egx_data"))
    args = parser.parse_args()

    root: Path = args.root
    result = load_captures(
        root,
        isin_by_ticker=security_map(Warehouse(root=root).silver_securities()),
        now=datetime.now(),
    )
    print(
        f"Read {result['files']} statement file(s); added {result['rows_added']} row(s); "
        f"{result['skipped_duplicates']} already loaded."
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
