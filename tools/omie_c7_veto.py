"""C7 v1: B2-VQ with and without the F5 veto (prereg c7_f5_veto_prereg.md, fixed 2026-11-28).

    .venv/bin/python tools/omie_c7_veto.py

No network. One run, as registered. Prints the pass-rule table.
"""

from __future__ import annotations

import os
import random
import sys
from collections import defaultdict
from datetime import date
from pathlib import Path

import polars as pl

sys.path.insert(0, str(Path(__file__).resolve().parent))

from omie_b2vq import PERIODS, _last_full_month, _monthly_tbills, _quarantine, _sectors  # noqa: E402
from trader.situations import situations  # noqa: E402
from trader.value_quality import backtest, clean_market_cap  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent / "egx_data"
WINDOW, MIN_VETOES, DRAWS, SEED = 20, 20, 2000, 7


def veto_by_month(frame: pl.DataFrame, sessions: list[date]) -> dict[str, frozenset[str]]:
    """Month -> stocks in F5 on any of the 20 market sessions up to its last session."""
    f5: dict[date, set[str]] = defaultdict(set)
    for isin, day in frame.filter(pl.col("types").list.contains("F5")).select("isin", "trade_date").iter_rows():
        f5[day].add(str(isin))
    last: dict[str, int] = {}
    for i, day in enumerate(sessions):
        last[f"{day:%Y-%m}"] = i
    return {m: frozenset().union(*(f5.get(d, set()) for d in sessions[max(0, i - WINDOW + 1):i + 1]))
            for m, i in last.items()}


def vetoed_buys(base: pl.DataFrame, veto: dict[str, frozenset[str]]) -> int:
    """New buys of the plain portfolio that the veto would have blocked."""
    count, held = 0, set[str]()
    for month, names in base.select("month", "held").iter_rows():
        now = set(filter(None, (names or "").split(",")))
        count += len((now - held) & veto.get(month, frozenset()))
        held = now
    return count


def lower_bound(diff: dict[str, float]) -> float:
    rng, months = random.Random(SEED), list(diff)
    means = sorted(sum(diff[rng.choice(months)] for _ in months) / len(months) for _ in range(DRAWS))
    return means[int(0.10 * DRAWS)]


def main() -> int:
    try:
        os.nice(10)
    except OSError:
        pass
    fund = pl.read_parquet(ROOT / "silver" / "fundamentals_annual" / "fundamentals_annual.parquet")
    daily = clean_market_cap(pl.read_parquet(ROOT / "silver" / "mubasher_daily" / "mubasher_daily.parquet"))
    sectors, quarantine = _sectors(ROOT), _quarantine(ROOT)
    tbills = _monthly_tbills(ROOT / "reference" / "tbill_monthly.csv")
    end = _last_full_month(date.today())
    frame = situations(fund, daily, sectors, quarantine)
    veto = veto_by_month(frame, sorted(set(daily["trade_date"].to_list())))

    args = (fund, daily, sectors, quarantine, tbills)
    base = backtest(*args, start=date(2019, 1, 1), end=end, variant="B2-VQ")
    vetoed = backtest(*args, start=date(2019, 1, 1), end=end, variant="B2-VQ", veto=veto)
    both = base.select("month", pl.col("net").alias("base")).join(
        vetoed.select("month", pl.col("net").alias("veto")), on="month")
    diff = dict(both.select("month", (pl.col("veto") - pl.col("base"))).iter_rows())
    out = ROOT / "research" / "c7"
    out.mkdir(parents=True, exist_ok=True)
    both.write_parquet(out / "veto_v1.parquet")

    n = vetoed_buys(base, veto)
    print(f"Vetoed buys 2019-01..{end:%Y-%m}: {n} (need {MIN_VETOES})")
    means = {}
    for name, first, last in PERIODS:
        part = [v for m, v in diff.items() if first <= m <= last]
        means[name] = sum(part) / len(part) if part else float("nan")
        changed = sum(1 for v in part if abs(v) > 1e-12)
        print(f"  {name:9s} {len(part):3d} months, {changed:2d} changed: veto - plain {means[name]:+.3%}/month")
    later = {m: v for m, v in diff.items() if m >= PERIODS[1][1]}
    lo = lower_bound(later)
    print(f"  validation+holdout: mean {sum(later.values()) / len(later):+.3%}/month, 90% lower bound {lo:+.3%}")
    rule1 = n >= MIN_VETOES
    rule2 = means[PERIODS[1][0]] > 0 and means[PERIODS[2][0]] > 0
    rule3 = lo > 0
    verdict = "INCONCLUSIVE" if not rule1 else "PASS" if rule2 and rule3 else "FAIL"
    print(f"RULE 1 (>= {MIN_VETOES} vetoes): {rule1}; RULE 2 (both later periods > 0): {rule2}; "
          f"RULE 3 (lower bound > 0): {rule3}\nRESULT: {verdict}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
