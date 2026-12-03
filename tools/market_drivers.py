"""What moves EGX stocks, and was there a warning? -- the 2026 market-driver study.

    .venv/bin/python tools/market_drivers.py

Every rule below was fixed before the results were seen and is recorded in
``docs/research/RESULTS_MARKET_DRIVERS_2026.md``: the move thresholds
(``trader.discovery.HORIZON_THRESHOLDS``), the candidate signals
(``SIGNALS``), the horizons, the cost, and the three chronological periods.
The first period only *sets the direction* a signal is expected to work in;
the later two judge it, and the last was never used to choose anything.

Reads OMIE's private warehouse only (no EGX request, no ESTHMR data). Writes
per-security results -- the move catalogue and the full statistics -- to
``egx_data/research/`` (gitignored, ADR 0046) and prints only aggregates.
"""

from __future__ import annotations

import json
import math
import warnings
from collections import Counter, defaultdict
from collections.abc import Callable
from datetime import date
from pathlib import Path
from typing import Any

import duckdb
import numpy as np
import polars as pl

from trader.costs import round_trip_fraction
from trader.data import INPUTS, load_market
from trader.discovery import (
    HORIZON_THRESHOLDS, Aligned, align, classify_move, cluster_bootstrap, find_moves, forward_excess,
    sample_firings,
)
from trader.eye import _index_series
from trader.signals import FDR, benjamini_hochberg, rsi

ROOT = Path("egx_data")
STORE = Path("omie_egx.duckdb")
OUT = ROOT / "research"
GRID_START = date(2005, 1, 1)
PERIODS = {"discovery": (date(2005, 1, 1), date(2015, 12, 31)),
           "validation": (date(2016, 1, 1), date(2020, 12, 31)),
           "test": (date(2021, 1, 1), date(2026, 12, 31))}
HORIZONS = (5, 20, 60)
TRADE_VALUE = 50_000.0                       # EGP per order, for the cost
COST = round_trip_fraction(TRADE_VALUE)
MIN_FIRINGS = 30
MIN_CROSS_SECTION = 10                        # stocks needed for a quintile
LEAD = 5                                      # sessions before a move a warning may fire in
DEVALUATIONS = (date(2016, 11, 3), date(2022, 3, 21), date(2022, 10, 27), date(2023, 1, 11), date(2024, 3, 6))
EPISODES = {"2008 global crisis": (date(2008, 5, 1), date(2009, 3, 31)),
            "2011 revolution": (date(2011, 1, 20), date(2011, 12, 31)),
            "2013 political transition": (date(2013, 6, 1), date(2013, 8, 31)),
            "2020 COVID crash": (date(2020, 2, 20), date(2020, 4, 30))}


# ---------------------------------------------------------------- inputs

def _sectors() -> dict[str, str]:
    sec = pl.read_parquet(ROOT / "silver" / "securities" / "securities.parquet")
    return {i: s or "unknown" for i, s in sec.select(["isin", "sector_en"]).iter_rows()}


def _macro(series: str) -> dict[date, float]:
    with duckdb.connect(str(STORE), read_only=True) as con:
        rows = con.execute("select effective_date, value from macro_observations where series_id = ? "
                           "order by effective_date, ingest_seq", [series]).fetchall()
    return {d: float(v) for d, v in rows}


def _events() -> dict[str, list[tuple[date, str]]]:
    """Dated, documented facts per ISIN: cash dividends, applied splits and bonuses, documented actions."""
    out: dict[str, list[tuple[date, str]]] = defaultdict(list)
    ca = pl.read_parquet(ROOT / "silver" / "corporate_actions" / "*.parquet")
    for isin, kind, ex, apply in ca.select(["isin", "kind", "ex_date", "apply"]).iter_rows():
        if kind == "cash_dividend":
            out[isin].append((ex, "cash dividend ex-date"))
        elif apply:
            out[isin].append((ex, f"{kind} (applied)"))
    doc = ROOT / "reference" / "documented_corporate_actions.csv"
    if doc.exists():
        for row in pl.read_csv(doc, try_parse_dates=True).iter_rows(named=True):
            ex = row.get("ex_date")
            if isinstance(ex, date):
                out[str(row.get("isin"))].append((ex, f"documented {row.get('kind')}"))
    return out


# ---------------------------------------------------------------- per-security arrays

