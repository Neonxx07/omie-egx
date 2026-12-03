"""File the owner's hand-exported Mubasher statements, unchanged, and turn them into rows.

    omie-mubasher-import                    # ~/Downloads -> egx_data
    omie-mubasher-import --inbox DIR --root DIR

Mubasher's ``robots.txt`` forbids automated access, so the owner exports each
statement by hand. This command takes those CSVs out of the inbox, keeps the
original bytes as gzipped evidence under ``raw/mubasher``, and appends the
parsed cells to ``silver/mubasher_statements``. It makes no network request.

A file is filed only when its company is known: a ticker at the start of the
filename wins; otherwise an income statement is matched against EGX's filed
net profits, and a balance sheet or cash-flow file exported in the same
session follows that income statement. Anything still unknown stays exactly
where it is and is listed.
"""

from __future__ import annotations

import argparse
import csv
import gzip
import hashlib
import io
import os
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path
from typing import Any

import polars as pl

from egxdata.mubasher_export import StatementValue, identify, parse_export

#: The first line the owner's export carries for each statement Mubasher offers.
KNOWN_STATEMENTS = {
    "income statement": "Income Statement",
    "balance sheet": "Balance Sheet",
    "cash flow": "Cash Flow",
    "cash flow statement": "Cash Flow Statement",
}
INCOME = "Income Statement"
SILVER = Path("silver") / "mubasher_statements" / "mubasher_statements.parquet"
ANNOUNCEMENTS = Path("silver") / "statement_announcements" / "statement_announcements.parquet"
SECURITIES = Path("silver") / "securities" / "securities.parquet"

