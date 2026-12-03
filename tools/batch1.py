"""Atlas Batch 1 — the nine pre-registered hypotheses, exploratory pilot.

    .venv/bin/python tools/batch1.py

Rules: ``docs/research/atlas/batch1_prereg.md`` and ``protocol.md``, fixed
before this file was written. The run freezes its configuration (git
commit, a SHA-256 of every input file, row counts) into its output.

**Pilot only** (owner instruction 2026-10-30): no hypothesis can become
Proven from this run. The confirmatory run repeats it unchanged at about
150 stocks.

Reads only OMIE's private warehouse, plus the private JKP Egypt factors for
the data-validation check. No EGX request, no ESTHMR data. Writes
``egx_data/research/batch1_pilot.json`` (private) and prints aggregates only.
"""

from __future__ import annotations

import bisect
import hashlib
import json
import math
import subprocess
import warnings
from collections.abc import Callable
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import numpy as np
import polars as pl
from arch.bootstrap import SPA, StepM
from arch.univariate import arch_model
from scipy import stats

from market_drivers import COST, GRID_START, OUT, PERIODS, ROOT, STORE, _log_returns, _macro, _period_of, _rolling
from trader.data import INPUTS, load_market
from trader.discovery import Aligned, align, cluster_bootstrap, forward_excess, sample_firings
from trader.eye import _index_series
from trader.signals import FDR, benjamini_hochberg

warnings.filterwarnings("ignore", category=RuntimeWarning)

JKP = ROOT / "external" / "jkp" / "egy_all_factors_monthly_vw_cap.csv"
LEDGER_PRIOR = 48 + 4 + 19          # market-driver signals, robustness variants and timing tests already run
LIMIT_PROXY = 0.095                 # |daily return| at or above: a limit-sized day (regime table unverified)
MONTH = 21                          # sessions in a holding month
#: Ramadan first days (Egypt may differ by a day; tabular dates from public calendars).
RAMADAN_START = [date(2005, 10, 5), date(2006, 9, 24), date(2007, 9, 13), date(2008, 9, 1), date(2009, 8, 22),
                 date(2010, 8, 11), date(2011, 8, 1), date(2012, 7, 20), date(2013, 7, 9), date(2014, 6, 28),
                 date(2015, 6, 18), date(2016, 6, 6), date(2017, 5, 27), date(2018, 5, 16), date(2019, 5, 6),
                 date(2020, 4, 24), date(2021, 4, 13), date(2022, 4, 2), date(2023, 3, 23), date(2024, 3, 11),
                 date(2025, 3, 1), date(2026, 2, 18)]


# ---------------------------------------------------------------- frozen configuration

