"""S22 v1: dividend capture on EGX: buy at the last close before the ex-date, sell at the ex-day close.

    .venv/bin/python tools/omie_s22_dividend_exday.py           # event counts only
    .venv/bin/python tools/omie_s22_dividend_exday.py --run     # the registered test, once

Rules: docs/research/atlas/s22_dividend_exday_prereg.md (roadmap Phase 1 "Dividend ex-day").
Prices are S19's (dividends after the 10% tax are in the close), outcome and pass rule are
S19's with one session held. No network. Events go to egx_data/research/s22/events_v1.parquet.
"""

from __future__ import annotations

import bisect
import sys
from collections import Counter
from datetime import date, timedelta
from pathlib import Path

import polars as pl

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT / "packages" / "trader" / "src"), str(ROOT / "tools")]

from omie_s19_buybacks import START, S, judge, outcomes, prices  # noqa: E402

HS = (1,)


def events(daily: pl.DataFrame) -> tuple[list[tuple[str, date]], Counter[str]]:
    """(isin, the day before the cum session) per used cash dividend whose notice came before the cum session.

    ``outcomes`` enters at the first session after the given day, so it enters at the cum close.
    """
    divs = (pl.read_parquet(sorted((S / "dividends").glob("dividends_*.parquet"))[-1])
            .filter((pl.col("kind") == "cash") & pl.col("use") & (pl.col("ex_session") >= START)))
    sessions = {str(i): g["trade_date"].to_list() for (i,), g in daily.group_by("isin")}
    out: list[tuple[str, date]] = []
    skipped: Counter[str] = Counter()
    for isin, ex, notice in divs.select("isin", "ex_session", "notice_day").iter_rows():
        d = sessions.get(isin, [])
        k = bisect.bisect_left(d, ex)                       # sessions before k are cum sessions
        if k == 0:
            skipped["no session before the ex-date"] += 1
        elif notice is None or notice >= d[k - 1]:
            skipped["notice not public before the cum session"] += 1
        else:
            out.append((isin, d[k - 1] - timedelta(days=1)))
    return sorted(set(out)), skipped


def main(argv: list[str]) -> int:
    daily = prices()
    evs_in, skipped_in = events(daily)
    print(f"{len(evs_in)} cash-dividend events on {len({i for i, _ in evs_in})} stocks; skipped {dict(skipped_in)}; "
          f"by year {sorted(Counter(d.year for _, d in evs_in).items())}")
    if "--run" not in argv:
        return 0
    evs, skipped = outcomes(daily, evs_in, hs=HS)
    out = ROOT / "egx_data" / "research" / "s22"
    out.mkdir(parents=True, exist_ok=True)
    pl.DataFrame(evs, infer_schema_length=None).write_parquet(out / "events_v1.parquet")
    print(f"events with an entry: {len(evs)}; skipped: {dict(skipped)}")
    verdict, lines = judge(evs, hs=HS)
    print("\n".join(lines))
    print(f"RESULT: {verdict}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
