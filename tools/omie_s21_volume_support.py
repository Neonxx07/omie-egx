"""S21 v1: does a dip into the heaviest-traded zone below hold as support on EGX? (prereg 2026-12-06)

    .venv/bin/python tools/omie_s21_volume_support.py           # event counts only
    .venv/bin/python tools/omie_s21_volume_support.py --run     # the registered test, once

Rules: docs/research/atlas/s21_volume_support_prereg.md. Prices are S20's, outcome and pass
rule are S19's. No network. Events go to egx_data/research/s21/events_v1.parquet.
"""

from __future__ import annotations

import sys
from collections import Counter
from datetime import date
from pathlib import Path

import polars as pl

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT / "packages" / "trader" / "src"), str(ROOT / "tools")]

from omie_s19_buybacks import S, judge, outcomes  # noqa: E402
from omie_s20_fvg import prices  # noqa: E402
from trader.volume_profile import support_touches  # noqa: E402

HS = (5, 20)


def events(daily: pl.DataFrame) -> list[tuple[str, date]]:
    out: list[tuple[str, date]] = []
    for (isin,), g in daily.group_by("isin", maintain_order=True):
        found = support_touches(g["trade_date"].to_list(), g["high"].to_list(), g["low"].to_list(),
                                g["close"].to_list(), g["volume"].to_list(), g["turnover"].to_list(),
                                g["bad"].to_list())
        out += [(str(isin), day) for day, _ in found]
    return out


def main(argv: list[str]) -> int:
    vol = pl.read_parquet(S / "mubasher_daily" / "mubasher_daily.parquet", columns=["isin", "trade_date", "volume"])
    daily = prices().join(vol, on=["isin", "trade_date"], how="left").sort("isin", "trade_date")
    evs_in = events(daily)
    print(f"{len(evs_in)} support-touch events on {len({i for i, _ in evs_in})} stocks; "
          f"by year {sorted(Counter(d.year for _, d in evs_in).items())}")
    if "--run" not in argv:
        return 0
    evs, skipped = outcomes(daily, evs_in, hs=HS)
    out = ROOT / "egx_data" / "research" / "s21"
    out.mkdir(parents=True, exist_ok=True)
    pl.DataFrame(evs, infer_schema_length=None).write_parquet(out / "events_v1.parquet")
    print(f"events with an entry: {len(evs)}; skipped: {dict(skipped)}")
    verdict, lines = judge(evs, hs=HS)
    print("\n".join(lines))
    print(f"RESULT: {verdict}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
