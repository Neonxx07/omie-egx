"""Run the pilots registered in docs/research/atlas/old_data_review_2026-11-14.md on held data.

    .venv/bin/python tools/omie_pilots.py

Reads only data on this laptop; makes no request. Writes a private JSON under
egx_data/research/ and prints the summary. The rules are the registered ones;
nothing here was tuned after seeing a result.
"""

from __future__ import annotations

import json
import sys
from datetime import date
from pathlib import Path
from typing import Any

import polars as pl

sys.path.insert(0, str(Path(__file__).resolve().parent))

from omie_value import quarantine_dates  # noqa: E402

from trader.cash_switch import (annualised, max_drawdown, run_switch, signal_fx, signal_realrate,  # noqa: E402
                                signal_reserves, signal_trend, to_usd, worst_window)
from trader.event_drift import Event, block_bootstrap_mean, event_returns, quintile_portfolios, surprise  # noqa: E402

ROOT = Path("egx_data")
P1_PERIODS = (("direction 2017-2020", 2017, 2020), ("validate 2021-2023", 2021, 2023), ("holdout 2024-", 2024, 2100))
P2_PERIODS = (("direction 1998-2010", "1998-01", "2010-12"), ("validate 2011-2018", "2011-01", "2018-12"),
              ("holdout 2019-2025", "2019-01", "2025-12"))


def p1() -> dict[str, Any]:
    prices = pl.read_parquet(ROOT / "gold" / "adjusted_prices" / "adjusted_prices.parquet").filter(pl.col("actions_checked"))
    closes: dict[str, dict[date, float]] = {}
    for r in prices.select("isin", "trade_date", "close").iter_rows():
        if r[2]:
            closes.setdefault(r[0], {})[r[1]] = float(r[2])
    forms = (pl.read_parquet(ROOT / "silver" / "statement_announcements" / "statement_announcements.parquet")
             .filter(pl.col("isin").is_in(list(closes)) & pl.col("period_end").is_not_null())
             .with_columns(pl.col("announced_at").str.slice(0, 10).str.to_date().alias("day"),
                           pl.col("period_end").str.to_date().alias("pe"),
                           (pl.col("scope") == "consolidated").alias("cons"))
             .filter(pl.col("pe") <= pl.col("day")))
    # One event per company and period: the first announcement; consolidated first on the same day.
    forms = forms.sort(["isin", "pe", "day", "cons"], descending=[False, False, False, True]).group_by(["isin", "pe"]).first()
    events, scores = [], {}
    for row in forms.iter_rows(named=True):
        s = surprise(row["net_profit"], row["comparative_net_profit"])
        if s is None:
            continue
        events.append(Event(row["isin"], row["day"], s))
        scores[(row["isin"], row["day"])] = s
    quarantine = quarantine_dates(ROOT)
    rows = [x for x in event_returns(closes, events)
            if not (quarantine.get(x.isin) and x.announced < quarantine[x.isin] <= x.exit)]
    sides = quintile_portfolios(rows, scores)
    out: dict[str, Any] = {"stocks": len(closes), "events": len(events), "usable": len(rows), "sides": {}}
    for side, picked in sides.items():
        per = {}
        for name, a, b in P1_PERIODS:
            sel = [x for x in picked if a <= x.announced.year <= b]
            by_month: dict[str, list[float]] = {}
            for x in sel:
                by_month.setdefault(x.entry.strftime("%Y-%m"), []).append(x.net_excess)
            if sel:
                m, lo, hi = block_bootstrap_mean(by_month)
                per[name] = {"n": len(sel), "mean_net_excess": m, "ci90": [lo, hi],
                             "share_positive": sum(x.net_excess > 0 for x in sel) / len(sel)}
            else:
                per[name] = {"n": 0}
        out["sides"][side] = per
    v = out["sides"]["top"]
    later = [v[p[0]].get("mean_net_excess") for p in P1_PERIODS[1:]]
    out["verdict"] = ("PROMOTE to full B3-1" if all(x is not None and x > 0 for x in later)
                      else "KILLED on the pilot (top fifth not positive in both later periods)")
    return out


def _macro(series: str) -> dict[str, float]:
    import duckdb

    with duckdb.connect("omie_egx.duckdb", read_only=True) as con:
        rows = con.execute("select effective_date, value from macro_observations where series_id = ?",
                           [series]).fetchall()
    return {d.strftime("%Y-%m"): float(v) for d, v in rows}


