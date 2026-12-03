"""D2: check every suspect one-day spike in the Mubasher history against EGX and TradingView.

    .venv/bin/python tools/omie_d2_prints.py            # fetch what is not cached, judge, write
    .venv/bin/python tools/omie_d2_prints.py --offline  # judge with cached bars only

Suspects: ``warehouse.prints.reversals`` on ``silver/mubasher_daily`` (audit A3). Evidence:
EGX's own closes (``stock_info_history``, market-watch end of day), then TradingView daily
bars (one request per stock, 1 s apart, 30 s deadline each; cached in
``egx_data/external/tv_bars_d2/``; stops after 5 failures in a row). Verdicts by the fixed
rules in ``warehouse.prints``. Writes ``egx_data/silver/price_checks/d2_prints_<date>.parquet``
(a new file per run, never overwritten). **No price is edited anywhere**: a correction is a
row in that file with its source and grade, for later registered versions to use or not.
"""

from __future__ import annotations

import argparse
import os
import sys
import time
from collections import Counter
from datetime import date
from pathlib import Path

import polars as pl

from egxdata.tradingview import TradingViewError, bars
from warehouse.prints import judge, reversals

ROOT = Path(__file__).resolve().parent.parent / "egx_data"
CACHE = ROOT / "external" / "tv_bars_d2"
RULES_VERSION = "d2-v2 (2026-11-22: every source by ratio; v1 compared EGX by level)"
N_BARS = 2000              # back to about 2018: the suspects start 2020-02
MAX_FAILURES_IN_A_ROW = 5


def tv_closes(ticker: str, *, offline: bool) -> dict[date, float] | None:
    path = CACHE / f"{ticker}.parquet"
    if not path.exists():
        if offline:
            return None
        frame = bars(ticker, n_bars=N_BARS)
        CACHE.mkdir(parents=True, exist_ok=True)
        frame.write_parquet(path)
    frame = pl.read_parquet(path)
    return {t.date() if hasattr(t, "date") else t: float(c)
            for t, c in frame.select("time", "close").iter_rows()}


def main() -> int:
    parser = argparse.ArgumentParser(description="D2: judge suspect one-day spikes.")
    parser.add_argument("--offline", action="store_true", help="use cached TradingView bars only")
    args = parser.parse_args()
    try:
        os.nice(10)
    except OSError:
        pass
    mub = pl.read_parquet(ROOT / "silver" / "mubasher_daily" / "mubasher_daily.parquet",
                          columns=["isin", "ticker", "trade_date", "close", "volume"])
    suspects = reversals(mub).sort("trade_date", "isin")
    info = pl.read_parquet(ROOT / "silver" / "stock_info_history" / "stock_info_history.parquet",
                           columns=["isin", "trade_date", "close"])
    egx = {(i, d): float(c) for i, d, c in info.iter_rows()}
    eod = pl.read_parquet(ROOT / "silver" / "eod_prices" / "eod_prices.parquet",
                          columns=["isin", "session", "close", "prev_close"])
    egx_prev: dict[tuple[str, date], float] = {}
    for i, d, c, pc in eod.iter_rows():
        if c:
            egx.setdefault((i, d), float(c))
        if pc:
            egx_prev[(i, d)] = float(pc)          # EGX's own close of the session before

    # EGX closes found by hand in another source that quotes EGX (e.g. ESTHMR), with both sessions.
    extra_path = ROOT / "reference" / "d2_extra_evidence.csv"
    if extra_path.exists():
        extra = pl.read_csv(extra_path, try_parse_dates=True)
        isin_of = dict(suspects.select("ticker", "isin").iter_rows())
        for r in extra.iter_rows(named=True):
            isin = isin_of.get(r["ticker"])
            if isin:
                egx[(isin, r["trade_date"])] = float(r["egx_close"])
                egx_prev[(isin, r["trade_date"])] = float(r["egx_before"])

    tickers = sorted(set(suspects["ticker"].drop_nulls().to_list()))
    series: dict[str, dict[date, float] | None] = {}
    failures, fetched = 0, 0
    for ticker in tickers:
        if failures >= MAX_FAILURES_IN_A_ROW:
            print(f"stopped fetching after {failures} failures in a row; the rest are judged without TradingView")
            break
        cached = (CACHE / f"{ticker}.parquet").exists()
        try:
            series[ticker] = tv_closes(ticker, offline=args.offline)
            failures = 0
        except TradingViewError as exc:
            series[ticker] = None
            failures += 1
            print(f"  {ticker}: no TradingView bars ({exc})")
        if not cached and not args.offline:
            fetched += 1
            time.sleep(1.0)

    rows = []
    for r in suspects.iter_rows(named=True):
        tv = series.get(str(r["ticker"]))
        key = (r["isin"], r["trade_date"])
        egx_before = egx_prev.get(key) or egx.get((r["isin"], r["before_date"]))
        v = judge(r["before"], r["close"], egx_before, egx.get(key),
                  tv.get(r["before_date"]) if tv else None, tv.get(r["trade_date"]) if tv else None)
        rows.append({**r, "egx_before": egx_before, "egx_close": egx.get(key),
                     "tv_before": tv.get(r["before_date"]) if tv else None,
                     "tv_close": tv.get(r["trade_date"]) if tv else None,
                     "verdict": v.verdict, "grade": v.grade, "corrected_close": v.corrected_close,
                     "source": v.source, "note": v.note, "rules_version": RULES_VERSION})
    out = pl.DataFrame(rows, infer_schema_length=None)
    # Independent support for a TradingView correction (context, not a rule): a move beyond
    # 20% (EGX's widest normal daily limit) or a day when ten or more stocks printed one.
    per_day = out.group_by("trade_date").len().rename({"len": "suspects_that_day"})
    out = out.join(per_day, on="trade_date").with_columns(
        pl.when(pl.col("verdict") != "corrected").then(None)
        .when((pl.col("close") / pl.col("before") - 1).abs() > 0.20).then(pl.lit("beyond the 20% daily limit"))
        .when(pl.col("suspects_that_day") >= 10).then(pl.lit("one of many on the same day"))
        .otherwise(pl.lit("TradingView only")).alias("corroboration"))
    folder = ROOT / "silver" / "price_checks"
    folder.mkdir(parents=True, exist_ok=True)
    path, n = folder / f"d2_prints_{date.today().isoformat()}.parquet", 2
    while path.exists():
        path, n = folder / f"d2_prints_{date.today().isoformat()}.v{n}.parquet", n + 1
    out.write_parquet(path)

    print(f"suspects {out.height} in {out['isin'].n_unique()} stocks; TradingView requests made {fetched}")
    for key, count in sorted(Counter(zip(out["verdict"], out["grade"].fill_null("-"))).items()):
        print(f"  {key[0]:10s} grade {key[1]}: {count}")
    print(f"  corrections by support: {dict(Counter(out['corroboration'].drop_nulls().to_list()))}")
    thin = out.filter(pl.col("volume") < 0.1 * pl.col("median_volume"))
    print(f"  traded under 10% of their usual volume that day: {thin.height}")
    cluster = out.filter(pl.col("trade_date") == date(2022, 1, 11))
    print(f"  2022-01-11 cluster: {dict(Counter(cluster['verdict'].to_list()))}")
    print(f"written {path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
