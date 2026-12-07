"""What a round trip on EGX costs, by order size and liquidity, in three scenarios (2026-12-07).

    .venv/bin/python tools/omie_cost_table.py

Fees: ``trader.costs.BROKER_2026_LAW153`` (broker, EGX, MCDR, FRA, stamp duty), both sides.
Spread: Corwin–Schultz full spread over each stock's last 20 sessions, median per liquidity
band; OMIE holds no quotes, so it is an estimate. Impact: addendum 2's 0.1 x sqrt(order /
median value traded), both sides. Scenarios: **optimistic** fees only (limit orders filled at
the mid, no impact); **realistic** fees + half the estimated spread + impact; **conservative**
fees + the full estimated spread + impact (what S19–S22 charged, at EGP 1,000). The realistic
half-spread is an assumption until real fills or quotes measure it. No network.
"""

from __future__ import annotations

import sys
from pathlib import Path
from statistics import median

import polars as pl

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "packages" / "trader" / "src"))

from trader.costs import BROKER_2026_LAW153, order_cost  # noqa: E402
from trader.value_quality import IMPACT_COEFFICIENT, corwin_schultz  # noqa: E402

SIZES = (1_000, 5_000, 10_000, 25_000, 50_000, 100_000)
BANDS = (("30 most traded", 0, 30), ("next 70", 30, 100), ("the rest", 100, 10_000))


def bands() -> list[tuple[str, int, float, float]]:
    """(band, stocks, median full spread, median daily value traded) over the last 60 sessions held."""
    d = (pl.read_parquet(ROOT / "egx_data" / "silver" / "mubasher_daily" / "mubasher_daily.parquet",
                         columns=["isin", "trade_date", "high", "low", "turnover"]).drop_nulls().sort("isin", "trade_date"))
    last = sorted(d["trade_date"].unique().to_list())[-60:]
    rows = []
    for (isin,), g in d.filter(pl.col("trade_date").is_in(last)).group_by("isin"):
        if g.height < 40:
            continue
        cs = corwin_schultz(g["high"].tail(20).to_list(), g["low"].tail(20).to_list())
        rows.append((float(median(g["turnover"].to_list())), 2 * (cs or 0.0)))
    rows.sort(reverse=True)
    return [(name, len(rows[a:b]), median(x[1] for x in rows[a:b]), median(x[0] for x in rows[a:b]))
            for name, a, b in BANDS if rows[a:b]]


def main() -> int:
    print("| liquidity band | stocks | est. spread | median traded/day | order EGP | fees | optimistic | realistic | conservative |")
    print("|---|---|---|---|---|---|---|---|---|")
    for name, n, spread, adv in bands():
        for size in SIZES:
            fees = 2 * order_cost(size, BROKER_2026_LAW153) / size
            impact = 2 * IMPACT_COEFFICIENT * (size / adv) ** 0.5
            print(f"| {name} | {n} | {spread:.2%} | EGP {adv / 1e6:,.1f}m | {size:,} | {fees:.2%} | {fees:.2%} | "
                  f"{fees + spread / 2 + impact:.2%} | {fees + spread + impact:.2%} |")
    return 0


if __name__ == "__main__":
    sys.exit(main())
