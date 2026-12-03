"""Check whether Mubasher's daily history is usable against our own EGX prices.

    omie-mubasher-check-daily

Mubasher back-adjusts old prices after bonus shares, so its close and ours
differ by a factor that steps on corporate-action dates. Comparing the two per
day says whether the history can stand beside our raw prices: how many days
agree, where the factor steps, and whether the implied share count is stable.
It makes no network request.
"""

from __future__ import annotations

import bisect
import os
import statistics
import sys
from collections.abc import Mapping, Sequence
from datetime import date
from pathlib import Path
from typing import Any

import polars as pl

MUBASHER_DAILY = Path("silver") / "mubasher_daily" / "mubasher_daily.parquet"
DAILY_PRICES = Path("silver") / "daily_prices" / "daily_prices.parquet"

#: Price agreement: within half a percent counts as the same close.
SAME_TOLERANCE = 0.005
#: A step: a relative change of more than one percent.
STEP_TOLERANCE = 0.01

OUTPUT_SCHEMA: dict[str, pl.DataType] = {
    "isin": pl.Utf8,
    "overlap_days": pl.Int64,
    "same_days": pl.Int64,
    "first_overlap": pl.Date,
    "last_overlap": pl.Date,
    "factor_steps": pl.Int64,
    "last_factor": pl.Float64,
    "implied_shares_steps": pl.Int64,
}


def _steps(values: list[float | None]) -> int:
    """Consecutive changes larger than the tolerance; a missing value skips a comparison."""
    steps = 0
    previous: float | None = None
    for value in values:
        if value is None:
            continue
        if previous is not None and previous != 0 and abs(value / previous - 1) > STEP_TOLERANCE:
            steps += 1
        previous = value
    return steps


def compare(mub: pl.DataFrame, raw: pl.DataFrame) -> pl.DataFrame:
    """One row per ISIN: how closely Mubasher's closes track our EGX closes.

    Only days both sides have a positive close are joined. ``factor`` is our
    close divided by Mubasher's, so it stays near 1 until a corporate action
    moves Mubasher's adjusted series away from our raw one.
    """
    if mub.height == 0 or raw.height == 0:
        return pl.DataFrame(schema=OUTPUT_SCHEMA)

    joined = (
        mub.select("isin", "trade_date", "close")
        .join(
            raw.select(
                "isin",
                "trade_date",
                pl.col("close").alias("raw_close"),
            ),
            on=["isin", "trade_date"],
            how="inner",
        )
        .filter((pl.col("close") > 0) & (pl.col("raw_close") > 0))
        .with_columns((pl.col("raw_close") / pl.col("close")).alias("factor"))
        .sort("isin", "trade_date")
    )

    out: list[dict[str, Any]] = []
    for isin in sorted(joined["isin"].unique().to_list()):
        part = joined.filter(pl.col("isin") == isin)
        factors = [float(value) for value in part["factor"].to_list()]
        days = [value for value in part["trade_date"].to_list() if isinstance(value, date)]
        implied = (
            mub.filter(pl.col("isin") == isin)
            .sort("trade_date")["implied_shares"]
            .to_list()
        )
        out.append(
            {
                "isin": isin,
                "overlap_days": len(factors),
                "same_days": sum(1 for factor in factors if abs(factor - 1) <= SAME_TOLERANCE),
                "first_overlap": days[0] if days else None,
                "last_overlap": days[-1] if days else None,
                "factor_steps": _steps(factors),
                "last_factor": factors[-1] if factors else None,
                "implied_shares_steps": _steps(
                    [None if value is None else float(value) for value in implied]
                ),
            }
        )
    return pl.DataFrame(out, schema=OUTPUT_SCHEMA)


