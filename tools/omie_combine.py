"""Write the combine table from the Mubasher statements and EGX's results announcements.

    .venv/bin/python tools/omie_combine.py

Reads the two inputs already under ``egx_data/silver``, joins them into one row
per company and fiscal year with the day each year became public, and writes
``silver/fundamentals_annual/fundamentals_annual.parquet`` atomically. It makes
no network request.
"""

from __future__ import annotations

import os
from pathlib import Path

import polars as pl

from trader.combine import combine
from trader.known_at_d7 import known_at_d7

ROOT = Path("egx_data")
STATEMENTS = ROOT / "silver" / "mubasher_statements"
ANNOUNCEMENTS = ROOT / "silver" / "statement_announcements" / "statement_announcements.parquet"
OUT = ROOT / "silver" / "fundamentals_annual" / "fundamentals_annual.parquet"
EXCLUDED = OUT.with_name("fundamentals_annual_excluded.parquet")


def _statements() -> pl.DataFrame:
    """Every statements file held, combined; an empty frame when none is there."""
    paths = sorted(STATEMENTS.glob("*.parquet"))
    if not paths:
        return pl.DataFrame()
    return pl.concat([pl.read_parquet(path) for path in paths], how="diagonal")


def _write(frame: pl.DataFrame, path: Path) -> None:
    """Write atomically: a crash cannot leave a half-written table."""
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    frame.write_parquet(temporary)
    os.replace(temporary, path)


def main() -> None:
    announcements = pl.read_parquet(ANNOUNCEMENTS) if ANNOUNCEMENTS.exists() else pl.DataFrame()
    table = combine(_statements(), announcements)
    # Addendum 2 (registered 2026-11-25): D7 dates replace the 100-day fallback; undated rows leave the table.
    if not table.is_empty():
        dated = (known_at_d7(table, announcements)
                 .rename({"known_at": "known_at_v1", "known_at_source": "known_at_source_v1"})
                 .rename({"known_at_d7": "known_at", "known_at_source_d7": "known_at_source"}))
        _write(dated.filter(pl.col("known_at").is_null()), EXCLUDED)
        table = dated.filter(pl.col("known_at").is_not_null())
    _write(table, OUT)

    rows = table.height
    companies = table["isin"].n_unique() if rows else 0
    from_egx = table.filter(pl.col("known_at_source").is_in(["egx_announcement", "egx_profit_match"])).height
    share = from_egx / rows if rows else 0.0
    true = table.filter(pl.col("egx_match")).height
    false = table.filter(pl.col("egx_match").not_()).height
    unknown = table.filter(pl.col("egx_match").is_null()).height

    print(f"Rows: {rows}, companies: {companies}")
    print(f"Known from an EGX announcement: {share:.1%}")
    print(f"EGX net profit check: {true} true, {false} false, {unknown} null")


if __name__ == "__main__":
    main()
