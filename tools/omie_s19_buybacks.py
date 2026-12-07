"""S19 v1: do EGX stocks beat the market after a buyback program starts? (prereg 2026-12-05)

    .venv/bin/python tools/omie_s19_buybacks.py          # build silver/buybacks/buyback_notices.parquet
    .venv/bin/python tools/omie_s19_buybacks.py --run    # and the registered test, once

Rules: docs/research/atlas/s19_buybacks_prereg.md. No network. Events go to
egx_data/research/s19/events_v1.parquet.
"""

from __future__ import annotations

import bisect
import json
import sys
from collections import Counter
from datetime import date
from pathlib import Path
from typing import Any

import polars as pl

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT / "packages" / "trader" / "src"), str(ROOT / "tools")]

from omie_s17_volume_news import boot  # noqa: E402  (month-clustered, 2000 draws, seed 17)
from trader.buybacks import isins, kind, program_starts  # noqa: E402
from trader.case_count import round_trip_cost  # noqa: E402
from trader.value_quality import with_dividends  # noqa: E402

RAW = ROOT / "egx_data" / "raw" / "bff" / "egx"
S = ROOT / "egx_data" / "silver"
START, SPLIT = date(2019, 1, 1), date(2023, 1, 1)
HS, COST_WINDOW, MIN_EVENTS, MIN_HALF = (20, 60), 20, 40, 15


def notices() -> pl.DataFrame:
    """Every section 7 notice once (by code), one row per ISIN it names, classified."""
    raw: dict[str, dict[str, Any]] = {}
    for pattern in ("news-search-history/sec7/*_p*.json", "listing-archive/sec7/*_p*.json"):
        for f in sorted(RAW.glob(pattern)):
            for r in json.loads(f.read_text(encoding="utf-8"))["data"]:
                raw[r["code"]] = r
    rows = []
    for r in raw.values():
        k = kind(r["heading"], r.get("headingArabic") or "", r.get("content"), r.get("contentArabic"))
        foreign = "kuwait" in (r.get("content") or "").lower()
        named: list[str | None] = [*isins(r.get("isin"), r.get("content"))]
        for isin in named or [None]:
            rows.append({"code": str(r["code"]), "published": r["dateStamp"],
                         "day": date.fromisoformat(r["dateStamp"][:10]), "isin": isin, "kind": k,
                         "foreign_venue": foreign, "heading": r["heading"]})
    return pl.DataFrame(rows, schema={"code": pl.String, "published": pl.String, "day": pl.Date,
                                      "isin": pl.String, "kind": pl.String, "foreign_venue": pl.Boolean,
                                      "heading": pl.String})


def starts(table: pl.DataFrame) -> list[tuple[str, date]]:
    buys = table.filter((pl.col("kind") == "buy") & ~pl.col("foreign_venue") & pl.col("isin").is_not_null())
    return program_starts(buys.select("isin", "day").iter_rows())


def prices() -> pl.DataFrame:
    """Mubasher closes from 2019 with dividends after tax, and the D2 bad-print flag."""
    daily = (pl.read_parquet(S / "mubasher_daily" / "mubasher_daily.parquet",
                             columns=["isin", "trade_date", "close", "high", "low"])
             .filter(pl.col("trade_date") >= START).drop_nulls(["close"]))
    daily = with_dividends(daily, pl.read_parquet(S / "total_returns" / "total_return_daily.parquet",
                                                  columns=["isin", "trade_date", "close", "dividend"]))
    bad = (pl.read_parquet(sorted((S / "price_checks").glob("d2_prints_*.parquet"))[-1])
           .filter(pl.col("verdict").is_in(["corrected", "unresolved"]))
           .select("isin", "trade_date").unique().with_columns(pl.lit(True).alias("bad")))
    return (daily.join(bad, on=["isin", "trade_date"], how="left")
            .with_columns(pl.col("bad").fill_null(False)).sort("isin", "trade_date"))


