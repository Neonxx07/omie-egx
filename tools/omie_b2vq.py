"""Run the B2-VQ variants once: value and quality on Mubasher statements against T-bills.

    .venv/bin/python tools/omie_b2vq.py --tbills PATH

Reads the combine table, Mubasher's daily history, the securities sectors, the
corporate-action quarantine and a monthly T-bill series (CSV ``month,return``,
``month`` = ``YYYY-MM``). Runs the four registered variants from 2019-01 to the last
full month, writes ``egx_data/research/b2vq_<date>.parquet`` and prints the period
means. It makes no network request, and it is run once by the planner, never in
tests.
"""

from __future__ import annotations

import argparse
import csv
import math
import os
from collections.abc import Iterable
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import polars as pl

from trader.value_quality import MIN_ELIGIBLE, VARIANTS, backtest, clean_market_cap, with_dividends

ROOT = Path("egx_data")
PERIODS: tuple[tuple[str, str, str], ...] = (
    ("2019-2021", "2019-01", "2021-12"),
    ("2022-2023", "2022-01", "2023-12"),
    ("2024-", "2024-01", "9999-12"),
)


def _monthly_tbills(path: Path) -> dict[str, float]:
    """The monthly T-bill return by ``YYYY-MM``, as given in the CSV."""
    series: dict[str, float] = {}
    with path.open(newline="", encoding="utf-8") as handle:
        for row in csv.DictReader(handle):
            month = (row.get("month") or "").strip()
            value = (row.get("return") or "").strip()
            if month and value:
                series[month] = float(value)
    return series


def _last_full_month(today: date) -> date:
    """The last month that has ended, as any day inside it."""
    return date(today.year, today.month, 1) - timedelta(days=1)


def _sectors(root: Path) -> dict[str, str]:
    frame = pl.read_parquet(root / "silver" / "securities" / "securities.parquet")
    return {str(isin): str(sector or "")
            for isin, sector in frame.select(["isin", "sector_en"]).iter_rows()}


def _quarantine(root: Path) -> dict[str, frozenset[date]]:
    path = root / "gold" / "corporate_action_quarantine" / "quarantine.parquet"
    days: dict[str, set[date]] = {}
    if path.exists():
        for isin, session in pl.read_parquet(path).select(["isin", "session"]).iter_rows():
            if session is not None:
                days.setdefault(str(isin), set()).add(session)
    steps = root / "silver" / "mubasher_steps" / "mubasher_steps.parquet"
    if steps.exists():
        added = 0
        for isin, session in pl.read_parquet(steps).filter(~pl.col("explained")).select(
                ["isin", "trade_date"]).iter_rows():
            days.setdefault(str(isin), set()).add(session)
            added += 1
        print(f"Quarantine: {added} unexplained Mubasher adjustment day(s) added (task 015).")
    return {isin: frozenset(values) for isin, values in days.items()}


def _write(frame: pl.DataFrame, path: Path) -> None:
    """Write atomically: a crash cannot leave a half-written table."""
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    frame.write_parquet(temporary)
    os.replace(temporary, path)


def _mean(values: Iterable[Any]) -> float:
    """A mean that ignores months without a measurement, rather than poisoning it."""
    clean = [float(value) for value in values
             if value is not None and math.isfinite(float(value))]
    return sum(clean) / len(clean) if clean else float("nan")


def _report(table: pl.DataFrame) -> None:
    for variant in VARIANTS:
        part = table.filter(pl.col("variant") == variant)
        for name, first, last in PERIODS:
            window = part.filter((pl.col("month") >= first) & (pl.col("month") <= last))
            rows = window.rows(named=True)
            if not rows:
                continue
            net = _mean(row["net"] for row in rows)
            excess = _mean(row["net"] - row["ew_universe"] for row in rows)
            rho = _mean(row["spearman"] for row in rows)
            spread = _mean(row["g5"] - row["g1"] for row in rows)
            cash = sum(1 for row in rows if row["n_eligible"] < MIN_ELIGIBLE)
            print(f"{variant:13s} {name:9s} {len(rows):3d} months  "
                  f"net {net:+.2%}/month  net-EW {excess:+.2%}  "
                  f"rho {rho:+.2f}  g5-g1 {spread:+.2%}  T-bills {cash}")


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Run the four B2-VQ variants once. No network request.")
    parser.add_argument("--tbills", type=Path, required=True,
                        help="CSV with columns month (YYYY-MM),return")
    parser.add_argument("--root", type=Path, default=ROOT)
    parser.add_argument("--total-return", action="store_true",
                        help="addendum 4: month returns include cash dividends (D5)")
    args = parser.parse_args()
    root: Path = args.root

    fund = pl.read_parquet(
        root / "silver" / "fundamentals_annual" / "fundamentals_annual.parquet")
    daily = clean_market_cap(pl.read_parquet(
        root / "silver" / "mubasher_daily" / "mubasher_daily.parquet"))  # addendum 3
    if args.total_return:
        daily = with_dividends(daily, pl.read_parquet(
            root / "silver" / "total_returns" / "total_return_daily.parquet"))
    tbills = _monthly_tbills(args.tbills)
    end = _last_full_month(date.today())

    frames = [
        backtest(fund, daily, _sectors(root), _quarantine(root), tbills,
                 start=date(2019, 1, 1), end=end, variant=variant)
        for variant in VARIANTS
    ]
    table = pl.concat(frames, how="vertical")
    out = root / "research" / f"b2vq{'_tr' if args.total_return else ''}_{date.today().isoformat()}.parquet"
    _write(table, out)

    print(f"B2-VQ from 2019-01 to {end:%Y-%m}: {table.height} month-variant rows -> {out}\n")
    _report(table)


if __name__ == "__main__":
    main()