STEP_THRESHOLD = 0.01
MATCH_SESSIONS = 3
STEPS = Path("silver") / "mubasher_steps" / "mubasher_steps.parquet"
CORPORATE_ACTIONS = Path("silver") / "corporate_actions" / "corporate_actions.parquet"
STOCK_INFO = Path("silver") / "stock_info_history" / "stock_info_history.parquet"
LISTED_SHARES_TOLERANCE = 0.005
STEP_SCHEMA: dict[str, pl.DataType] = {"isin": pl.Utf8, "trade_date": pl.Date, "ratio": pl.Float64}


def share_steps(mub: pl.DataFrame, threshold: float = STEP_THRESHOLD) -> pl.DataFrame:
    """Days where implied shares (real market value / adjusted close) jump: Mubasher's adjustment days."""
    rows: list[dict[str, Any]] = []
    ordered = mub.select("isin", "trade_date", "implied_shares").sort("isin", "trade_date")
    previous_isin: str | None = None
    previous: float | None = None
    for isin, day, value in ordered.iter_rows():
        if isin != previous_isin:
            previous_isin, previous = isin, None
        if value is None or value <= 0:
            continue
        current = float(value)
        if previous is not None and abs(current / previous - 1) > threshold:
            rows.append({"isin": isin, "trade_date": day, "ratio": current / previous})
        previous = current
    return pl.DataFrame(rows, schema=STEP_SCHEMA)


LASTING_THRESHOLD = 0.05
LASTING_SESSIONS = 10


def lasting_steps(mub: pl.DataFrame, threshold: float = LASTING_THRESHOLD,
                  sessions: int = LASTING_SESSIONS) -> pl.DataFrame:
    """Lasting changes in implied shares (addendum 3, 2026-11-16).

    Mubasher's market value has one-day glitches that reverse (2,717 sessions off by more
    than 5% from their 10-session median), so a step is a day-on-day change of at least
    ``threshold`` whose 10-session median after differs from the 10-session median before
    by at least ``threshold``. One step per cluster: a later flagged day within ``sessions``
    of the last kept one is the same event.
    """
    rows: list[dict[str, Any]] = []
    ordered = mub.select("isin", "trade_date", "implied_shares").sort("isin", "trade_date")
    for key, group in ordered.partition_by("isin", as_dict=True).items():
        isin = str(key[0])
        kept = [(d, float(v)) for d, v in group.select("trade_date", "implied_shares").iter_rows()
                if v is not None and v > 0]
        last: int | None = None
        for i in range(sessions, len(kept) - sessions + 1):
            before = statistics.median(v for _, v in kept[i - sessions:i])
            after = statistics.median(v for _, v in kept[i:i + sessions])
            jump = kept[i][1] / kept[i - 1][1] - 1
            if abs(jump) < threshold or abs(after / before - 1) < threshold:
                continue
            if last is not None and i - last < sessions:
                continue
            last = i
            rows.append({"isin": isin, "trade_date": kept[i][0], "ratio": after / before})
    return pl.DataFrame(rows, schema=STEP_SCHEMA)


def match_steps(steps: pl.DataFrame, actions: pl.DataFrame, sessions: Mapping[str, Sequence[date]],
                tolerance: int = MATCH_SESSIONS) -> pl.DataFrame:
    """Mark each step explained when a known action of the same stock is within ``tolerance`` sessions."""
    by_isin: dict[str, list[tuple[date, str]]] = {}
    for isin, ex_date, kind in actions.select("isin", "ex_date", "kind").iter_rows():
        if isin is not None and ex_date is not None:
            by_isin.setdefault(str(isin), []).append((ex_date, str(kind)))
    explained: list[bool] = []
    kinds: list[str | None] = []
    for isin, day in steps.select("isin", "trade_date").iter_rows():
        days = list(sessions.get(str(isin), ()))
        step_at = bisect.bisect_left(days, day)
        best: tuple[int, date, str] | None = None
        for ex_date, kind in by_isin.get(str(isin), []):
            at = bisect.bisect_left(days, ex_date)          # a non-session ex_date -> the next session
            gap = abs(at - step_at)
            if gap <= tolerance and (best is None or (gap, ex_date) < (best[0], best[1])):
                best = (gap, ex_date, kind)
        explained.append(best is not None)
        kinds.append(best[2] if best is not None else None)
    return steps.with_columns(pl.Series("explained", explained, dtype=pl.Boolean),
                              pl.Series("matched_kind", kinds, dtype=pl.Utf8))


