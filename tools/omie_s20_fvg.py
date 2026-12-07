"""S20 v1: do bullish fair value gaps keep rising on EGX? (prereg 2026-12-06)

    .venv/bin/python tools/omie_s20_fvg.py           # event counts only
    .venv/bin/python tools/omie_s20_fvg.py --run     # the registered test, once

Rules: docs/research/atlas/s20_fvg_prereg.md. Outcome and pass rule are S19's. No network.
Events go to egx_data/research/s20/events_v1.parquet.
"""

from __future__ import annotations

import sys
from collections import Counter
from datetime import date
from pathlib import Path

import polars as pl

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT / "packages" / "trader" / "src"), str(ROOT / "tools")]

from omie_s19_buybacks import S, START, judge, outcomes  # noqa: E402
from trader.fvg import bullish_fvgs  # noqa: E402
from trader.value_quality import with_dividends  # noqa: E402

HS = (5, 20)


def prices() -> pl.DataFrame:
    """S19's prices plus turnover: Mubasher from 2019, dividends after tax, D2 bad prints."""
    daily = (pl.read_parquet(S / "mubasher_daily" / "mubasher_daily.parquet",
                             columns=["isin", "trade_date", "close", "high", "low", "turnover"])
             .filter(pl.col("trade_date") >= START).drop_nulls(["close"]))
    daily = with_dividends(daily, pl.read_parquet(S / "total_returns" / "total_return_daily.parquet",
                                                  columns=["isin", "trade_date", "close", "dividend"]))
    bad = (pl.read_parquet(sorted((S / "price_checks").glob("d2_prints_*.parquet"))[-1])
           .filter(pl.col("verdict").is_in(["corrected", "unresolved"]))
           .select("isin", "trade_date").unique().with_columns(pl.lit(True).alias("bad")))
    return (daily.join(bad, on=["isin", "trade_date"], how="left")
            .with_columns(pl.col("bad").fill_null(False)).sort("isin", "trade_date"))


def events(daily: pl.DataFrame) -> list[tuple[str, date]]:
    out: list[tuple[str, date]] = []
    for (isin,), g in daily.group_by("isin", maintain_order=True):
        found = bullish_fvgs(g["trade_date"].to_list(), g["high"].to_list(), g["low"].to_list(),
                             g["close"].to_list(), g["turnover"].to_list(), g["bad"].to_list())
        out += [(str(isin), day) for day, _ in found]
    return out


def main(argv: list[str]) -> int:
    daily = prices()
    evs_in = events(daily)
    print(f"{len(evs_in)} bullish FVG events on {len({i for i, _ in evs_in})} stocks; "
          f"by year {sorted(Counter(d.year for _, d in evs_in).items())}")
    if "--run" not in argv:
        return 0
    evs, skipped = outcomes(daily, evs_in, hs=HS)
    out = ROOT / "egx_data" / "research" / "s20"
    out.mkdir(parents=True, exist_ok=True)
    pl.DataFrame(evs, infer_schema_length=None).write_parquet(out / "events_v1.parquet")
    print(f"events with an entry: {len(evs)}; skipped: {dict(skipped)}")
    verdict, lines = judge(evs, hs=HS)
    print("\n".join(lines))
    print(f"RESULT: {verdict}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