def _index_monthly(name: str) -> dict[str, float]:
    df = pl.read_parquet(sorted((ROOT / "silver" / "index_daily").glob("*.parquet"))[0])
    df = df.filter(pl.col("index_name") == name).sort("trade_date")
    return {r[0].strftime("%Y-%m"): float(r[1]) for r in
            df.group_by(pl.col("trade_date").dt.strftime("%Y-%m").alias("m")).agg(pl.col("trade_date").last(),
                                                                                 pl.col("close").last())
            .select("trade_date", "close").iter_rows()}


def _metrics(monthly: list[float], cash: list[float]) -> dict[str, Any]:
    return {"annual": annualised(monthly), "excess_vs_tbills": annualised(monthly) - annualised(cash),
            "worst_12m": worst_window(monthly), "max_drawdown": max_drawdown(monthly)}


def p2() -> dict[str, Any]:
    idx, tb = _index_monthly("CASE30"), _macro("EGY_TBILL_YIELD")
    res, cpi, fx = _macro("EGY_RESERVES_TOTAL_USD"), _macro("EGY_CPI_ALL_IX"), _macro("EGY_FX_EOP")
    signals = {"P2-trend": lambda m: signal_trend(idx, m), "P2-reserves": lambda m: signal_reserves(res, m),
               "P2-realrate": lambda m: signal_realrate(tb, cpi, m), "P2-fx": lambda m: signal_fx(fx, m)}
    out: dict[str, Any] = {}
    for sid, sig in signals.items():
        r = run_switch(idx, tb, sig, "1998-01", "2025-08")
        per, passes = {}, []
        for name, a, b in P2_PERIODS:
            k = [i for i, m in enumerate(r.months) if a <= m <= b]
            if len(k) < 12:
                continue
            sw, ix, ca = ([s[i] for i in k] for s in (r.monthly, r.always_index, r.always_cash))
            months = [r.months[i] for i in k]
            try:
                usd = {"switched": annualised(list(to_usd(sw, months, fx))),
                       "index": annualised(list(to_usd(ix, months, fx))),
                       "tbills": annualised(list(to_usd(ca, months, fx)))}
            except ValueError:
                usd = None
            s_m, i_m = _metrics(sw, ca), _metrics(ix, ca)
            per[name] = {"months": len(k), "months_in_cash": sum(r.in_cash[i] for i in k),
                         "switched": s_m, "always_index": i_m, "tbills_annual": annualised(ca), "usd": usd}
            if not name.startswith("direction"):
                better_worst = (s_m["worst_12m"] or -9) > (i_m["worst_12m"] or -9)
                keeps = s_m["excess_vs_tbills"] >= i_m["excess_vs_tbills"] - abs(i_m["excess_vs_tbills"]) / 3
                passes.append(better_worst and keeps)
        out[sid] = {"switches": r.switches, "periods": per,
                    "verdict": "PASS" if passes and all(passes) else "FAIL"}
    return out


def p3() -> list[dict[str, Any]]:
    fx, res, tb, cpi, idx = (_macro("EGY_FX_EOP"), _macro("EGY_RESERVES_TOTAL_USD"), _macro("EGY_TBILL_YIELD"),
                             _macro("EGY_CPI_ALL_IX"), _index_monthly("CASE30"))
    ms = sorted(fx)
    out = []
    for a, b in zip(ms, ms[1:]):
        if fx[b] / fx[a] - 1 > 0.10:
            y = f"{int(b[:4]) - 1}{b[4:]}"
            infl = (cpi[b] / cpi[y] - 1) * 100 if b in cpi and y in cpi else None
            out.append({"month": b, "fx_jump": fx[b] / fx[a] - 1,
                        "reserves_12m_before": res[b] / res[y] - 1 if b in res and y in res else None,
                        "tbill_minus_inflation": tb[a] - infl if a in tb and infl is not None else None,
                        "egx30_egp_12m_before": idx[a] / idx[y] - 1 if a in idx and y in idx else None})
    return out


def main() -> None:
    result = {"run": date.today().isoformat(), "P1": p1(), "P2": p2(), "P3": p3()}
    path = ROOT / "research" / f"pilots_{date.today().isoformat()}.json"
    path.write_text(json.dumps(result, indent=1, default=str), encoding="utf-8")
    print(json.dumps(result, indent=1, default=lambda x: round(x, 4) if isinstance(x, float) else str(x)))
    print("saved", path)


if __name__ == "__main__":
    main()
