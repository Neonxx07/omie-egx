"""S17 v1: does unusual volume come before EGX results announcements? (prereg fixed 2026-11-28)

    .venv/bin/python tools/omie_s17_volume_news.py

Rules: docs/research/atlas/s17_volume_before_news_prereg.md. No network. Writes the events to
egx_data/research/s17/events_v1.parquet and prints the pass-rule table.
"""

from __future__ import annotations

import bisect
import random
import sys
from collections import defaultdict
from datetime import date
from pathlib import Path
from typing import Any

import polars as pl

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT / "packages" / "trader" / "src")]

from trader.case_count import round_trip_cost  # noqa: E402

S = ROOT / "egx_data" / "silver"
START, SPLIT = date(2020, 2, 1), date(2023, 1, 1)
WINDOW, MIN_TRADED, SPIKE_X, MIN_TURNOVER, GAP = 20, 15, 5.0, 100_000.0, 10
KS, HS, DRAWS, SEED = (1, 5), (5, 20), 2000, 17


def load() -> tuple[pl.DataFrame, dict[str, list[date]]]:
    daily = (pl.read_parquet(S / "mubasher_daily" / "mubasher_daily.parquet",
                             columns=["isin", "trade_date", "close", "high", "low", "volume", "turnover"])
             .filter(pl.col("trade_date") >= START).drop_nulls(["close"]).sort("isin", "trade_date"))
    bad = pl.read_parquet(sorted((S / "price_checks").glob("d2_prints_*.parquet"))[-1]) \
        .filter(pl.col("verdict") == "corrected").select("isin", "trade_date").with_columns(pl.lit(True).alias("bad"))
    daily = daily.join(bad, on=["isin", "trade_date"], how="left").with_columns(pl.col("bad").fill_null(False))
    ann = (pl.read_parquet(S / "statement_announcements" / "statement_announcements.parquet",
                           columns=["isin", "shape", "announced_at"])
           .filter((pl.col("shape") == "results") & pl.col("isin").is_not_null())
           .with_columns(pl.col("announced_at").str.slice(0, 10).str.to_date(strict=False).alias("day")).drop_nulls("day"))
    days: dict[str, list[date]] = defaultdict(list)
    for isin, day in ann.select("isin", "day").iter_rows():
        days[isin].append(day)
    return daily, days