def _freeze() -> dict[str, Any]:
    files = sorted([*ROOT.glob("gold/adjusted_prices/*.parquet"), *ROOT.glob("gold/corporate_action_quarantine/*.parquet"),
                    *ROOT.glob("silver/index_daily/*.parquet"), *ROOT.glob("silver/securities/*.parquet"),
                    *ROOT.glob("silver/corporate_actions/*.parquet"), JKP, STORE])
    digest = {str(f): hashlib.sha256(f.read_bytes()).hexdigest()[:16] for f in files if f.exists()}
    commit = subprocess.run(["git", "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
    dirty = subprocess.run(["git", "status", "--porcelain", "tools/batch1.py"], capture_output=True, text=True).stdout
    return {"git_commit": commit, "runner_uncommitted": bool(dirty.strip()), "inputs_sha256_16": digest,
            "run_date": str(date.today()), "cost_round_trip": COST, "periods": {k: [str(a), str(b)] for k, (a, b)
                                                                                  in PERIODS.items()}}


# ---------------------------------------------------------------- shared helpers

def _verdict(disc: float, val: float, test: float, q_test: float, q_val: float, n_ok: bool) -> str:
    if not n_ok:
        return "insufficient evidence"
    sign = np.sign(disc)
    if sign == 0 or np.sign(val) != sign or np.sign(test) != sign:
        return "rejected (did not repeat)"
    if q_test <= FDR and q_val <= FDR:
        return "repeated; significant in both later periods (pilot)"
    if q_test <= FDR or q_val <= FDR:
        return "repeated; significant in one later period (pilot)"
    return "repeated; not significant (pilot)"


def _roll_spread(r: np.ndarray, window: int = 250) -> np.ndarray:
    """Roll (1984) relative spread 2*sqrt(-cov(r_t, r_t-1)) over a trailing window; NaN where cov >= 0."""
    out = np.full(len(r), np.nan)
    x, y = r[1:], r[:-1]
    for t in range(window, len(r)):
        a, b = x[t - window:t], y[t - window:t]
        ok = np.isfinite(a) & np.isfinite(b)
        if ok.sum() >= window // 2:
            c = np.cov(a[ok], b[ok])[0, 1]
            out[t] = 2 * math.sqrt(-c) if c < 0 else np.nan
    return out


def _period_stats(vals: dict[str, list[float]], clus: dict[str, list[int]], base: dict[str, float]) -> dict[str, Any]:
    res = {}
    for p in PERIODS:
        v = np.asarray(vals[p])
        b = cluster_bootstrap(v, clus[p], base[p]) if len(v) >= 2 else None
        res[p] = {"n": len(v), "mean": float(v.mean()) if len(v) else None, "base": base[p],
                  "difference": b.estimate if b else float("nan"), "interval90": [b.low, b.high] if b else None,
                  "p_value": b.p_value if b else 1.0, "hit_rate": float((v > 0).mean()) if len(v) else None,
                  "median": float(np.median(v)) if len(v) else None}
    return res


# ---------------------------------------------------------------- main

def main() -> None:
    frozen = _freeze()
    idx_days, idx_close, _ = _index_series(ROOT)
    keep = [k for k, d in enumerate(idx_days) if d >= GRID_START]
    grid = [idx_days[k] for k in keep]
    market = np.asarray([idx_close[k] for k in keep], dtype=float)
    mret = np.diff(np.log(market), prepend=np.nan)
    n = len(grid)
    period = np.array([_period_of(d) for d in grid])
    month = np.array([d.year * 12 + d.month for d in grid])

    stocks: dict[str, Aligned] = {}
    tickers: dict[str, str] = {}
    for s in load_market(ROOT):
        if s.inputs != INPUTS:
            continue
        stocks[s.isin] = align(grid, s.dates, s.close.tolist(), s.volume.tolist(), [s.dates[k] for k in s.quarantined])
        tickers[s.isin] = s.ticker
    isins = sorted(stocks)
    frozen["securities"] = len(isins)
    frozen["grid"] = [str(grid[0]), str(grid[-1])]
    print(f"Batch 1 pilot: {len(isins)} securities, {grid[0]}..{grid[-1]}, commit {frozen['git_commit'][:10]}")

    r = {i: _log_returns(stocks[i]) for i in isins}
    for i in isins:
        r[i][~stocks[i].traded] = np.nan
    spread = {i: _roll_spread(r[i]) for i in isins}
    med_spread = float(np.nanmedian(np.concatenate([spread[i] for i in isins])))
    for i in isins:
        spread[i] = np.where(np.isfinite(spread[i]), spread[i], med_spread)
    frozen["median_roll_spread"] = med_spread
    value = {i: stocks[i].close * stocks[i].volume for i in isins}
    results: dict[str, Any] = {"config": frozen}
    primaries: list[tuple[str, float, float, float, float, bool]] = []   # name, disc, val, test, p_test, enough
    pvals_val: dict[str, float] = {}

    # ------------------------------------------------ 1. breakout filters (h = 5)
    h = 5
    fwd5 = {i: forward_excess(stocks[i], market, h, COST) for i in isins}
    max5 = {i: _rolling(np.nan_to_num(r[i], nan=-np.inf), MONTH, lambda w, axis: np.sort(w, axis=axis)[:, -5:].mean(axis=1))
            for i in isins}
    ami = {i: _rolling(np.abs(r[i]) / np.where(value[i] > 0, value[i], np.nan), 126, np.nanmean) for i in isins}
    vol50 = {i: np.r_[np.nan, _rolling(stocks[i].volume, 50, np.nanmean)[:-1]] for i in isins}

    def xs_tercile(x: dict[str, np.ndarray]) -> dict[str, np.ndarray]:
        mat = np.vstack([x[i] for i in isins])
        out = np.full(mat.shape, np.nan)
        for t in range(n):
            col = mat[:, t]
            ok = np.isfinite(col)
            if ok.sum() >= 9:
                rk = col[ok].argsort().argsort() / (ok.sum() - 1)
                out[ok, t] = np.where(rk < 1 / 3, 0, np.where(rk < 2 / 3, 1, 2))
        return {i: out[k] for k, i in enumerate(isins)}

    max_t, ami_t = xs_tercile(max5), xs_tercile(ami)
    base5 = {p: float(np.nanmean(np.concatenate([fwd5[i][(period == p) & stocks[i].traded] for i in isins])))
             for p in PERIODS}
    groups: dict[str, Callable[[str, int], bool]] = {
        "all": lambda i, t: True,
        "low_MAX": lambda i, t: max_t[i][t] == 0, "high_MAX": lambda i, t: max_t[i][t] == 2,
        "volume_confirmed": lambda i, t: stocks[i].volume[t] >= 1.5 * vol50[i][t],
        "not_volume_confirmed": lambda i, t: stocks[i].volume[t] < 1.5 * vol50[i][t],
        "liquid_tercile": lambda i, t: ami_t[i][t] == 0, "illiquid_tercile": lambda i, t: ami_t[i][t] == 2}
    item1: dict[str, Any] = {}
    for g, pick in groups.items():
        vals = {p: [] for p in PERIODS}
        clus = {p: [] for p in PERIODS}
        net = {p: [] for p in PERIODS}
        for i in isins:
            c = stocks[i].close
            hi20 = np.r_[np.nan, _rolling(c, 20, np.nanmax)[:-1]]
            fired = (c > hi20) & stocks[i].traded
            for t in sample_firings(fired, fwd5[i], h):
                if not pick(i, t):
                    continue
                vals[period[t]].append(float(fwd5[i][t]))
                clus[period[t]].append(int(month[t]))
                net[period[t]].append(float(fwd5[i][t] - spread[i][t]))
        st = _period_stats(vals, clus, base5)
        for p in PERIODS:
            st[p]["mean_after_spread"] = float(np.mean(net[p])) if net[p] else None
        item1[g] = st
        if g != "all":
            primaries.append((f"1.breakout|{g}", st["discovery"]["difference"], st["validation"]["difference"],
                              st["test"]["difference"], st["test"]["p_value"],
                              all(st[p]["n"] >= 30 for p in PERIODS)))
            pvals_val[f"1.breakout|{g}"] = st["validation"]["p_value"]
    results["1_breakout_filters"] = item1
    print("\n1. BREAKOUT (h=5) — difference vs base, net of fees; 'after spread' = mean net excess less Roll spread")
    for g, st in item1.items():
        print(f"   {g:22s} " + " | ".join(f"{p[:4]} {st[p]['difference']:+.4f} (n {st[p]['n']}, p {st[p]['p_value']:.3f},"
                                           f" after spread {st[p]['mean_after_spread'] if st[p]['mean_after_spread'] is None else round(st[p]['mean_after_spread'], 4)})"
                                           for p in PERIODS))

    # ------------------------------------------------ 2. momentum and 52-week high: monthly IC, long-only, JKP check
    month_end = [t for t in range(n - 1) if grid[t].month != grid[t + 1].month]
    logc = {i: np.log(stocks[i].close) for i in isins}

    def ret_between(i: str, t: int, a: int, b: int) -> float:
        if t - a < 0:
            return float("nan")
        return float(logc[i][t - b] - logc[i][t - a])

    sigs: dict[str, Callable[[str, int], float]] = {
        "momentum_3_1": lambda i, t: ret_between(i, t, 63, MONTH),
        "momentum_12_1": lambda i, t: ret_between(i, t, 252, MONTH),
        "high_52w": lambda i, t: float(stocks[i].close[t] / np.nanmax(stocks[i].close[max(0, t - 251): t + 1]))
        if t >= 251 else float("nan")}
    item2: dict[str, Any] = {}
    monthly_long: dict[str, dict[date, float]] = {}
    monthly_ls: dict[str, dict[date, float]] = {}
    for name, f in sigs.items():
        ic_rows, long_rows, ls_rows = [], [], {}
        for t in month_end:
            if t + 1 + MONTH >= n:
                continue
            x, y = [], []
            for i in isins:
                a = stocks[i]
                if not a.traded[t] or not np.isfinite(a.close[t]):
                    continue
                e, xexit = t + 1, t + 1 + MONTH
                if a.blocked[e + 1: xexit + 1].any() or a.traded[e + 1: xexit + 1].mean() < 0.5:
                    continue
                s = f(i, t)
                out = (logc[i][xexit] - logc[i][e]) - (math.log(market[xexit] / market[e]))
                if np.isfinite(s) and np.isfinite(out):
                    x.append(s)
                    y.append(out)
            if len(x) < 9:
                continue
            x, y = np.asarray(x), np.asarray(y)
            ic_rows.append((grid[t], float(stats.spearmanr(x, y)[0])))
            rk = x.argsort().argsort() / (len(x) - 1)
            top, bottom = y[rk >= 2 / 3], y[rk < 1 / 3]
            long_rows.append((grid[t], float(top.mean() - y.mean() - COST)))   # full round trip charged each month
            ls_rows[date(grid[t].year, grid[t].month, 1)] = float(top.mean() - bottom.mean())
        ic = {p: np.array([v for d, v in ic_rows if _period_of(d) == p]) for p in PERIODS}
        lo = {p: np.array([v for d, v in long_rows if _period_of(d) == p]) for p in PERIODS}

        def tstat(v: np.ndarray) -> tuple[float, float]:
            if len(v) < 12:
                return float("nan"), 1.0
            from jkp_egypt import newey_west_t
            t_ = newey_west_t(v)
            return t_, math.erfc(abs(t_) / math.sqrt(2))

        item2[name] = {p: {"months": len(ic[p]), "mean_ic": float(ic[p].mean()) if len(ic[p]) else None,
                           "ic_t": tstat(ic[p])[0], "long_only_net_monthly": float(lo[p].mean()) if len(lo[p]) else None,
                           "long_only_t": tstat(lo[p])[0]} for p in PERIODS}
        for kind, series in (("ic", ic), ("long_only", lo)):
            primaries.append((f"2.{name}|{kind}", float(series["discovery"].mean()) if len(series["discovery"]) else 0.0,
                              float(series["validation"].mean()) if len(series["validation"]) else 0.0,
                              float(series["test"].mean()) if len(series["test"]) else 0.0, tstat(series["test"])[1],
                              all(len(series[p]) >= 24 for p in PERIODS)))
            pvals_val[f"2.{name}|{kind}"] = tstat(series["validation"])[1]
        monthly_long[name] = dict(long_rows)
        monthly_ls[name] = ls_rows
    # JKP data validation: correlate OMIE long-short with JKP egy factors, 2005-2025
    jkp = pl.read_csv(JKP, try_parse_dates=True) if JKP.exists() else None
    validation: dict[str, Any] = {}
    if jkp is not None:
        for ours, theirs in (("momentum_3_1", "ret_3_1"), ("momentum_12_1", "ret_12_1"), ("high_52w", "prc_highprc_252d")):
            j = {date(d.year, d.month, 1): v for d, v in jkp.filter(pl.col("name") == theirs)
                 .select(["date", "ret"]).iter_rows()}
            # OMIE's month-t formation earns month t+1; JKP dates its return by the month it is earned
            pairs = [(v, j.get(date(k.year + (k.month == 12), k.month % 12 + 1, 1))) for k, v in monthly_ls[ours].items()]
            pairs = [(a, b) for a, b in pairs if b is not None and np.isfinite(a)]
            if len(pairs) >= 24:
                a, b = np.array(pairs).T
                validation[ours] = {"months": len(pairs), "correlation": float(np.corrcoef(a, b)[0, 1]),
                                    "omie_mean": float(a.mean()), "jkp_mean": float(b.mean())}
    results["2_momentum_52w"] = item2
    results["2_jkp_validation"] = validation
    print("\n2. MONTHLY IC AND LONG-ONLY (top third minus equal-weight, net of a full round trip a month)")
    for name, st in item2.items():
        print(f"   {name:14s} " + " | ".join(f"{p[:4]} IC {st[p]['mean_ic'] if st[p]['mean_ic'] is None else round(st[p]['mean_ic'], 3)}"
                                           f" t {st[p]['ic_t']:+.2f} long {st[p]['long_only_net_monthly'] if st[p]['long_only_net_monthly'] is None else round(st[p]['long_only_net_monthly'], 4)}"
                                           for p in PERIODS))
    print("   JKP check:", {k: round(v["correlation"], 2) for k, v in validation.items()})

    # ------------------------------------------------ 3. crash risk (Chen-Hong-Stein, 6-month periods)
    half_years = [t for t in month_end if grid[t].month in (6, 12)]
    rows = []
    for i in isins:
        a = stocks[i]
        resid = r[i] - mret                      # market-adjusted daily returns
        logv = np.log(np.where(value[i] > 0, value[i], np.nan))
        for k in range(1, len(half_years) - 1):
            s0, s1, s2 = half_years[k - 1], half_years[k], half_years[k + 1]
            cur, nxt = resid[s0 + 1: s1 + 1], resid[s1 + 1: s2 + 1]
            if a.blocked[s0 + 1: s2 + 1].any():
                continue
            cur, nxt = cur[np.isfinite(cur)], nxt[np.isfinite(nxt)]
            if len(cur) < 60 or len(nxt) < 60:
                continue

            def ncskew(x: np.ndarray) -> float:
                m = len(x)
                d = x - x.mean()
                return float(-(m * (m - 1) ** 1.5 * (d ** 3).sum()) / ((m - 1) * (m - 2) * ((d ** 2).sum()) ** 1.5))
            lv = logv[s0 + 1: s1 + 1]
            past = logv[max(0, s0 - 378): s0 + 1]
            if np.isfinite(lv).sum() < 30 or np.isfinite(past).sum() < 60:
                continue
            rows.append({"period": _period_of(grid[s1]), "half": int(month[s1]), "y": ncskew(nxt),
                         "dturn": float(np.nanmean(lv) - np.nanmean(past)), "ret": float(np.nansum(cur)),
                         "sigma": float(np.std(cur)), "ncskew": ncskew(cur)})
    cr = pl.DataFrame(rows)
    item3: dict[str, Any] = {}
    for p in PERIODS:
        sub = cr.filter(pl.col("period") == p)
        if sub.height < 50:
            item3[p] = {"obs": sub.height}
            continue
        coefs = []
        for _, g in sub.group_by("half"):
            if g.height < 8:
                continue
            X = np.column_stack([np.ones(g.height), *(g[c].to_numpy() for c in ("dturn", "ret", "sigma", "ncskew"))])
            coefs.append(np.linalg.lstsq(X, g["y"].to_numpy(), rcond=None)[0])
        cm = np.array(coefs)
        item3[p] = {"obs": sub.height, "cross_sections": len(cm)}
        for k, c in enumerate(("const", "dturn", "ret", "sigma", "ncskew")):
            col = cm[:, k]
            item3[p][c] = {"coef": float(col.mean()), "t": float(col.mean() / (col.std(ddof=1) / math.sqrt(len(col))))}
    for c in ("dturn", "ret"):
        ts = [item3[p].get(c, {}).get("t", float("nan")) for p in PERIODS]
        cs = [item3[p].get(c, {}).get("coef", 0.0) for p in PERIODS]
        primaries.append((f"3.crash_risk|{c}", cs[0], cs[1], cs[2], math.erfc(abs(ts[2]) / math.sqrt(2)) if np.isfinite(ts[2]) else 1.0,
                          all(item3[p].get("cross_sections", 0) >= 8 for p in PERIODS)))
        pvals_val[f"3.crash_risk|{c}"] = math.erfc(abs(ts[1]) / math.sqrt(2)) if np.isfinite(ts[1]) else 1.0
    results["3_crash_risk"] = item3
    print("\n3. CRASH RISK — Fama-MacBeth on next half-year NCSKEW (positive = more crash-prone)")
    for p in PERIODS:
        d = item3[p]
        print(f"   {p:10s} obs {d.get('obs')} " + " ".join(f"{c} {d[c]['coef']:+.3f} (t {d[c]['t']:+.2f})" for c in ("dturn", "ret") if c in d))

    # ------------------------------------------------ 4. after a limit-sized day
    item4: dict[str, Any] = {}
    base_k: dict[tuple[int, str], float] = {}
    for k in (1, 3, 5, 10):
        fk = {i: forward_excess(stocks[i], market, k, 0.0) for i in isins}
        for p in PERIODS:
            base_k[(k, p)] = float(np.nanmean(np.concatenate([fk[i][(period == p) & stocks[i].traded] for i in isins])))
        for side in ("up", "down"):
            for which in ("first", "consecutive"):
                vals = {p: [] for p in PERIODS}
                clus = {p: [] for p in PERIODS}
                for i in isins:
                    rr = r[i]
                    for t in range(1, n):
                        x = rr[t]
                        if not np.isfinite(x):
                            continue
                        hit = (math.expm1(x) >= LIMIT_PROXY) if side == "up" else (math.expm1(x) <= -LIMIT_PROXY)
                        if not hit:
                            continue
                        prev = rr[t - 1]
                        prev_hit = np.isfinite(prev) and ((math.expm1(prev) >= LIMIT_PROXY) if side == "up"
                                                          else (math.expm1(prev) <= -LIMIT_PROXY))
                        if (which == "first") == prev_hit:
                            continue
                        v = fk[i][t]
                        if np.isfinite(v):
                            vals[period[t]].append(float(v))
                            clus[period[t]].append(int(month[t]))
                st = _period_stats(vals, clus, {p: base_k[(k, p)] for p in PERIODS})
                item4[f"{side}|{which}|{k}"] = st
                if k == 5 and which == "first":
                    primaries.append((f"4.limit_{side}|first|5", st["discovery"]["difference"], st["validation"]["difference"],
                                      st["test"]["difference"], st["test"]["p_value"], all(st[p]["n"] >= 30 for p in PERIODS)))
                    pvals_val[f"4.limit_{side}|first|5"] = st["validation"]["p_value"]
    results["4_limit_hits"] = item4
    print(f"\n4. AFTER A LIMIT-SIZED DAY (|r| >= {LIMIT_PROXY:.1%}; entry at the next close; excess vs base, gross)")
    for key in ("up|first|1", "up|first|5", "up|consecutive|5", "down|first|1", "down|first|5", "down|consecutive|5"):
        st = item4[key]
        print(f"   {key:20s} " + " | ".join(f"{p[:4]} {st[p]['difference']:+.4f} (n {st[p]['n']}, p {st[p]['p_value']:.3f})" for p in PERIODS))

    # ------------------------------------------------ 5. high-volume return premium (h = 20)
    fwd20 = {i: forward_excess(stocks[i], market, 20, COST) for i in isins}
    item5: dict[str, Any] = {}
    hv_monthly = np.zeros(n)
    for side in ("high", "low"):
        vals = {p: [] for p in PERIODS}
        clus = {p: [] for p in PERIODS}
        for i in isins:
            v = stocks[i].volume
            lo_ = _rolling(np.r_[np.nan, v[:-1]], 49, lambda w, axis: np.nanquantile(w, 0.1, axis=axis))
            hi_ = _rolling(np.r_[np.nan, v[:-1]], 49, lambda w, axis: np.nanquantile(w, 0.9, axis=axis))
            fired = (v > hi_) if side == "high" else ((v < lo_) & (v > 0))
            for t in sample_firings(fired & stocks[i].traded, fwd20[i], 20):
                vals[period[t]].append(float(fwd20[i][t]))
                clus[period[t]].append(int(month[t]))
        base20 = {p: float(np.nanmean(np.concatenate([fwd20[i][(period == p) & stocks[i].traded] for i in isins])))
                  for p in PERIODS}
        item5[side] = _period_stats(vals, clus, base20)
    st = item5["high"]
    primaries.append(("5.high_volume", st["discovery"]["difference"], st["validation"]["difference"], st["test"]["difference"],
                      st["test"]["p_value"], all(st[p]["n"] >= 30 for p in PERIODS)))
    pvals_val["5.high_volume"] = st["validation"]["p_value"]
    results["5_high_volume"] = item5
    print("\n5. HIGH-VOLUME RETURN PREMIUM (next 20 sessions, net of fees, vs base)")
    for side, st in item5.items():
        print(f"   {side:5s} " + " | ".join(f"{p[:4]} {st[p]['difference']:+.4f} (n {st[p]['n']}, p {st[p]['p_value']:.3f})" for p in PERIODS))

    # ------------------------------------------------ 6. range-forecast calibration
    item6: dict[str, Any] = {}
    z = {0.80: stats.norm.ppf(0.90), 0.95: stats.norm.ppf(0.975)}

    def ewma_var(x: np.ndarray, lam: float = 0.94) -> np.ndarray:
        out = np.full(len(x), np.nan)
        v, started = np.nan, False
        for t in range(len(x)):
            if np.isfinite(x[t]):
                if not started:
                    v, started = x[t] ** 2, True
                else:
                    v = lam * v + (1 - lam) * x[t] ** 2
            out[t] = v if started else np.nan
        return out

    for hz in (5, 20):
        cover = {lvl: {p: [] for p in PERIODS} for lvl in z}
        censored = {p: 0 for p in PERIODS}
        for i in isins:
            rr = r[i]
            var = ewma_var(rr)
            for t in range(250, n - hz, hz):           # non-overlapping windows, forecast made at close t
                if not stocks[i].traded[t] or stocks[i].blocked[t + 1: t + hz + 1].any() or not np.isfinite(var[t]):
                    continue
                if stocks[i].traded[t + 1: t + hz + 1].mean() < 0.5:
                    continue
                realised = float(np.log(stocks[i].close[t + hz] / stocks[i].close[t]))
                if np.any(np.abs(np.expm1(rr[t + 1: t + hz + 1][np.isfinite(rr[t + 1: t + hz + 1])])) >= LIMIT_PROXY):
                    censored[period[t]] += 1
                sd = math.sqrt(var[t] * hz)
                for lvl, zz in z.items():
                    cover[lvl][period[t]].append(abs(realised) <= zz * sd)
        item6[f"stocks_ewma_h{hz}"] = {f"{int(lvl * 100)}%": {p: (float(np.mean(cover[lvl][p])) if cover[lvl][p] else None,
                                                                 len(cover[lvl][p])) for p in PERIODS} for lvl in z}
        item6[f"stocks_ewma_h{hz}"]["windows_with_limit_day"] = censored
    # EGX 30: EWMA and GJR-GARCH(1,1) with Student t, refit yearly on data to that date
    egx = mret[1:] * 100
    egx_days = grid[1:]
    for hz in (5, 20):
        cover = {m: {lvl: {p: [] for p in PERIODS} for lvl in z} for m in ("ewma", "gjr")}
        var_e = ewma_var(egx / 100)
        fitted, params_year = None, None
        for t in range(1000, len(egx) - hz, hz):
            d = egx_days[t]
            realised = float(egx[t + 1: t + hz + 1].sum() / 100)
            for lvl, zz in z.items():
                cover["ewma"][lvl][_period_of(d)].append(abs(realised) <= zz * math.sqrt(var_e[t] * hz))
            if params_year != d.year:
                am = arch_model(egx[: t + 1], vol="GARCH", p=1, o=1, q=1, dist="t", mean="Zero")
                fitted = am.fit(disp="off")
                params_year = d.year
            res = arch_model(egx[: t + 1], vol="GARCH", p=1, o=1, q=1, dist="t", mean="Zero").fix(fitted.params)
            fc = res.forecast(horizon=hz, reindex=False)
            sd = math.sqrt(float(fc.variance.values[-1].sum())) / 100
            for lvl, zz in z.items():
                cover["gjr"][lvl][_period_of(d)].append(abs(realised) <= zz * sd)
        for m in cover:
            item6[f"egx30_{m}_h{hz}"] = {f"{int(lvl * 100)}%": {p: (float(np.mean(cover[m][lvl][p])) if cover[m][lvl][p] else None,
                                                                   len(cover[m][lvl][p])) for p in PERIODS} for lvl in z}
    results["6_range_calibration"] = item6
    print("\n6. RANGE CALIBRATION (share of outcomes inside the band; nominal 80% / 95%)")
    for key, d in item6.items():
        print(f"   {key:18s} " + " | ".join(f"{p[:4]} 80%:{d['80%'][p][0] if d['80%'][p][0] is None else round(d['80%'][p][0], 3)} "
                                           f"95%:{d['95%'][p][0] if d['95%'][p][0] is None else round(d['95%'][p][0], 3)} (n {d['80%'][p][1]})"
                                           for p in PERIODS))

    # ------------------------------------------------ 7. calendar family (EGX 30 and equal-weight covered stocks)
    ew = np.nanmean(np.vstack([r[i] for i in isins]), axis=0)
    in_ramadan = np.array([any(s <= d <= s + timedelta(days=29) for s in RAMADAN_START) for d in grid])
    tom = np.zeros(n, dtype=bool)
    for t in range(n - 1):
        if grid[t].month != grid[t + 1].month:
            tom[t] = True
            tom[t + 1: t + 4] = True
    thursday = np.array([d.weekday() == 3 for d in grid])
    item7: dict[str, Any] = {}
    for series_name, series in (("egx30", mret), ("covered_ew", ew)):
        for test, mask in (("ramadan_mean", in_ramadan), ("turn_of_month", tom), ("thursday", thursday)):
            vals = {p: [] for p in PERIODS}
            clus = {p: [] for p in PERIODS}
            base = {}
            for p in PERIODS:
                sel = (period == p) & np.isfinite(series)
                base[p] = float(series[sel & ~mask].mean())
                vals[p] = list(series[sel & mask])
                clus[p] = list(month[sel & mask])
            item7[f"{series_name}|{test}"] = _period_stats(vals, clus, base)
        var_ratio = {}
        for p in PERIODS:
            sel = (period == p) & np.isfinite(series)
            a_, b_ = series[sel & in_ramadan], series[sel & ~in_ramadan]
            var_ratio[p] = {"ratio": float(a_.var() / b_.var()), "levene_p": float(stats.levene(a_, b_).pvalue),
                            "difference": float(a_.var() - b_.var())}
        item7[f"{series_name}|ramadan_variance"] = var_ratio
    for test in ("ramadan_mean", "turn_of_month", "thursday"):
        st = item7[f"egx30|{test}"]
        primaries.append((f"7.{test}", st["discovery"]["difference"], st["validation"]["difference"], st["test"]["difference"],
                          st["test"]["p_value"], True))
        pvals_val[f"7.{test}"] = st["validation"]["p_value"]
    vr = item7["egx30|ramadan_variance"]
    primaries.append(("7.ramadan_variance", vr["discovery"]["difference"], vr["validation"]["difference"],
                      vr["test"]["difference"], vr["test"]["levene_p"], True))
    pvals_val["7.ramadan_variance"] = vr["validation"]["levene_p"]
    results["7_calendar"] = item7
    print("\n7. CALENDAR (daily log return difference vs other days; Ramadan variance ratio)")
    for key, st in item7.items():
        if key.endswith("variance"):
            print(f"   {key:28s} " + " | ".join(f"{p[:4]} ratio {st[p]['ratio']:.2f} (p {st[p]['levene_p']:.3f})" for p in PERIODS))
        else:
            print(f"   {key:28s} " + " | ".join(f"{p[:4]} {st[p]['difference']:+.5f} (n {st[p]['n']}, p {st[p]['p_value']:.3f})" for p in PERIODS))

    # ------------------------------------------------ 8. bonus / split ex-date drift
    ca = pl.read_parquet(ROOT / "silver" / "corporate_actions" / "corporate_actions.parquet")
    events = ca.filter((pl.col("kind") == "split_or_bonus") & pl.col("apply") & pl.col("isin").is_in(isins))
    car_pre = {p: [] for p in PERIODS}
    car_post = {p: [] for p in PERIODS}
    clus_post = {p: [] for p in PERIODS}
    clus_pre = {p: [] for p in PERIODS}
    for isin, ex in events.select(["isin", "ex_date"]).iter_rows():
        k = bisect.bisect_left(grid, ex)            # the first session on or after the ex-date
        if k - 21 < 0 or k + 60 >= n:
            continue
        a = stocks[isin]
        if a.blocked[k - 20: k + 61].any() or a.traded[k: k + 61].mean() < 0.5:
            continue
        lc = np.log(a.close)
        lm = np.log(market)
        if not np.isfinite([lc[k - 21], lc[k - 1], lc[k + 60], lm[k - 21], lm[k - 1], lm[k + 60]]).all():
            continue                                 # no price yet (or no index close) at a window end
        p_ = _period_of(grid[k])
        car_pre[p_].append(float((lc[k - 1] - lc[k - 21]) - (lm[k - 1] - lm[k - 21])))
        car_post[p_].append(float((lc[k + 60] - lc[k - 1]) - (lm[k + 60] - lm[k - 1])))
        clus_pre[p_].append(int(month[k]))
        clus_post[p_].append(int(month[k]))
    item8 = {"pre_-20_-1": _period_stats(car_pre, clus_pre, {p: 0.0 for p in PERIODS}),
             "post_0_+60": _period_stats(car_post, clus_post, {p: 0.0 for p in PERIODS})}
    st = item8["post_0_+60"]
    primaries.append(("8.bonus_drift|0_60", st["discovery"]["difference"], st["validation"]["difference"], st["test"]["difference"],
                      st["test"]["p_value"], all(st[p]["n"] >= 10 for p in PERIODS)))
    pvals_val["8.bonus_drift|0_60"] = st["validation"]["p_value"]
    results["8_bonus_drift"] = item8
    print("\n8. BONUS/SPLIT EX-DATE DRIFT (log CAR vs EGX 30; applied actions only)")
    for key, st in item8.items():
        print(f"   {key:12s} " + " | ".join(f"{p[:4]} {st[p]['difference']:+.4f} (n {st[p]['n']}, p {st[p]['p_value']:.3f})" for p in PERIODS))

    # ------------------------------------------------ 9. CBE easing and real-rate regime (a record, not a test)
    #: The CBE's own decisions are not in the store; the IMF discount-rate series is the closest monthly proxy,
    #: and a cut is a fall of at least CUT_STEP points (the deposit-rate average drifts in small steps and is
    #: not a policy rate -- corrected after the first run, see the batch report).
    CUT_STEP = 0.25
    dep = _macro("EGY_DISCOUNT_RATE")
    cpi = _macro("EGY_CPI_ALL_IX")
    tb = _macro("EGY_TBILL_YIELD")
    usd = pl.read_parquet(ROOT / "silver" / "index_daily" / "index_daily.parquet").filter(pl.col("index_name") == "CASE30USD")
    usd_map = dict(usd.select(["trade_date", "close"]).iter_rows())
    mkeys = sorted(dep)
    by_month = {(d.year, d.month): v for d, v in dep.items()}
    cpi_m = {(d.year, d.month): v for d, v in cpi.items()}
    tb_m = {(d.year, d.month): v / 100 for d, v in tb.items()}
    me = {(grid[t].year, grid[t].month): t for t in month_end}
    regimes: dict[str, dict[str, list[float]]] = {}
    cuts = [(b.year, b.month) for a, b in zip(mkeys, mkeys[1:]) if dep[b] <= dep[a] - CUT_STEP]
    for (y, mth), t in me.items():
        known = (y - (mth == 1), (mth - 2) % 12 + 1)       # last month's data is what is known now
        recent_cut = any(0 <= (y * 12 + mth) - (cy * 12 + cm) <= 6 for cy, cm in cuts)
        dep_v, cpi_now, cpi_yago = by_month.get(known), cpi_m.get(known), cpi_m.get((known[0] - 1, known[1]))
        real_neg = None if None in (dep_v, cpi_now, cpi_yago) else (dep_v / 100 - (cpi_now / cpi_yago - 1)) < 0
        for hz_m in (3, 6, 12):
            t2 = t + hz_m * MONTH
            if t2 >= n:
                continue
            egp = math.log(market[t2] / market[t])
            cash = sum(tb_m.get(((y * 12 + mth - 1 + j) // 12, (y * 12 + mth - 1 + j) % 12 + 1), np.nan) / 12
                       for j in range(hz_m))
            d0, d1 = grid[t], grid[t2]
            u0 = next((usd_map[d] for d in (d0, d0 - timedelta(days=1), d0 - timedelta(days=2)) if d in usd_map), None)
            u1 = next((usd_map[d] for d in (d1, d1 - timedelta(days=1), d1 - timedelta(days=2)) if d in usd_map), None)
            usd_ret = math.log(u1 / u0) if u0 and u1 else np.nan
            for label, on in (("cut_within_6m", recent_cut), ("no_recent_cut", not recent_cut),
                              ("real_rate_negative", real_neg is True), ("real_rate_positive", real_neg is False)):
                if on:
                    regimes.setdefault(f"{label}|{hz_m}m", {"egp_minus_cash": [], "usd": []})
                    if np.isfinite(cash):
                        regimes[f"{label}|{hz_m}m"]["egp_minus_cash"].append(egp - cash)
                    if np.isfinite(usd_ret):
                        regimes[f"{label}|{hz_m}m"]["usd"].append(usd_ret)
    item9 = {k: {kk: {"months": len(vv), "mean": float(np.mean(vv)) if vv else None} for kk, vv in v.items()}
             for k, v in sorted(regimes.items())}
    item9["cbe_cut_months"] = [f"{a}-{b:02d}" for a, b in cuts]
    results["9_cbe_regime_record"] = item9
    print("\n9. CBE EASING / REAL-RATE REGIME RECORD (EGX 30 log return minus T-bills; and in USD) — not a significance test")
    for k, v in item9.items():
        if k != "cbe_cut_months":
            print(f"   {k:28s} EGP-cash {v['egp_minus_cash']['mean'] if v['egp_minus_cash']['mean'] is None else round(v['egp_minus_cash']['mean'], 4)}"
                  f" (n {v['egp_minus_cash']['months']}) | USD {v['usd']['mean'] if v['usd']['mean'] is None else round(v['usd']['mean'], 4)}")
    print(f"   CBE discount-rate cuts >= {CUT_STEP} pt (IMF monthly): {len(cuts)} months: {item9['cbe_cut_months']}")

    # ------------------------------------------------ multiple testing, verdicts, joint luck test
    names = [p[0] for p in primaries]
    p_test = [p[4] for p in primaries]
    p_val = [pvals_val.get(nm, 1.0) for nm in names]
    total = LEDGER_PRIOR + len(primaries)
    # BH over the whole ledger: the earlier tests' p-values are not all held, so pad with ones (conservative)
    q_test = benjamini_hochberg(p_test + [1.0] * LEDGER_PRIOR)[: len(primaries)]
    q_val = benjamini_hochberg(p_val + [1.0] * LEDGER_PRIOR)[: len(primaries)]
    verdicts = []
    for (nm, d, v, t_, pt, ok), qt, qv in zip(primaries, q_test, q_val, strict=True):
        verdicts.append({"test": nm, "discovery": d, "validation": v, "test_period": t_, "p_test": pt, "q_test": qt,
                         "q_validation": qv, "verdict": _verdict(d, v, t_, qt, qv, ok)})
    results["verdicts"] = verdicts
    results["ledger"] = {"prior_tests": LEDGER_PRIOR, "this_batch_primary": len(primaries), "family_total": total}

    # Joint test (Hansen SPA, Romano-Wolf StepM) on monthly long-only excess series vs zero, test period
    common = sorted(set.intersection(*(set(v) for v in monthly_long.values())))
    test_months = [d for d in common if _period_of(d) == "test"]
    spa_out: dict[str, Any] = {}
    if len(test_months) >= 24:
        names_s = list(monthly_long)
        mat = np.array([[monthly_long[k][d] for k in names_s] for d in test_months])
        losses = -mat                                  # SPA works on losses; benchmark = equal-weight universe (0)
        spa = SPA(np.zeros(len(mat)), losses, reps=2000, block_size=6, seed=20261030)
        spa.compute()
        stepm = StepM(np.zeros(len(mat)), losses, reps=2000, block_size=6, seed=20261030)
        stepm.compute()
        spa_out = {"strategies": names_s, "months": len(mat), "spa_pvalues": {k: float(v) for k, v in spa.pvalues.items()},
                   "stepm_superior": [str(c) for c in stepm.superior_models]}
    results["joint_test"] = spa_out

    print(f"\nVERDICTS (pilot; BH over the ledger: {LEDGER_PRIOR} earlier + {len(primaries)} now = {total})")
    for v in verdicts:
        print(f"   {v['test']:34s} disc {v['discovery']:+.4f} val {v['validation']:+.4f} test {v['test_period']:+.4f} "
              f"q_test {v['q_test']:.3f} -> {v['verdict']}")
    print("   joint test (SPA vs equal-weight universe, test period):", spa_out)

    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "batch1_pilot.json").write_text(json.dumps(results, indent=1, default=str), encoding="utf-8")
    print(f"\nwritten: {OUT / 'batch1_pilot.json'} (private)")


if __name__ == "__main__":
    main()