#: Fixed types keep an appended batch identical to the first one, even when a
#: column is entirely null in the new rows (a disclosure URL, say).
SCHEMA: dict[str, pl.DataType] = {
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


@dataclass
class _InboxFile:
    """A known-statement CSV in the inbox, and what we have worked out about it."""

    path: Path
    statement: str
    mtime: float
    rows: list[StatementValue] = field(default_factory=list)
    ticker: str | None = None


def _read_text(path: Path) -> str | None:
    """UTF-8 as Mubasher writes it, with cp1252 as a safe second try."""
    for encoding in ("utf-8-sig", "cp1252"):
        try:
            return path.read_text(encoding=encoding)
        except UnicodeDecodeError:
            continue
        except OSError:
            return None
    return None


def _statement_name(text: str) -> str:
    """The first non-empty line's first CSV cell, quotes removed."""
    for line in text.lstrip("\ufeff").splitlines():
        if not line.strip():
            continue
        row = next(csv.reader([line]), [])
        return row[0].strip() if row else ""
    return ""


def _ticker_from_name(stem: str, tickers: Sequence[str]) -> str | None:
    """``COMI_...``, ``COMI-...``, ``COMI ...``: a known ticker then a separator.

    Longest ticker first so a prefix of a longer listed ticker cannot win.
    """
    upper = stem.upper()
    for ticker in sorted(tickers, key=len, reverse=True):
        head = ticker.upper()
        if not upper.startswith(head):
            continue
        rest = upper[len(head):]
        if not rest or rest[0] in "_- .":
            return ticker
    return None


def _slug(statement: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", statement.lower()).strip("_") or "statement"


def _write_gzip(target: Path, data: bytes) -> None:
    """Write the compressed evidence atomically; the caller removes the inbox file."""
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = target.with_name(target.name + ".tmp")
    temporary.write_bytes(gzip.compress(data, mtime=0))
    os.replace(temporary, target)


def _empty() -> pl.DataFrame:
    return pl.DataFrame(schema=SCHEMA)


def _read_existing(path: Path) -> pl.DataFrame:
    if not path.exists():
        return _empty()
    frame = pl.read_parquet(path)
    return frame.select([pl.col(column).cast(dtype).alias(column) for column, dtype in SCHEMA.items()])


def _rows(
    file: _InboxFile,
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
            "period_from": row.period_from,
            "period_to": row.period_to,
            "months": row.months,
            "value": row.value,
            "currency": row.currency,
            "disclosure_url": row.disclosure_url,
            "file_sha256": sha,
            "imported_at": stamped,
        }
        for row in file.rows
    ]


def _append(path: Path, records: list[dict[str, Any]]) -> None:
    """Append and replace atomically: a crash cannot leave a half-written table."""
    existing = _read_existing(path)
    fresh = pl.DataFrame(
        {column: [record[column] for record in records] for column in SCHEMA},
        schema=SCHEMA,
    )
    combined = pl.concat([existing, fresh])
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    combined.write_parquet(temporary)
    os.replace(temporary, path)


def import_inbox(
    inbox: Path,
    root: Path,
    *,
    candidates: Mapping[str, Mapping[tuple[date, date], Sequence[float]]],
    isin_to_ticker: Mapping[str, str],
    now: datetime,
    same_session_minutes: int = 30,
) -> dict[str, Any]:
    """File every statement whose company is known; leave the rest in place.

    ``candidates`` is the ISIN -> period -> EGX filed net profits map that
    :func:`identify` needs. A balance sheet or cash-flow export is attached by
    its modified time to the income statement exported in the same session,
    and only when that points at one company.
    """
    inbox = Path(inbox)
    root = Path(root)
    tickers = sorted(set(isin_to_ticker.values()))
    ticker_to_isin = {ticker: isin for isin, ticker in isin_to_ticker.items()}

    files: list[_InboxFile] = []
    for path in sorted(inbox.iterdir()):
        if not path.is_file() or path.suffix.lower() != ".csv":
            continue
        text = _read_text(path)
        if text is None:
            continue
        statement = KNOWN_STATEMENTS.get(_statement_name(text).lower())
        if statement is None:
            continue
        entry = _InboxFile(path=path, statement=statement, mtime=path.stat().st_mtime)
        try:
            entry.rows = parse_export(text)
        except ValueError:
            # A known statement name with an unknown layout is left untouched;
            # guessing at its numbers would be worse than filing nothing.
            entry.rows = []
        entry.ticker = _ticker_from_name(path.stem, tickers)
        files.append(entry)

    identified_income: list[_InboxFile] = []
    for entry in files:
        if entry.statement != INCOME:
            continue
        if entry.ticker is None and entry.rows:
            isin = identify(entry.rows, candidates)
            if isin is not None:
                entry.ticker = isin_to_ticker.get(isin)
        if entry.ticker is not None:
            identified_income.append(entry)

    window = same_session_minutes * 60
    for entry in files:
        if entry.ticker is not None or entry.statement == INCOME:
            continue
        near = {
            income.ticker
            for income in identified_income
            if income.ticker is not None
            and abs(entry.mtime - income.mtime) <= window
        }
        if len(near) == 1:
            entry.ticker = near.pop()

    statement_path = root / SILVER
    existing = _read_existing(statement_path)
    known_hashes = set(existing["file_sha256"].to_list())
    new_records: list[dict[str, Any]] = []
    imported: list[str] = []
    unidentified: list[str] = []
    duplicates = 0

    for entry in files:
        if entry.ticker is None or not entry.rows:
            unidentified.append(str(entry.path))
            continue
        isin = ticker_to_isin.get(entry.ticker)
        if isin is None:
            unidentified.append(str(entry.path))
            continue
        data = entry.path.read_bytes()
        sha = hashlib.sha256(data).hexdigest()
        target = root / "raw" / "mubasher" / entry.ticker / f"{_slug(entry.statement)}_{sha[:12]}.csv.gz"

        if target.exists():
            entry.path.unlink(missing_ok=True)
            duplicates += 1
            continue

        _write_gzip(target, data)
        entry.path.unlink(missing_ok=True)
        imported.append(str(target))

        if sha in known_hashes:
            continue
        known_hashes.add(sha)
        new_records.extend(_rows(entry, isin=isin, ticker=entry.ticker, sha=sha, now=now))

    if new_records:
        _append(statement_path, new_records)

    return {
        "imported": imported,
        "duplicates": duplicates,
        "unidentified": unidentified,
        "rows_added": len(new_records),
    }


# ---------------------------------------------------------------- main


def _as_date(value: object) -> date | None:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    if isinstance(value, str):
        try:
            return date.fromisoformat(value[:10])
        except ValueError:
            return None
    return None


def build_candidates(path: Path) -> dict[str, dict[tuple[date, date], list[float]]]:
    """ISIN -> period -> EGX's filed net profits, for annual and shorter forms.

    Both consolidated and standalone filings for a period are kept: either may
    be the basis the export used, and ``identify`` accepts a match against any.
    """
    if not path.exists():
        return {}
    frame = pl.read_parquet(path)
    needed = {"isin", "period_start", "period_end", "net_profit"}
    if not needed <= set(frame.columns):
        return {}
    out: dict[str, dict[tuple[date, date], list[float]]] = {}
    for isin, start, end, profit in zip(
        frame["isin"].to_list(),
        frame["period_start"].to_list(),
        frame["period_end"].to_list(),
        frame["net_profit"].to_list(),
    ):
        if isin is None or profit is None:
            continue
        first, last = _as_date(start), _as_date(end)
        if first is None or last is None:
            continue
        if not 0 < (last - first).days <= 370:
            continue
        out.setdefault(str(isin), {}).setdefault((first, last), []).append(float(profit))
    return out


def security_map(path: Path) -> dict[str, str]:
    """ISIN -> ticker, read the way ``tools/tv_trial.py`` reads the securities table."""
    if not path.exists():
        return {}
    frame = pl.read_parquet(path)
    if not {"isin", "ticker"} <= set(frame.columns):
        return {}
    return {
        str(isin): str(ticker)
        for isin, ticker in zip(frame["isin"].to_list(), frame["ticker"].to_list())
        if isin is not None and ticker is not None
    }


def main() -> None:
    parser = argparse.ArgumentParser(
        description="File hand-exported Mubasher statement CSVs from an inbox. No network request."
    )
    parser.add_argument("--inbox", type=Path, default=Path.home() / "Downloads")
    parser.add_argument("--root", type=Path, default=Path("egx_data"))
    args = parser.parse_args()

    inbox: Path = args.inbox
    root: Path = args.root
    if not inbox.is_dir():
        print(f"Inbox not found: {inbox}")
        return

    result = import_inbox(
        inbox,
        root,
        candidates=build_candidates(root / ANNOUNCEMENTS),
        isin_to_ticker=security_map(root / SECURITIES),
        now=datetime.now(),
    )
    table = root / SILVER
    print(f"Imported {len(result['imported'])} statement file(s); {result['duplicates']} duplicate(s).")
    print(f"Added {result['rows_added']} row(s) to {table}.")
    left = ", ".join(Path(path).name for path in result["unidentified"])
    print(f"Left {len(result['unidentified'])} file(s) unidentified" + (f": {left}" if left else "."))


if __name__ == "__main__":
    main()
