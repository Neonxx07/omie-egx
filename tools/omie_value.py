"""The undervaluation screen: EGX stocks ranked by earnings yield, with sector context and value-trap flags.

    .venv/bin/python tools/omie_value.py               # the 25 cheapest
    .venv/bin/python tools/omie_value.py --all         # every screened stock
    .venv/bin/python tools/omie_value.py --sector Banks

Reads EGX's own daily stock-info history (``trader.value``); makes no
request. A research list ranked by rule, not a recommendation.
"""

from __future__ import annotations

import argparse
from pathlib import Path

import polars as pl

from trader.value import MIN_VALUE_TRADED, ValueRow, value_screen

ROOT = Path("egx_data")


def quarantine_dates(root: Path, days: int = 120) -> dict[str, object]:
    path = root / "gold" / "corporate_action_quarantine" / "quarantine.parquet"
    if not path.exists():
        return {}
    q = pl.read_parquet(path).sort("session")
    recent = q.filter(pl.col("session") >= q["session"].max() - pl.duration(days=days)) if q.height else q
    return dict(recent.group_by("isin").agg(pl.col("session").max()).iter_rows())


def line(r: ValueRow, rank: int) -> str:
    sector = "" if r.sector_median_pe is None else f" (sector median {r.sector_median_pe:.1f})"
    dy = f", dividend yield {r.dividend_yield:.1f}%" if r.dividend_yield else ""
    flags = f"\n      ⚑ " + "\n      ⚑ ".join(r.flags) if r.flags else ""
    return (f"{rank:3d}. {r.ticker:6s} {r.sector[:28]:28s} P/E {r.pe:5.1f}{sector}, earnings yield "
            f"{r.earnings_yield:.1%}{dy}; trades ~EGP {r.median_value_traded / 1e6:,.1f}m/day{flags}")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--all", action="store_true")
    parser.add_argument("--sector", default=None)
    parser.add_argument("--min-value", type=float, default=MIN_VALUE_TRADED)
    args = parser.parse_args()
    rows = value_screen(ROOT, min_value_traded=args.min_value, quarantined_since=quarantine_dates(ROOT))  # type: ignore[arg-type]
    if args.sector:
        rows = [r for r in rows if args.sector.lower() in r.sector.lower()]
    shown = rows if args.all else rows[:25]
    print(f"Undervaluation screen — {len(rows)} liquid, profitable EGX stocks by earnings yield (1 / P/E), "
          f"EGX stock-info as of {max((r.trade_date for r in rows), default='-')}\n")
    for k, r in enumerate(shown, 1):
        print(line(r, k))
    print("\nEGX does not state the earnings period behind its P/E; P/E ignores debt, cash and growth. "
          "A research list ranked by rule, not a recommendation.")


if __name__ == "__main__":
    main()
