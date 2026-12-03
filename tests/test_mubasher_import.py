"""The inbox importer: synthetic Mubasher exports in ``tmp_path`` only.

No file outside the temporary directory is read, no network request is made,
and the importer's own ``main`` is never run.
"""

from __future__ import annotations

import gzip
import os
import sys
from datetime import date, datetime
from pathlib import Path

import polars as pl

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))

from omie_mubasher_import import SILVER, import_inbox  # noqa: E402

SAMPLE = '''"Income Statement"
"Value in Millions (EGP)"
"Calendar Year","2025","2024","2023"
"From Date","01-Jan-2025","01-Jan-2024","01-Jan-2023"
"To Date","31-Dec-2025","31-Dec-2024","31-Dec-2023"
"Period Length","12 Months","12 Months","12 Months"
"Disclosure URL","https://ir.feedgfm.com/filecontent//2B88.pdf","https://ir.feedgfm.com/filecontent//E1A1.pdf","https://ir.feedgfm.com/filecontent//A7A8.pdf"
"Net interest income","107,699.63","91,064.22","52,929.66"
"Other expense","","(23,702.99)","(6,590.74)"
"Net Income (loss) after tax","82,258.82","55,256.73","29,668.87"
"Net income (loss)","82,238.85","55,196.39","29,634.54"
"Reported EPS, basic","18.250","16.390","8.590"
'''

BALANCE = '''"Balance Sheet"
"Value in Millions (EGP)"
"Calendar Year","2025","2024","2023"
"From Date","01-Jan-2025","01-Jan-2024","01-Jan-2023"
"To Date","31-Dec-2025","31-Dec-2024","31-Dec-2023"
"Period Length","12 Months","12 Months","12 Months"
"Total assets","1,000.00","900.00","800.00"
'''

ISIN = "EG0000000001"
CANDIDATES = {
    ISIN: {
        (date(2025, 1, 1), date(2025, 12, 31)): [82_258_820_000.0],
        (date(2024, 1, 1), date(2024, 12, 31)): [55_256_730_000.0],
        (date(2023, 1, 1), date(2023, 12, 31)): [29_668_870_000.0],
    }
}
ISIN_TO_TICKER = {ISIN: "COMI"}
NOW = datetime(2026, 11, 14, 12, 0)


def _write(path: Path, text: str, *, later: float = 0.0) -> Path:
    path.write_text(text, encoding="utf-8")
    if later:
        stamp = path.stat().st_mtime + later
        os.utime(path, (stamp, stamp))
    return path


def _run(inbox: Path, root: Path, *, candidates: dict[str, dict[tuple[date, date], list[float]]]):
    return import_inbox(
        inbox,
        root,
        candidates=candidates,
        isin_to_ticker=ISIN_TO_TICKER,
        now=NOW,
    )


def test_income_and_balance_are_filed_under_the_identified_ticker(tmp_path: Path) -> None:
    inbox, root = tmp_path / "inbox", tmp_path / "root"
    inbox.mkdir()
    income = _write(inbox / "statement.csv", SAMPLE)
    balance = _write(inbox / "balance.csv", BALANCE, later=300)

    result = _run(inbox, root, candidates=CANDIDATES)

    assert result["rows_added"] == 17        # 14 income rows + 3 balance rows
    assert result["duplicates"] == 0
    assert result["unidentified"] == []
    assert not income.exists() and not balance.exists()

    archived = sorted((root / "raw" / "mubasher" / "COMI").glob("*.csv.gz"))
    assert len(archived) == 2
    income_gz = next(path for path in archived if path.name.startswith("income_statement_"))
    assert gzip.decompress(income_gz.read_bytes()) == SAMPLE.encode("utf-8")

    table = pl.read_parquet(root / SILVER)
    assert set(table["ticker"].to_list()) == {"COMI"}
    assert set(table["isin"].to_list()) == {ISIN}
    assert set(table["statement"].to_list()) == {"Income Statement", "Balance Sheet"}


def test_a_ticker_in_the_filename_wins_even_when_identify_cannot(tmp_path: Path) -> None:
    inbox, root = tmp_path / "inbox", tmp_path / "root"
    inbox.mkdir()
    named = _write(inbox / "comi_income.csv", SAMPLE)

    result = _run(inbox, root, candidates={})

    assert result["rows_added"] == 14
    assert result["unidentified"] == []
    assert not named.exists()
    assert len(list((root / "raw" / "mubasher" / "COMI").glob("income_statement_*.csv.gz"))) == 1


def test_the_same_bytes_are_a_duplicate_and_add_no_rows(tmp_path: Path) -> None:
    inbox, root = tmp_path / "inbox", tmp_path / "root"
    inbox.mkdir()
    _write(inbox / "comi_first.csv", SAMPLE)
    first = _run(inbox, root, candidates=CANDIDATES)
    again = _write(inbox / "comi_second.csv", SAMPLE)

    second = _run(inbox, root, candidates=CANDIDATES)

    assert first["rows_added"] == 14
    assert second["duplicates"] == 1
    assert second["imported"] == []
    assert second["rows_added"] == 0
    assert not again.exists()
    assert pl.read_parquet(root / SILVER).height == 14


def test_an_unidentifiable_file_stays_in_the_inbox_and_is_listed(tmp_path: Path) -> None:
    inbox, root = tmp_path / "inbox", tmp_path / "root"
    inbox.mkdir()
    unknown = _write(inbox / "statement.csv", SAMPLE)

    result = _run(inbox, root, candidates={})

    assert unknown.exists()
    assert result["unidentified"] == [str(unknown)]
    assert result["imported"] == []
    assert result["rows_added"] == 0
    assert not (root / "raw").exists()


def test_other_csvs_are_left_untouched(tmp_path: Path) -> None:
    inbox, root = tmp_path / "inbox", tmp_path / "root"
    inbox.mkdir()
    notes = _write(inbox / "notes.csv", "hello,world\n")

    result = _run(inbox, root, candidates={})

    assert notes.exists() and notes.read_text(encoding="utf-8") == "hello,world\n"
    assert result == {"imported": [], "duplicates": 0, "unidentified": [], "rows_added": 0}
    assert not (root / "raw").exists()