def _listed_share_changes(path: Path) -> pl.DataFrame:
    rows: list[dict[str, Any]] = []
    if path.exists():
        info = pl.read_parquet(path).select("isin", "trade_date", "listed_shares").sort("isin", "trade_date")
        last: dict[str, float] = {}
        for isin, day, shares in info.iter_rows():
            if shares is None or shares <= 0:
                continue
            seen = last.get(isin)
            if seen is not None and abs(shares / seen - 1) > LISTED_SHARES_TOLERANCE:
                rows.append({"isin": isin, "ex_date": day, "kind": "listed_shares_change"})
            last[isin] = float(shares)
    return pl.DataFrame(rows, schema={"isin": pl.Utf8, "ex_date": pl.Date, "kind": pl.Utf8})


def steps_main(root: Path) -> None:
    mub_path = root / MUBASHER_DAILY
    if not mub_path.exists():
        print(f"No table at {mub_path}; load the daily history first.")
        return
    mub = pl.read_parquet(mub_path).select("isin", "trade_date", "implied_shares")
    actions = [_listed_share_changes(root / STOCK_INFO)]
    if (root / CORPORATE_ACTIONS).exists():
        actions.append(pl.read_parquet(root / CORPORATE_ACTIONS).select(
            "isin", "ex_date", pl.col("kind").cast(pl.Utf8)))
    sessions = {str(k[0]): sorted(g["trade_date"].to_list())
                for k, g in mub.partition_by("isin", as_dict=True).items()}
    table = match_steps(lasting_steps(mub), pl.concat(actions), sessions)
    out = root / STEPS
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_name(out.name + ".tmp")
    table.write_parquet(tmp)
    os.replace(tmp, out)
    unexplained = table.filter(~pl.col("explained"))
    print(f"{len(sessions)} stock(s) checked; {table.height} step(s); "
          f"{table.height - unexplained.height} explained, {unexplained.height} unexplained "
          f"in {unexplained['isin'].n_unique()} stock(s).")
    with pl.Config(tbl_rows=-1):
        print(table.filter(pl.col("explained")).group_by("matched_kind").len().sort("len", descending=True))
    dividends = table.filter(pl.col("matched_kind") == "cash_dividend").height
    print(f"Explained by a cash dividend: {dividends} (non-zero means Mubasher adjusts for dividends).")
    print(f"Wrote {out}")


def main() -> None:
    root = Path("egx_data")
    if "--steps" in sys.argv[1:]:
        steps_main(root)
        return
    mub_path = root / MUBASHER_DAILY
    raw_path = root / DAILY_PRICES
    for path in (mub_path, raw_path):
        if not path.exists():
            print(f"No table at {path}; load the daily history first.")
            return

    mub = pl.read_parquet(mub_path).select("isin", "trade_date", "close", "implied_shares")
    raw = pl.read_parquet(raw_path).select("isin", "trade_date", "close")
    table = compare(mub, raw)

    with pl.Config(tbl_rows=-1, tbl_width_chars=200):
        print(table)
    if table.height:
        print(
            f"{table.height} ISIN(s); {table['overlap_days'].sum()} overlapping day(s), "
            f"{table['same_days'].sum()} the same, "
            f"{table['factor_steps'].sum()} factor step(s), "
            f"{table['implied_shares_steps'].sum()} implied-share step(s)."
        )
    else:
        print("No overlapping day with both closes.")


if __name__ == "__main__":
    main()