def _rolling(values: np.ndarray, window: int, fn: Callable[..., np.ndarray]) -> np.ndarray:
    """``fn`` (a NaN-aware numpy reducer) over each trailing window holding at least half its values."""
    out = np.full(len(values), np.nan)
    if len(values) < window:
        return out
    view = np.lib.stride_tricks.sliding_window_view(values.astype(float), window)
    enough = np.isfinite(view).sum(axis=1) >= window // 2
    with np.errstate(all="ignore"), warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)
        out[window - 1:] = np.where(enough, fn(view, axis=1), np.nan)
    return out


def _log_returns(a: Aligned) -> np.ndarray:
    r = np.diff(np.log(a.close), prepend=np.nan)
    r[a.blocked] = np.nan
    return r


def _beta(stock_r: np.ndarray, market_r: np.ndarray, traded: np.ndarray, end: int) -> float:
    """Dimson beta (current + one lagged market day) over the 250 sessions before ``end``."""
    lo = max(1, end - 250)
    y, m0, m1 = stock_r[lo:end], market_r[lo:end], market_r[lo - 1:end - 1]
    ok = np.isfinite(y) & np.isfinite(m0) & np.isfinite(m1) & traded[lo:end]
    if ok.sum() < 100:
        return 1.0
    x = np.column_stack([np.ones(ok.sum()), m0[ok], m1[ok]])
    coef = np.linalg.lstsq(x, y[ok], rcond=None)[0]
    return float(np.clip(coef[1] + coef[2], -0.5, 2.5))


# ---------------------------------------------------------------- signals (fixed before looking)

def _signals(stocks: dict[str, Aligned], market: np.ndarray, grid: list[date],
             sector_of: dict[str, str]) -> dict[str, dict[str, np.ndarray]]:
    """Every candidate signal, per security, on the grid. Each uses data up to its own day only."""
    isins = sorted(stocks)
    n = len(grid)
    logm = np.log(market)

    def xs_rank(values: dict[str, np.ndarray]) -> dict[str, np.ndarray]:
        mat = np.vstack([values[i] for i in isins])
        ranks = np.full(mat.shape, np.nan)
        for t in range(n):
            col = mat[:, t]
            ok = np.isfinite(col)
            if ok.sum() >= MIN_CROSS_SECTION:
                order = col[ok].argsort().argsort()
                ranks[ok, t] = order / (ok.sum() - 1)
        return {i: ranks[k] for k, i in enumerate(isins)}

    rs60, mom, rev5 = {}, {}, {}
    above50: dict[str, np.ndarray] = {}
    for i in isins:
        a = stocks[i]
        lc = np.log(a.close)
        live = np.r_[np.zeros(1, dtype=bool), a.traded[1:]]
        def past(k: int, lc: np.ndarray = lc) -> np.ndarray:
            out = np.full(n, np.nan)
            out[k:] = lc[k:] - lc[:-k]
            return out
        mpast = np.full(n, np.nan)
        mpast[60:] = logm[60:] - logm[:-60]
        rs60[i] = np.where(live, past(60) - mpast, np.nan)
        m12 = np.full(n, np.nan)
        m12[250:] = lc[230:-20] - lc[:-250]
        mom[i] = np.where(live, m12, np.nan)
        rev5[i] = np.where(live, past(5), np.nan)
        ma50 = _rolling(a.close, 50, np.nanmean)
        above50[i] = np.where(np.isfinite(ma50), (a.close > ma50).astype(float), np.nan)
    rs_rank, mom_rank, rev_rank = xs_rank(rs60), xs_rank(mom), xs_rank(rev5)

    out: dict[str, dict[str, np.ndarray]] = {}
    for i in isins:
        a = stocks[i]
        c, v, traded = a.close, a.volume, a.traded
        r = _log_returns(a)
        r[~traded] = np.nan
        hi20 = _rolling(np.r_[np.nan, c[:-1]], 20, np.nanmax)
        lo20 = _rolling(np.r_[np.nan, c[:-1]], 20, np.nanmin)
        hi250 = _rolling(c, 250, np.nanmax)
        vol5 = _rolling(v, 5, np.nanmean)
        base60 = np.r_[np.full(5, np.nan), _rolling(v, 60, np.nanmedian)[:-5]]
        vol20 = _rolling(r, 20, np.nanstd)
        vol250 = _rolling(r, 250, np.nanstd)
        zero60 = _rolling((~traded).astype(float), 60, np.nanmean)
        first = int(np.flatnonzero(np.isfinite(c))[0])
        strength = np.full(n, np.nan)
        strength[first:] = rsi(c[first:])          # NaNs before the first trade would poison the smoothing
        peers = [p for p in isins if p != i and sector_of.get(p) == sector_of.get(i)]
        breadth = (np.nanmean(np.vstack([above50[p] for p in peers]), axis=0)
                   if len(peers) >= 3 else np.full(n, np.nan))
        with np.errstate(invalid="ignore", divide="ignore"):
            sig = {
                "volume_surge_3x": (vol5 >= 3 * base60) & (base60 > 0),
                "breakout_20d_high": c > hi20,
                "breakdown_20d_low": c < lo20,
                "rsi_oversold_30": strength < 30,
                "rsi_overbought_70": strength > 70,
                "relative_strength_60d_top_fifth": rs_rank[i] >= 0.8,
                "relative_strength_60d_bottom_fifth": rs_rank[i] <= 0.2,
                "momentum_12_1_top_fifth": mom_rank[i] >= 0.8,
                "momentum_12_1_bottom_fifth": mom_rank[i] <= 0.2,
                "reversal_5d_losers_bottom_fifth": rev_rank[i] <= 0.2,
                "near_52w_high_5pct": c >= 0.95 * hi250,
                "deep_drawdown_40pct": c <= 0.60 * hi250,
                "volatility_compression": vol20 <= 0.5 * vol250,
                "illiquid_30pct_zero_days": zero60 >= 0.30,
                "sector_breadth_80pct": breadth >= 0.8,
                "sector_breadth_20pct": breadth <= 0.2,
            }
        out[i] = {k: np.asarray(x, dtype=bool) & traded for k, x in sig.items()}
    return out