def events(daily: pl.DataFrame, ann_days: dict[str, list[date]]) -> tuple[list[dict[str, Any]], dict[tuple[int, int], list[int]]]:
    """Spike events, and per (calendar month, k) the usual-chance counts [hits, days]."""
    out: list[dict[str, Any]] = []
    usual: dict[tuple[int, int], list[int]] = defaultdict(lambda: [0, 0])
    for (isin,), g in daily.group_by("isin", maintain_order=True):
        d, c, h, lo = g["trade_date"].to_list(), g["close"].to_list(), g["high"].to_list(), g["low"].to_list()
        v, tv, bad = g["volume"].to_list(), g["turnover"].to_list(), g["bad"].to_list()
        # Announcement -> the first session on or after its day.
        ann_idx = {bisect.bisect_left(d, a) for a in ann_days.get(isin, [])}
        last_spike = -10**9
        for i in range(WINDOW, len(d)):
            prev = [x or 0.0 for x in v[i - WINDOW:i]]
            if sum(1 for x in prev if x > 0) < MIN_TRADED:
                continue
            base = sorted(prev)[WINDOW // 2 - 1: WINDOW // 2 + 1]
            med = (base[0] + base[1]) / 2
            news = {k: any(i + j in ann_idx for j in range(1, k + 1)) for k in KS}
            same_day = i in ann_idx
            spike = (med > 0 and (v[i] or 0) >= SPIKE_X * med and (tv[i] or 0) >= MIN_TURNOVER
                     and c[i - 1] and not bad[i] and i - last_spike > GAP)
            if not spike:
                if not same_day:
                    for k in KS:
                        cell = usual[(d[i].month, k)]
                        cell[0] += news[k]
                        cell[1] += 1
                continue
            last_spike = i
            ret = c[i] / c[i - 1] - 1
            direction = (ret > 0) - (ret < 0)
            cost = round_trip_cost(h[max(0, i - WINDOW + 1):i + 1], lo[max(0, i - WINDOW + 1):i + 1])
            row: dict[str, Any] = {"isin": isin, "day": d[i], "volume_x": (v[i] or 0) / med, "day_return": ret,
                                   "direction": direction, "same_day_news": same_day, "cost": cost,
                                   **{f"news_{k}": news[k] for k in KS}}
            for hz in HS:
                for start, tag in ((i + 1, "next"), (i, "same")):
                    end = start + hz
                    row[f"net_{tag}_{hz}"] = (direction * (c[end] / c[start] - 1) - cost
                                              if end < len(c) and direction else None)
            out.append(row)
    return out, usual


def lift(evs: list[dict[str, Any]], usual: dict[tuple[int, int], list[int]], k: int) -> float | None:
    lead = [e for e in evs if not e["same_day_news"]]
    if not lead:
        return None
    observed = sum(e[f"news_{k}"] for e in lead) / len(lead)
    expected = sum(usual[(e["day"].month, k)][0] / max(usual[(e["day"].month, k)][1], 1) for e in lead) / len(lead)
    return observed / expected if expected else None


def mean(evs: list[dict[str, Any]], key: str, direction: int) -> float | None:
    xs = [e[key] for e in evs if e["direction"] == direction and e[key] is not None]
    return sum(xs) / len(xs) if xs else None


def boot(evs: list[dict[str, Any]], stat: Any) -> tuple[float | None, float | None]:
    months: dict[tuple[int, int], list[dict[str, Any]]] = defaultdict(list)
    for e in evs:
        months[(e["day"].year, e["day"].month)].append(e)
    keys, rng, vals = list(months), random.Random(SEED), []
    for _ in range(DRAWS):
        sample = [e for m in (rng.choice(keys) for _ in keys) for e in months[m]]
        x = stat(sample)
        if x is not None:
            vals.append(x)
    vals.sort()
    return (vals[int(0.025 * len(vals))], vals[int(0.975 * len(vals)) - 1]) if vals else (None, None)


def report(name: str, evs: list[dict[str, Any]], usual: dict[tuple[int, int], list[int]]) -> dict[str, Any]:
    res: dict[str, Any] = {"part": name, "events": len(evs)}
    for k in KS:
        res[f"lift_{k}"] = lift(evs, usual, k)
    res["lift_5_ci"] = boot(evs, lambda s: lift(s, usual, 5))
    for dname, dv in (("up", 1), ("down", -1)):
        for hz in HS:
            key = f"net_next_{hz}"
            res[f"{dname}_{hz}"] = mean(evs, key, dv)
            res[f"{dname}_{hz}_ci"] = boot(evs, lambda s, key=key, dv=dv: mean(s, key, dv))
            res[f"{dname}_{hz}_same"] = mean(evs, f"net_same_{hz}", dv)
    return res


def fmt(x: Any) -> str:
    if isinstance(x, tuple):
        return "[" + ", ".join(fmt(v) for v in x) + "]"
    return "-" if x is None else f"{x:.3f}"


def main() -> int:
    daily, ann_days = load()
    evs, usual = events(daily, ann_days)
    out = ROOT / "egx_data" / "research" / "s17"
    out.mkdir(parents=True, exist_ok=True)
    pl.DataFrame(evs, infer_schema_length=None).write_parquet(out / "events_v1.parquet")
    parts = [("all", evs), ("2020-02..2022-12", [e for e in evs if e["day"] < SPLIT]),
             ("2023-01..end", [e for e in evs if e["day"] >= SPLIT])]
    results = [report(n, e, usual) for n, e in parts]
    for r in results:
        print(f"\n== {r['part']}: {r['events']} spikes "
              f"({sum(1 for e in dict(parts)[r['part']] if e['same_day_news'])} on an announcement day, excluded from the lift)")
        print(f"   lift k=1 {fmt(r['lift_1'])}  k=5 {fmt(r['lift_5'])} CI {fmt(r['lift_5_ci'])}")
        for dname in ("up", "down"):
            for hz in HS:
                print(f"   {dname:4s} h={hz:2d}: net from t+1 {fmt(r[f'{dname}_{hz}'])} CI {fmt(r[f'{dname}_{hz}_ci'])}"
                      f"   (from t, not judged: {fmt(r[f'{dname}_{hz}_same'])})")

    def rule2(r: dict[str, Any], dname: str, hz: int) -> bool:
        lo = r[f"{dname}_{hz}_ci"][0]
        return r[f"{dname}_{hz}"] is not None and r[f"{dname}_{hz}"] > 0 and lo is not None and lo > 0

    def rule1(r: dict[str, Any]) -> bool:
        lo = r["lift_5_ci"][0]
        return r["lift_5"] is not None and r["lift_5"] >= 1.5 and lo is not None and lo > 1.0

    halves = results[1:]
    r1 = rule1(results[0]) and all(rule1(r) for r in halves)
    r2 = [(dn, hz) for dn in ("up", "down") for hz in HS if rule2(results[0], dn, hz) and all(rule2(r, dn, hz) for r in halves)]
    print(f"\nRULE 1 (news lift): {'PASS' if r1 else 'FAIL'}; RULE 2 (net outcome): {'PASS ' + str(r2) if r2 else 'FAIL'}")
    print(f"RESULT: {'PASS' if r1 and r2 else 'FAIL'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
