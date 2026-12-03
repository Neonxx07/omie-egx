"""Count the registered card cases once (C3), from the C2 situation table.

    .venv/bin/python tools/omie_cards_count.py [--root egx_data] [--final]

Reads the fundamentals and Mubasher daily parquet under ``--root``, computes the registered
situations (C2), then the case table and the per-type verdicts (C3). Writes
``research/cards_count_<date>.parquet`` and ``research/cards_verdict_<date>.md`` and prints
the verdict table. It makes no network request, and it is run once by the planner, never
in tests. ``--final`` adds the final period; it is run once, later.
"""

from __future__ import annotations

import argparse
import os
import sys
from datetime import date
from pathlib import Path

import polars as pl

sys.path.insert(0, str(Path(__file__).resolve().parent))

from omie_b2vq import _quarantine, _sectors  # noqa: E402

from trader.case_count import count_table, verdicts  # noqa: E402
from trader.situations import situations  # noqa: E402
from trader.value_quality import clean_market_cap  # noqa: E402

ROOT = Path("egx_data")
LEDGER = "Ledger rows: 26 (batch cards_v1)"

COLUMNS = ("type", "expects", "window", "status", "qualifies", "passes",
           "build_chance", "build_usual", "check_chance", "check_usual", "check_lo90", "shown")
PERCENT = {"build_chance", "build_usual", "check_chance", "check_usual", "check_lo90", "shown"}


def _write(frame: pl.DataFrame, path: Path) -> None:
    """Write atomically: a crash cannot leave a half-written table."""
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    frame.write_parquet(temporary)
    os.replace(temporary, path)


def _cell(name: str, value: object) -> str:
    if value is None:
        return "n/a"
    if isinstance(value, bool):
        return "yes" if value else "no"
    if name in PERCENT:
        return f"{float(value):.0%}"
    return str(value)


def _markdown(verdict: pl.DataFrame) -> str:
    lines = ["# Card verdicts", "",
             "| " + " | ".join(COLUMNS) + " |",
             "|" + "---|" * len(COLUMNS)]
    for row in verdict.rows(named=True):
        lines.append("| " + " | ".join(_cell(name, row[name]) for name in COLUMNS) + " |")
    lines += ["", LEDGER]
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Count the registered card cases once. No network request.")
    parser.add_argument("--root", type=Path, default=ROOT)
    parser.add_argument("--final", action="store_true",
                        help="also count the final period (2025 onward)")
    args = parser.parse_args()
    root: Path = args.root

    fund = pl.read_parquet(
        root / "silver" / "fundamentals_annual" / "fundamentals_annual.parquet")
    daily = clean_market_cap(pl.read_parquet(
        root / "silver" / "mubasher_daily" / "mubasher_daily.parquet"))  # addendum 3
    frame = situations(fund, daily, _sectors(root), _quarantine(root))
    table = count_table(frame, daily, include_final=args.final)
    verdict = verdicts(table)

    today = date.today().isoformat()
    table_path = root / "research" / f"cards_count_{today}.parquet"
    verdict_path = root / "research" / f"cards_verdict_{today}.md"
    _write(table, table_path)
    text = _markdown(verdict)
    verdict_path.parent.mkdir(parents=True, exist_ok=True)
    verdict_path.write_text(text, encoding="utf-8")

    print(text)
    print(f"\nWrote {table_path} and {verdict_path}")


if __name__ == "__main__":
    main()