def outcomes(daily: pl.DataFrame, events: list[tuple[str, date]],
             hs: tuple[int, ...] = HS) -> tuple[list[dict[str, Any]], Counter[str]]:
    """Net outcome per program start (prereg §Event); skipped starts counted by reason."""
    series: dict[str, tuple[list[date], list[float], list[float], list[float], list[bool]]] = {}
    close_on: dict[date, dict[str, float]] = {}
    for (isin,), g in daily.group_by("isin", maintain_order=True):
        d, c = g["trade_date"].to_list(), g["close"].to_list()
        series[str(isin)] = (d, c, g["high"].to_list(), g["low"].to_list(), g["bad"].to_list())
        for day, close, bad in zip(d, c, g["bad"].to_list(), strict=True):
            if not bad:
                close_on.setdefault(day, {})[str(isin)] = close
    out: list[dict[str, Any]] = []
    skipped: Counter[str] = Counter()
    for isin, day in events:
        if day < START:
            continue
        if isin not in series:
            skipped["no prices"] += 1
            continue
        d, c, h, lo, bad = series[isin]
        e0 = bisect.bisect_right(d, day)                   # first session strictly after publication
        if e0 < COST_WINDOW or e0 >= len(d):
            skipped["fewer than 20 sessions before entry" if e0 < COST_WINDOW else "exit beyond the data"] += 1
            continue
        row: dict[str, Any] = {"isin": isin, "day": day, "entry": d[e0],
                               "cost": round_trip_cost(h[e0 - COST_WINDOW + 1:e0 + 1], lo[e0 - COST_WINDOW + 1:e0 + 1])}
        for hz in hs:
            e1 = e0 + hz
            row[f"net_{hz}"] = None
            if e1 >= len(d):
                skipped[f"h={hz}: exit beyond the data"] += 1
                continue
            if bad[e0] or bad[e1]:
                skipped[f"h={hz}: bad print at entry or exit"] += 1
                continue
            m0, m1 = close_on.get(d[e0], {}), close_on.get(d[e1], {})
            peers = [m1[k] / m0[k] - 1 for k in m0.keys() & m1.keys() if k != isin]
            if not peers:
                skipped[f"h={hz}: no other stock on both dates"] += 1
                continue
            row[f"net_{hz}"] = c[e1] / c[e0] - 1 - sum(peers) / len(peers) - row["cost"]
        out.append(row)
    return out, skipped


def judge(evs: list[dict[str, Any]], hs: tuple[int, ...] = HS) -> tuple[str, list[str]]:
    """The prereg pass rule; returns the verdict and the printed table lines."""
    parts = [("all", evs), ("before 2023", [e for e in evs if e["day"] < SPLIT]),
             ("2023 on", [e for e in evs if e["day"] >= SPLIT])]
    lines, passed, enough = [], [], []
    for hz in hs:
        key = f"net_{hz}"
        ok, counts = True, []
        for name, part in parts:
            xs = [e[key] for e in part if e[key] is not None]
            m = sum(xs) / len(xs) if xs else None
            lo, hi = boot([e for e in part if e[key] is not None],
                          lambda s, key=key: (sum(e[key] for e in s) / len(s)) if s else None)
            counts.append(len(xs))
            ok = ok and m is not None and m > 0 and lo is not None and lo > 0
            lines.append(f"h={hz:2d} {name:12s} n={len(xs):3d}  mean net {_pct(m)}  95% [{_pct(lo)}, {_pct(hi)}]")
        if ok:
            passed.append(hz)
        if counts[0] >= MIN_EVENTS and min(counts[1:]) >= MIN_HALF:
            enough.append(hz)
    if any(hz in enough for hz in passed):
        return "PASS", lines
    return ("FAIL" if enough else "INCONCLUSIVE"), lines


def _pct(x: float | None) -> str:
    return "    -  " if x is None else f"{x:+.2%}"


def main(argv: list[str]) -> int:
    table = notices()
    (S / "buybacks").mkdir(parents=True, exist_ok=True)
    table.write_parquet(S / "buybacks" / "buyback_notices.parquet")
    print(f"{table['code'].n_unique()} section 7 notices: {dict(Counter(table['kind'].to_list()))}")
    events = starts(table)
    print(f"{len(events)} buyback program starts, {sum(1 for _, d in events if d >= START)} from {START}")
    if "--run" not in argv:
        return 0
    evs, skipped = outcomes(prices(), events)
    out = ROOT / "egx_data" / "research" / "s19"
    out.mkdir(parents=True, exist_ok=True)
    pl.DataFrame(evs, infer_schema_length=None).write_parquet(out / "events_v1.parquet")
    print(f"events with an entry: {len(evs)}; skipped: {dict(skipped)}")
    verdict, lines = judge(evs)
    print("\n".join(lines))
    print(f"RESULT: {verdict}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