# ---------------------------------------------------------------- the study

def _period_of(d: date) -> str:
    return next(k for k, (lo, hi) in PERIODS.items() if lo <= d <= hi)


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    idx_days, idx_close, gap = _index_series(ROOT)
    keep = [k for k, d in enumerate(idx_days) if d >= GRID_START]
    grid = [idx_days[k] for k in keep]
    market = np.asarray([idx_close[k] for k in keep], dtype=float)
    market_r = np.diff(np.log(market), prepend=np.nan)
    sector_of = _sectors()
    events = _events()

    stocks: dict[str, Aligned] = {}
    tickers: dict[str, str] = {}
    for s in load_market(ROOT):
        if s.inputs != INPUTS:          # vendor-only years are too short and unadjusted for actions
            continue
        q = [s.dates[k] for k in s.quarantined]
        stocks[s.isin] = align(grid, s.dates, s.close.tolist(), s.volume.tolist(), q)
        tickers[s.isin] = s.ticker
    print(f"grid {grid[0]} .. {grid[-1]} ({len(grid)} sessions); {gap or 'no index gap'}")
    print(f"securities studied: {len(stocks)}; round-trip cost at EGP {TRADE_VALUE:,.0f}: {COST:.3%}")

    coverage = {
        "securities_studied": len(stocks),
        "sectors": Counter(sector_of.get(i, "unknown") for i in stocks),
        "egx30_members_studied": None,
        "first_session_by_security": {tickers[i]: str(grid[int(np.flatnonzero(a.traded)[0])])
                                      for i, a in stocks.items()},
        "traded_share": {tickers[i]: round(float(a.traded[np.flatnonzero(a.traded)[0]:].mean()), 3)
                         for i, a in stocks.items()},
        "quarantined_sessions": int(sum(a.blocked.sum() for a in stocks.values())),
    }

    # ---------------- 1. the move catalogue
    rets = {i: _log_returns(a) for i, a in stocks.items()}
    catalogue: list[dict[str, Any]] = []
    for i, a in stocks.items():
        peers = [p for p in stocks if p != i and sector_of.get(p) == sector_of.get(i)]
        for h in HORIZONS:
            for m in find_moves(a, h):
                beta = _beta(rets[i], market_r, a.traded, m.start)
                mret = math.log(market[m.end] / market[m.start])
                pr = [stocks[p].close[m.end] / stocks[p].close[m.start] - 1 for p in peers
                      if np.isfinite(stocks[p].close[m.start]) and stocks[p].traded[m.start + 1: m.end + 1].mean() >= 0.5
                      and not stocks[p].blocked[m.start + 1: m.end + 1].any()]
                sector = float(np.mean(pr)) if len(pr) >= 3 else None
                br = [stocks[p].close[m.end] / stocks[p].close[m.start] - 1 for p in stocks
                      if p != i and np.isfinite(stocks[p].close[m.start])
                      and stocks[p].traded[m.start + 1: m.end + 1].mean() >= 0.5
                      and not stocks[p].blocked[m.start + 1: m.end + 1].any()]
                broad = float(np.mean(br)) if len(br) >= 5 else None
                pre = a.volume[max(0, m.start - 60): m.start + 1]
                pre_med = float(np.median(pre[pre > 0])) if (pre > 0).any() else float("nan")
                win = a.volume[m.start + 1: m.end + 1]
                path = a.close[m.start + 1: m.end + 1] / a.close[m.start] - 1
                detect = m.start + 1 + int(np.argmax(np.abs(path) >= abs(m.ret) / 2))
                s, e = grid[m.start], grid[m.end]
                tags = [f"devaluation {d}" for d in DEVALUATIONS if s <= d <= e]
                tags += [name for name, (lo, hi) in EPISODES.items() if s <= hi and e >= lo]
                docs = [f"{what} {d}" for d, what in events.get(i, []) if s <= d <= e]
                catalogue.append({
                    "isin": i, "ticker": tickers[i], "sector": sector_of.get(i), "horizon": h,
                    "direction": "up" if m.ret > 0 else "down", "start": s, "detected": grid[detect], "end": e,
                    "period": _period_of(e), "return": m.ret, "market_return": math.expm1(mret), "beta": beta,
                    "abnormal_log_return": math.log1p(m.ret) - beta * mret, "sector_return": sector,
                    "sector_peers": len(pr), "broad_return": broad, "broad_peers": len(br),
                    "carried_by": classify_move(m.ret, beta * mret, sector, broad),
                    "volume_ratio": float(np.median(win) / pre_med) if pre_med and pre_med > 0 else None,
                    "traded_share": float(a.traded[m.start + 1: m.end + 1].mean()),
                    "sigma_multiple": abs(math.log1p(m.ret)) / (m.sigma * math.sqrt(h)),
                    "market_episode": "; ".join(tags) or None,
                    "documented_events_in_window": "; ".join(docs) or None,
                })
    cat = pl.DataFrame(catalogue, infer_schema_length=None)
    cat.write_parquet(OUT / "move_catalogue.parquet")
    cat.write_csv(OUT / "move_catalogue.csv")
    by_class = cat.group_by(["horizon", "direction", "carried_by"]).len().sort(["horizon", "direction", "carried_by"])
    print("\nMOVE CATALOGUE:", cat.height, "moves")
    print(by_class)

    # ---------------- 2. what explains returns: market, sector, FX (weekly, non-overlapping)
    fx = _macro("EGP_PER_USD")
    fx_grid = np.full(len(grid), np.nan)
    last = float("nan")
    fx_days = sorted(fx)
    j = 0
    for k, d in enumerate(grid):
        while j < len(fx_days) and fx_days[j] <= d:
            last = fx[fx_days[j]]
            j += 1
        fx_grid[k] = last if d >= fx_days[0] else np.nan
    weekly = list(range(0, len(grid), 5))
    wk_m = np.diff(np.log(market[weekly]), prepend=np.nan)
    wk_fx = np.diff(np.log(fx_grid[weekly]), prepend=np.nan)
    wk_s = {i: np.diff(np.log(stocks[i].close[weekly]), prepend=np.nan) for i in stocks}
    for i, a in stocks.items():
        blocked = np.array([a.blocked[weekly[k - 1] + 1: weekly[k] + 1].any() if k else True
                            for k in range(len(weekly))])
        wk_s[i][blocked] = np.nan
    wk_days = [grid[k] for k in weekly]

    def r2(y: np.ndarray, cols: list[np.ndarray]) -> float:
        x = np.column_stack([np.ones(len(y)), *cols])
        resid = y - x @ np.linalg.lstsq(x, y, rcond=None)[0]
        return float(1 - resid.var() / y.var()) if y.var() > 0 else float("nan")

    decomposition: dict[str, Any] = {}
    eras = {"2005-2010": (2005, 2010), "2011-2015": (2011, 2015), "2016-2020": (2016, 2020),
            "2021-2026": (2021, 2026)}
    for era, (y0, y1) in eras.items():
        rows = []
        for i in stocks:
            peers = [p for p in stocks if p != i and sector_of.get(p) == sector_of.get(i)]
            sec = np.nanmean(np.vstack([wk_s[p] for p in peers]), axis=0) if len(peers) >= 3 else None
            lag_m = np.r_[np.nan, wk_m[:-1]]
            sel = np.array([y0 <= d.year <= y1 for d in wk_days])
            ok = sel & np.isfinite(wk_s[i]) & np.isfinite(wk_m) & np.isfinite(lag_m) & (wk_s[i] != 0)
            if sec is not None:
                ok &= np.isfinite(sec)
            if ok.sum() < 40:
                continue
            y = wk_s[i][ok]
            row = {"ticker": tickers[i], "weeks": int(ok.sum()), "market": r2(y, [wk_m[ok], lag_m[ok]])}
            others = [p for p in stocks if p != i]
            with warnings.catch_warnings():
                warnings.simplefilter("ignore", RuntimeWarning)
                uni = np.nanmean(np.vstack([wk_s[p] for p in others]), axis=0)
            if np.isfinite(uni[ok]).all():
                row["market+universe"] = r2(y, [wk_m[ok], lag_m[ok], uni[ok]])
                if sec is not None:
                    row["market+universe+sector"] = r2(y, [wk_m[ok], lag_m[ok], uni[ok], sec[ok]])
            if sec is not None:
                row["market+sector"] = r2(y, [wk_m[ok], lag_m[ok], sec[ok]])
            fx_ok = ok & np.isfinite(wk_fx)
            if fx_ok.sum() >= 40 and y0 >= 2016:
                yy = wk_s[i][fx_ok]
                row["market_fx_window"] = r2(yy, [wk_m[fx_ok], lag_m[fx_ok]])
                row["market+fx"] = r2(yy, [wk_m[fx_ok], lag_m[fx_ok], wk_fx[fx_ok]])
            rows.append(row)
        if not rows:
            continue
        def med(key: str, rows: list[dict[str, Any]] = rows) -> float | None:
            vals = [r[key] for r in rows if key in r]
            return float(np.median(vals)) if vals else None
        sector_gain = [r["market+sector"] - r["market"] for r in rows if "market+sector" in r]
        uni_gain = [r["market+universe"] - r["market"] for r in rows if "market+universe" in r]
        sec_beyond = [r["market+universe+sector"] - r["market+universe"] for r in rows
                      if "market+universe+sector" in r]
        fx_gain = [r["market+fx"] - r["market_fx_window"] for r in rows if "market+fx" in r]
        decomposition[era] = {
            "securities": len(rows), "median_r2_market": med("market"),
            "median_extra_r2_sector": float(np.median(sector_gain)) if sector_gain else None,
            "securities_with_sector_peers": len(sector_gain),
            "median_extra_r2_covered_universe": float(np.median(uni_gain)) if uni_gain else None,
            "median_extra_r2_sector_beyond_universe": float(np.median(sec_beyond)) if sec_beyond else None,
            "median_extra_r2_fx": float(np.median(fx_gain)) if fx_gain else None,
            "median_unexplained": 1 - (med("market") or 0) - (float(np.median(sector_gain)) if sector_gain else 0),
        }
    print("\nEXPLAINED SHARE OF WEEKLY RETURN VARIANCE (median across securities)")
    for era, d in decomposition.items():
        print(f"  {era}: n={d['securities']:2d} market {d['median_r2_market']:.2f} | +sector "
              f"{d['median_extra_r2_sector'] if d['median_extra_r2_sector'] is None else round(d['median_extra_r2_sector'], 3)} "
              f"({d['securities_with_sector_peers']}) | +covered-universe EW {d['median_extra_r2_covered_universe']:.3f}"
              f" then +sector {d['median_extra_r2_sector_beyond_universe']:.3f} | +FX {d['median_extra_r2_fx'] if d['median_extra_r2_fx'] is None else round(d['median_extra_r2_fx'], 3)}")

    # ---------------- 3. pre-registered signal tests
    signals = _signals(stocks, market, grid, sector_of)
    names = list(next(iter(signals.values())))
    month = np.array([d.year * 12 + d.month for d in grid])
    period = np.array([_period_of(d) for d in grid])
    ma200 = _rolling(market, 200, np.nanmean)
    bull = market > ma200
    results: list[dict[str, Any]] = []
    base_cache: dict[tuple[int, str], tuple[float, float]] = {}
    fwd = {h: {i: forward_excess(a, market, h, COST) for i, a in stocks.items()} for h in HORIZONS}
    for h in HORIZONS:
        for p in PERIODS:
            pooled = np.concatenate([fwd[h][i][(period == p) & stocks[i].traded] for i in stocks])
            pooled = pooled[np.isfinite(pooled)]
            base_cache[(h, p)] = (float(pooled.mean()), float((pooled > 0).mean()))
        for name in names:
            row: dict[str, Any] = {"signal": name, "horizon": h}
            for p in PERIODS:
                vals, clus, regime, per_stock = [], [], [], {}
                for i in stocks:
                    fired = signals[i][name] & (period == p)
                    picks = sample_firings(fired, fwd[h][i], h)
                    vals += [fwd[h][i][t] for t in picks]
                    clus += [int(month[t]) for t in picks]
                    regime += [bool(bull[t]) for t in picks]
                    if picks:
                        per_stock[i] = float(np.mean([fwd[h][i][t] for t in picks]))
                base, base_hit = base_cache[(h, p)]
                v = np.asarray(vals)
                b = cluster_bootstrap(v, clus, base)
                reg = np.asarray(regime, dtype=bool)
                row[p] = {
                    "firings": len(v), "months": len(set(clus)), "securities": len(per_stock),
                    "mean_net_excess": float(v.mean()) if len(v) else None, "baseline": base,
                    "difference": b.estimate, "interval90": [b.low, b.high], "p_value": b.p_value,
                    "hit_rate": float((v > 0).mean()) if len(v) else None, "base_hit_rate": base_hit,
                    "median": float(np.median(v)) if len(v) else None,
                    "worst_decile": float(np.quantile(v, 0.1)) if len(v) >= 10 else None,
                    "difference_in_up_market": float(v[reg].mean() - base) if reg.sum() >= 10 else None,
                    "difference_in_down_market": float(v[~reg].mean() - base) if (~reg).sum() >= 10 else None,
                    "per_security_mean": {tickers[k]: x for k, x in per_stock.items()},
                }
            results.append(row)
    # direction from discovery; judged on validation and test; BH across every test-period p-value
    q_test = benjamini_hochberg([r["test"]["p_value"] for r in results])
    q_val = benjamini_hochberg([r["validation"]["p_value"] for r in results])
    for r, qt, qv in zip(results, q_test, q_val, strict=True):
        d = r["discovery"]["difference"]
        sign = 0 if not np.isfinite(d) else (1 if d > 0 else -1)
        r["expected_sign"] = sign
        r["q_validation"], r["q_test"] = qv, qt
        enough = all(r[p]["firings"] >= MIN_FIRINGS for p in PERIODS)
        same = [np.sign(r[p]["difference"]) == sign for p in ("validation", "test")]
        stocks_agree = [np.sign(x - r["test"]["baseline"]) == sign
                        for x in r["test"]["per_security_mean"].values()]
        r["test_breadth"] = float(np.mean(stocks_agree)) if stocks_agree else None
        if not enough:
            r["verdict"] = "insufficient evidence"
        elif not all(same):
            r["verdict"] = "rejected (did not repeat)"
        elif qt <= FDR and qv <= FDR:
            r["verdict"] = "supported"
        elif qt <= FDR or qv <= FDR:
            r["verdict"] = "provisional (repeated; significant in one later period)"
        else:
            r["verdict"] = "provisional (repeated; not significant)"
    print("\nSIGNAL TESTS (difference = mean net excess vs the period's base, log; * = q<=0.10)")
    for r in sorted(results, key=lambda x: (x["horizon"], x["signal"])):
        def f(p: str, r: dict[str, Any] = r) -> str:
            x = r[p]
            return f"{x['difference']:+.4f}({x['firings']})" if x["firings"] else "   -   "
        star = "*" if r["q_test"] <= FDR else " "
        print(f"  h={r['horizon']:2d} {r['signal']:36s} disc {f('discovery')} val {f('validation')} "
              f"test {f('test')}{star} breadth {r['test_breadth'] if r['test_breadth'] is None else round(r['test_breadth'], 2)} -> {r['verdict']}")

    # ---------------- 3b. robustness of every signal that repeated and was significant somewhere
    LIMIT_DAY = 0.09                           # an entry-day move this large is at or near EGX's daily limit
    robustness: dict[str, Any] = {}
    for r in results:
        if not (r["q_test"] <= FDR or r["q_validation"] <= FDR) or r["verdict"].startswith("rejected"):
            continue
        h, name = r["horizon"], r["signal"]
        late = {i: forward_excess(a, market, h, COST) for i, a in stocks.items()}
        for variant in ("no entry on a limit-sized day", "enter one session later"):
            for p in ("validation", "test"):
                vals, clus = [], []
                for i, a in stocks.items():
                    fired = signals[i][name] & (period == p)
                    for t in sample_firings(fired, fwd[h][i], h):
                        if variant.startswith("no entry"):
                            if t + 1 < len(grid) and abs(a.close[t + 1] / a.close[t] - 1) >= LIMIT_DAY:
                                continue
                            x = fwd[h][i][t]
                        else:
                            x = late[i][t + 1] if t + 1 < len(grid) else np.nan
                        if np.isfinite(x):
                            vals.append(x)
                            clus.append(int(month[t]))
                b = cluster_bootstrap(np.asarray(vals), clus, base_cache[(h, p)][0])
                robustness[f"{name}|h{h}|{variant}|{p}"] = {"firings": len(vals), "difference": b.estimate,
                                                           "interval90": [b.low, b.high], "p_value": b.p_value}
    print("\nROBUSTNESS (signals that repeated and were significant in at least one later period)")
    for k, v in robustness.items():
        print(f"  {k:70s} n={v['firings']:5d} diff {v['difference']:+.4f} "
              f"[{v['interval90'][0]:+.4f}, {v['interval90'][1]:+.4f}] p {v['p_value']:.3f}")

    # ---------------- 4. did a signal fire before the moves? (lift over any window)
    lead: dict[str, Any] = {}
    company = cat.filter((pl.col("horizon") == 20) & pl.col("carried_by").is_in(["company", "mixed"]))  # own moves only
    pos = {d: k for k, d in enumerate(grid)}
    for name in names:
        for direction in ("up", "down"):
            moves = company.filter(pl.col("direction") == direction)
            hits = 0
            for i, s in moves.select(["isin", "start"]).iter_rows():
                k = pos[s]
                hits += bool(signals[i][name][max(0, k - LEAD): k + 1].any())
            anywhere = []
            for i in stocks:
                sig = signals[i][name]
                live = np.flatnonzero(stocks[i].traded)
                if len(live) < 300:
                    continue
                win = np.convolve(sig.astype(float), np.ones(LEAD + 1), mode="full")[: len(sig)] > 0
                anywhere.append(float(win[live[250]:].mean()))
            base = float(np.mean(anywhere)) if anywhere else float("nan")
            rate = hits / moves.height if moves.height else float("nan")
            lead[f"{name}|{direction}"] = {"moves": moves.height, "fired_before": hits, "rate": rate,
                                          "any_window_rate": base, "lift": rate / base if base else None}
    print(f"\nWARNING BEFORE 20-SESSION COMPANY/MIXED MOVES (fired in the {LEAD} sessions before the start)")
    for k, v in sorted(lead.items(), key=lambda kv: -(kv[1]["lift"] or 0))[:12]:
        print(f"  {k:45s} {v['fired_before']:3d}/{v['moves']:3d} = {v['rate']:.2f} vs any window "
              f"{v['any_window_rate']:.2f}  lift {v['lift']:.2f}")

    # ---------------- 5. the market itself: monthly EGX 30, macro lagged to when it was known
    month_end = [k for k in range(len(grid) - 1) if grid[k].month != grid[k + 1].month]
    mret = np.diff(np.log(market[month_end]))
    m_days = [grid[k] for k in month_end[1:]]
    fx_m = np.diff(np.log(fx_grid[month_end]))
    tb = _macro("EGY_TBILL_YIELD")
    cpi = _macro("EGY_CPI_ALL_IX")

    def monthly(series: dict[date, float], d: date, lag: int) -> float:
        y, m = d.year, d.month - lag
        while m <= 0:
            y, m = y - 1, m + 12
        hit = [v for k, v in series.items() if k.year == y and k.month == m]
        return hit[-1] if hit else float("nan")

    rows = []
    for k in range(1, len(mret)):
        d = m_days[k - 1]                                   # information as of this month end
        rows.append({
            "month": d, "next_return": mret[k], "this_return": mret[k - 1],
            "fx_change": fx_m[k - 1],
            "tbill_change": monthly(tb, d, 1) - monthly(tb, d, 2),   # last month's auction, known now
            "cpi_yoy": math.log(monthly(cpi, d, 1) / monthly(cpi, d, 13)) if monthly(cpi, d, 13) else float("nan"),
            "bull": bool(bull[month_end[k]]),
            "mom12": math.log(market[month_end[k]] / market[month_end[max(0, k - 12)]]) if k >= 12 else float("nan"),
        })
    mdf = pl.DataFrame(rows)
    macro_tests: dict[str, Any] = {}
    for col, rule in (("bull", lambda x: x), ("fx_change", lambda x: x >= 0.03),
                      ("tbill_change", lambda x: x >= 1.0), ("tbill_change_cut", None),
                      ("cpi_yoy", lambda x: x >= 0.20), ("mom12", lambda x: x > 0),
                      ("this_return", lambda x: x > 0)):
        for p, (lo, hi) in PERIODS.items():
            sub = mdf.filter((pl.col("month") >= lo) & (pl.col("month") <= hi))
            src = "tbill_change" if col == "tbill_change_cut" else col
            vals = sub[src].to_numpy()
            nxt = sub["next_return"].to_numpy()
            if col == "tbill_change_cut":
                on = np.where(np.isfinite(vals), vals <= -1.0, False)
            else:
                on = np.array([bool(rule(x)) if np.isfinite(x) else False for x in vals])  # type: ignore[misc]
            months = np.array([d.year * 12 + d.month for d in sub["month"].to_list()])
            b = cluster_bootstrap(nxt[on], months[on], float(np.mean(nxt))) if on.sum() >= 2 else None
            macro_tests[f"{col}|{p}"] = {"months_on": int(on.sum()), "months": len(nxt),
                                        "mean_next_on": float(nxt[on].mean()) if on.any() else None,
                                        "mean_next_all": float(np.mean(nxt)) if len(nxt) else None,
                                        "difference": b.estimate if b else None, "p_value": b.p_value if b else None}
    print("\nMARKET TIMING (EGX 30 next-month log return when the condition held, vs all months)")
    for k, v in macro_tests.items():
        if v["difference"] is not None:
            print(f"  {k:28s} on {v['months_on']:3d}/{v['months']:3d}  diff {v['difference']:+.4f}  p {v['p_value']:.3f}")
    contemporaneous = {}
    full = mdf.filter(pl.col("fx_change").is_not_nan() & pl.col("tbill_change").is_not_nan())
    for col in ("fx_change", "tbill_change", "cpi_yoy"):
        x = full[col].to_numpy()
        y = full["this_return"].to_numpy()
        ok = np.isfinite(x) & np.isfinite(y)
        contemporaneous[col] = float(np.corrcoef(x[ok], y[ok])[0, 1]) if ok.sum() > 10 else None
    print("  same-month correlation with the EGX 30 return:", {k: round(v, 3) if v else v for k, v in contemporaneous.items()})

    OUT.joinpath("market_drivers.json").write_text(json.dumps({
        "run": str(date.today()), "grid": [str(grid[0]), str(grid[-1])], "cost": COST,
        "periods": {k: [str(a), str(b)] for k, (a, b) in PERIODS.items()},
        "coverage": coverage, "moves_by_class": by_class.to_dicts(), "decomposition": decomposition,
        "signals": results, "robustness": robustness, "lead": lead, "market_timing": macro_tests, "contemporaneous": contemporaneous,
    }, default=str, indent=1), encoding="utf-8")
    print(f"\nwritten: {OUT / 'market_drivers.json'}, {OUT / 'move_catalogue.parquet'} (private)")


if __name__ == "__main__":
    main()
