"""D1: reconcile the EGX end-of-day table against the Mubasher daily history.

    .venv/bin/python tools/omie_eod_reconcile.py

Prints aggregate counts only (ADR 0046: no per-security series is published). For every
session both sources hold: securities traded per Mubasher but absent from market-watch
(a coverage hole), the reverse, and how closely closes and volumes agree. No network.
"""

from __future__ import annotations

import sys
from pathlib import Path

import polars as pl

ROOT = Path(__file__).resolve().parent.parent / "egx_data"


def share(flags: pl.Series) -> float:
    """The share of True values (0 for an empty series)."""
    return float(flags.cast(pl.Float64).sum()) / flags.len() if flags.len() else 0.0


def main() -> int:
    eod = pl.read_parquet(ROOT / "silver" / "eod_prices" / "eod_prices.parquet")
    mub = pl.read_parquet(ROOT / "silver" / "mubasher_daily" / "mubasher_daily.parquet",
                          columns=["isin", "ticker", "trade_date", "close", "volume"])
    sessions = sorted(set(eod["session"].to_list()) & set(mub["trade_date"].to_list()))
    print(f"sessions held by both: {len(sessions)} ({sessions[0]} to {sessions[-1]})")
    both_isins = set(mub["isin"].to_list())
    e = eod.filter(pl.col("session").is_in(sessions)).rename({"session": "trade_date"})
    m = mub.filter(pl.col("trade_date").is_in(sessions) & (pl.col("volume") > 0))

    hole = m.join(e, on=["isin", "trade_date"], how="anti")
    extra = e.join(m, on=["isin", "trade_date"], how="anti").filter(pl.col("isin").is_in(list(both_isins)))
    unknown = e.filter(~pl.col("isin").is_in(list(both_isins)))
    print(f"traded per Mubasher but absent from market-watch: {hole.height} "
          f"(of {m.height} Mubasher traded rows)")
    print(f"in market-watch, Mubasher has no traded row that day: {extra.height}; "
          f"securities Mubasher does not cover: {unknown['isin'].n_unique()}")

    j = e.join(m, on=["isin", "trade_date"], suffix="_m")
    ratio = (j["close"] / j["close_m"] - 1.0).abs()
    print(f"matched rows: {j.height}")
    for cut in (0.0001, 0.005, 0.02):
        print(f"  close within {cut:.2%}: {share(ratio <= cut):.2%}")
    big = j.filter((pl.col("close") / pl.col("close_m") - 1.0).abs() > 0.02)
    print(f"  close off by more than 2%: {big.height} rows in {big['isin'].n_unique()} securities, "
          f"on {big['trade_date'].n_unique()} sessions")
    vol = (j["volume"] / j["volume_m"] - 1.0).abs()
    print(f"  volume within 1%: {share(vol <= 0.01):.2%}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
