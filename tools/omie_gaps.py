"""S23: performance gaps, move episodes, recurring pre-move patterns and today's analogs.

    .venv/bin/python tools/omie_gaps.py scan        # today's gaps vs EGX30 TR, the market, sector, T-bills
    .venv/bin/python tools/omie_gaps.py episodes    # big relative moves since 2019, with pre-move conditions
    .venv/bin/python tools/omie_gaps.py panel       # quarterly features only (no outcomes)
    .venv/bin/python tools/omie_gaps.py test --run  # the registered S23 test, once
    .venv/bin/python tools/omie_gaps.py analogs     # today's stocks against past quarters

Rules: docs/research/atlas/s23_patterns_prereg.md; maths in ``trader.gaps``; fundamentals from
``trader.fundamental_score`` as known on each date. Research only (ADR 0054). No network.
Outputs (private) in egx_data/research/s23/.
"""

from __future__ import annotations

import bisect
import math
import sys
from collections import Counter
from dataclasses import dataclass, field
from datetime import date
from functools import cache
from itertools import combinations
from pathlib import Path
from typing import Any

import numpy as np
import polars as pl

ROOT = Path(__file__).resolve().parent.parent
S = ROOT / "egx_data" / "silver"
OUT = ROOT / "egx_data" / "research" / "s23"
sys.path[:0] = [str(ROOT / "packages" / "trader" / "src"), str(ROOT / "packages" / "warehouse" / "src"),
                str(ROOT / "tools")]

from trader.discovery import cluster_bootstrap  # noqa: E402
from trader.fundamental_score import score_companies  # noqa: E402
from trader.gaps import LOOKBACKS, PRICE_FEATURES, action_factors, bh_qvalues, glitches, episodes, ew_index, price_features, window_return  # noqa: E402
from trader.paper import fx_on  # noqa: E402
from trader.value_quality import with_dividends  # noqa: E402
from warehouse.currency import egp_per_usd, quote_currencies  # noqa: E402

START = date(2019, 1, 1)
SEAM = 0.01
H = 63
COST, COST_HIGH = 0.012, 0.020
FEATURES = ("value", "quality", "safety", *PRICE_FEATURES)
SPLIT = date(2023, 1, 1)
LAST_FORMATION = date(2026, 6, 30)
MIN_DISC, MIN_STOCKS, MIN_TEST, Q = 40, 15, 30, 0.10


@dataclass
class Market:
    grid: list[date]
    isins: list[str]
    tickers: dict[str, str]
    sectors: dict[str, str]
    tr: np.ndarray          # total-return closes in EGP, carried forward
    raw: np.ndarray         # price closes in EGP, carried forward
    traded: np.ndarray
    value: np.ndarray       # EGP traded, 0 when not traded
    ew: np.ndarray
    egx30_tr: np.ndarray
    tbill: np.ndarray
    sector_ew: dict[str, np.ndarray]
    note: str
    egx_ewi: dict[str, np.ndarray] = field(default_factory=dict)   # EGX70/EGX100 EWI, PRICE indices (no dividends)


@cache
def load() -> Market:
    mub = (pl.read_parquet(S / "mubasher_daily" / "mubasher_daily.parquet",
                           columns=["isin", "ticker", "trade_date", "close", "high", "low", "turnover", "previous_close"])
           .filter(pl.col("trade_date") >= START).drop_nulls(["close"]).filter(pl.col("close") > 0)
           .rename({"previous_close": "prev_close"}))
    eod = (pl.read_parquet(S / "eod_prices" / "eod_prices.parquet",
                           columns=["isin", "ticker", "session", "close", "high", "low", "value", "traded", "prev_close"])
           .filter(pl.col("traded") & (pl.col("close") > 0))
           .rename({"session": "trade_date", "value": "turnover"}).drop("traded"))
    last = mub.group_by("isin").agg(pl.col("trade_date").max().alias("end"))
    shared = (mub.join(eod.select("isin", "trade_date", pl.col("close").alias("c2")), on=["isin", "trade_date"])
              .sort("trade_date").group_by("isin").last())
    ok = set(shared.filter((pl.col("c2") / pl.col("close") - 1).abs() <= SEAM)["isin"].to_list())
    tail = (eod.join(last, on="isin").filter((pl.col("trade_date") > pl.col("end")) & pl.col("isin").is_in(list(ok)))
            .drop("end"))
    new = eod.filter(~pl.col("isin").is_in(mub["isin"].unique().to_list()) & (pl.col("trade_date") >= START))
    daily = pl.concat([mub, tail.select(mub.columns), new.select(mub.columns)])
    daily = adjust_actions(daily)
    tr_raw = daily.with_columns(pl.col("close").alias("raw"))
    tr = with_dividends(tr_raw, pl.read_parquet(S / "total_returns" / "total_return_daily.parquet",
                                                columns=["isin", "trade_date", "close", "dividend"]))
    bad = (pl.read_parquet(sorted((S / "price_checks").glob("d2_prints_*.parquet"))[-1])
           .filter(pl.col("verdict").is_in(["corrected", "unresolved"])).select("isin", "trade_date").unique()
           .with_columns(pl.lit(True).alias("bad")))
    tr = tr.join(bad, on=["isin", "trade_date"], how="left").filter(pl.col("bad").is_null()).drop("bad")
    idx = pl.read_parquet(S / "index_daily" / "index_daily.parquet")
    rates = egp_per_usd(idx)
    usd = {k for k, v in quote_currencies(ROOT / "egx_data").items() if v == "USD"}
    grid = sorted(idx.filter((pl.col("index_name") == "CASE30") & (pl.col("trade_date") >= START))["trade_date"].to_list())
    pos = {d: i for i, d in enumerate(grid)}
    isins = sorted(tr["isin"].unique().to_list())
    row = {i: k for k, i in enumerate(isins)}
    n, m = len(isins), len(grid)
    trm, raw, value = np.full((n, m), np.nan), np.full((n, m), np.nan), np.zeros((n, m))
    traded = np.zeros((n, m), dtype=bool)
    tickers: dict[str, str] = {}
    for isin, tk, d, c, r, v in tr.select("isin", "ticker", "trade_date", "close", "raw", "turnover").iter_rows():
        j = pos.get(d)
        if j is None:
            continue
        fx = (fx_on(rates, d) if isin in usd else 1.0)
        if fx is None:
            continue
        k = row[isin]
        trm[k, j], raw[k, j], value[k, j], traded[k, j] = c * fx, r * fx, float(v or 0.0), True
        tickers[isin] = tk or tickers.get(isin, isin)
    for a in (trm, raw):
        for j in range(1, m):
            gap = np.isnan(a[:, j])
            a[gap, j] = a[gap, j - 1]
    ew = ew_index(trm, traded)
    e30 = dict(idx.filter(pl.col("index_name") == "EGX30_TR").select("trade_date", "close").iter_rows())
    egx30 = np.array([e30.get(d, np.nan) for d in grid], dtype=float)
    for j in range(1, m):
        if np.isnan(egx30[j]):
            egx30[j] = egx30[j - 1]
    tb = pl.read_csv(ROOT / "egx_data" / "reference" / "tbill_monthly.csv")
    monthly = dict(zip(tb["month"].to_list(), tb["return_net"].to_list()))
    per_month = Counter(d.strftime("%Y-%m") for d in grid)
    tbill = np.ones(m)
    for j in range(1, m):
        key = grid[j].strftime("%Y-%m")
        r = float(monthly.get(key) or monthly[max(monthly)])        # shortcut: last month's yield carried after the file ends
        tbill[j] = tbill[j - 1] * (1 + r) ** (1 / per_month[key])
    sectors = dict(pl.read_parquet(S / "stock_info_history" / "stock_info_history.parquet", columns=["isin", "sector", "trade_date"])
                   .sort("trade_date").group_by("isin").last().select("isin", "sector").iter_rows())
    sector_ew = {}
    for sec in {sectors.get(i) for i in isins} - {None}:
        rows = [row[i] for i in isins if sectors.get(i) == sec]
        if len(rows) >= 4:
            sector_ew[str(sec)] = ew_index(trm[rows], traded[rows])
    note = (f"{n} stocks, {grid[0]} to {grid[-1]}; Mubasher then EGX nightly ({len(ok)} joined at the seam; "
            f"{len(ACTIONS)} stocks back-adjusted for splits/bonus issues, {sum(x for _, x in GLITCHES)} one-day "
            "glitches dropped); "
            "survivors only; dollar listings in EGP")
    return Market(grid, isins, tickers, {i: str(sectors.get(i) or "") for i in isins}, trm, raw, traded, value,
                  ew, egx30, tbill, sector_ew, note, _ewi(grid))


def _ewi(grid: list[date]) -> dict[str, np.ndarray]:
    """EGX70 EWI (2017-) and EGX100 EWI (2020-05-) from TradingView's EGX bars, checked against EGX's own
    closes on 2026-12-07 (egx_data/silver/index_tv). NaN before an index's first bar, carried forward after."""
    path = S / "index_tv" / "index_tv.parquet"
    if not path.exists():
        return {}
    tv = pl.read_parquet(path)
    out = {}
    for name, key in (("EGX70EWI", "egx70"), ("EGX100EWI", "egx100")):
        closes = dict(tv.filter(pl.col("index_name") == name).select("trade_date", "close").iter_rows())
        a = np.array([closes.get(d, np.nan) for d in grid], dtype=float)
        for j in range(1, len(a)):
            if np.isnan(a[j]) and not np.isnan(a[j - 1]):
                a[j] = a[j - 1]
        out[key] = a
    return out


def adjust_actions(daily: pl.DataFrame) -> pl.DataFrame:
    """Drop one-session glitches, then back-adjust for splits and bonus issues shown by the
    exchange's adjusted previous close (Mubasher's and EGX's), ``trader.gaps``. Found 2026-12-07:
    Mubasher's history is not fully adjusted (87 raw action jumps on 70 stocks since 2019)."""
    divs = (pl.read_parquet(S / "total_returns" / "total_return_daily.parquet", columns=["isin", "trade_date", "dividend"])
            .filter(pl.col("dividend") > 0))
    daily = daily.join(divs, on=["isin", "trade_date"], how="left").sort("isin", "trade_date")
    parts, found = [], []
    for (isin,), g in daily.group_by("isin", maintain_order=True):
        bad = glitches(g["close"].to_list())
        if any(bad):
            GLITCHES.append((str(isin), sum(bad)))
            g = g.filter(~pl.Series(bad))
        f = action_factors(g["close"].to_list(), g["prev_close"].to_list(), g["dividend"].fill_null(0.0).to_list())
        if any(x != 1.0 for x in f):
            found.append(str(isin))
        parts.append(g.with_columns(pl.Series("_f", f)).with_columns([pl.col(c) * pl.col("_f") for c in ("close", "high", "low")]))
    ACTIONS.extend(found)
    return pl.concat(parts).drop("_f", "dividend", "prev_close")


ACTIONS: list[str] = []
GLITCHES: list[tuple[str, int]] = []


def _ret(series: np.ndarray, i0: int, i1: int, traded: np.ndarray | None = None) -> float | None:
    return window_return(series, i0, i1, traded)


def scan() -> pl.DataFrame:
    mk = load()
    t = len(mk.grid) - 1
    ytd = bisect.bisect_left(mk.grid, date(mk.grid[t].year, 1, 1)) - 1
    rows = []
    for k, isin in enumerate(mk.isins):
        if not mk.traded[k, max(0, t - 9): t + 1].any():
            continue                                           # no trade in the last 10 sessions
        sec = mk.sectors[isin]
        r: dict[str, Any] = {"isin": isin, "ticker": mk.tickers.get(isin), "sector": sec}
        lookbacks: dict[str, int] = {**LOOKBACKS, "ytd": t - ytd}
        for name, back in lookbacks.items():
            i0 = t - back
            s = _ret(mk.tr[k], i0, t, mk.traded[k])
            r[f"tr_{name}"] = s
            r[f"price_{name}"] = _ret(mk.raw[k], i0, t, mk.traded[k])
            for b, series in (("egx30", mk.egx30_tr), ("market", mk.ew), ("tbill", mk.tbill),
                              ("sector", mk.sector_ew.get(sec)), ("egx70", mk.egx_ewi.get("egx70")),
                              ("egx100", mk.egx_ewi.get("egx100"))):
                bm = None if series is None else _ret(series, i0, t)
                r[f"gap_{name}_{b}"] = None if s is None or bm is None else s - bm
        f = price_features(mk.tr[k], mk.traded[k], mk.value[k], mk.ew, t)
        seg = mk.tr[k, max(0, t - 249): t + 1]
        seg = seg[np.isfinite(seg)]
        r["max_drawdown_1y"] = float((seg / np.maximum.accumulate(seg) - 1).min()) if len(seg) else None
        med = float(np.median(mk.value[k, max(0, t - 59): t + 1]))
        r |= {"vol_60": f["vol_60"], "median_value_60": med, "capacity_egp": 0.1 * med}
        rows.append(r)
    return pl.DataFrame(rows, infer_schema_length=None)


# --------------------------------------------------------------------------- features at dates

@cache
def engine(t: date) -> dict[str, tuple[float | None, float | None, float | None]]:
    """ISIN -> (value, quality, safety) pillar percentiles as known on ``t`` (ranked companies only)."""
    import omie_fundamentals as f

    mub_end = pl.read_parquet(S / "mubasher_daily" / "mubasher_daily.parquet", columns=["trade_date"])["trade_date"].max()
    history = not (isinstance(mub_end, date) and t > mub_end)        # after Mubasher ends: EGX stock-info
    return {s.isin: (s.value, s.quality, s.safety)
            for s in score_companies(f.companies(t, history=history)) if s.status == "ranked"}


def features(mk: Market, j: int, use_engine_date: date | None = None) -> dict[str, dict[str, float | None]]:
    """ISIN -> the eight features on grid session j (engine as of ``use_engine_date`` or that session)."""
    eng = engine(use_engine_date or mk.grid[j])
    out = {}
    for k, isin in enumerate(mk.isins):
        if not np.isfinite(mk.tr[k, j]) or not mk.traded[k, max(0, j - 9): j + 1].any():
            continue
        v, q, s = eng.get(isin, (None, None, None))
        out[isin] = {"value": v, "quality": q, "safety": s,
                     **price_features(mk.tr[k], mk.traded[k], mk.value[k], mk.ew, j)}
    return out


def quarter_ends(mk: Market) -> list[int]:
    out = []
    for j in range(len(mk.grid) - 1):
        if (mk.grid[j].month - 1) // 3 != (mk.grid[j + 1].month - 1) // 3 or mk.grid[j].year != mk.grid[j + 1].year:
            out.append(j)
    return [j for j in out if date(2019, 10, 1) <= mk.grid[j] <= LAST_FORMATION]


def terciles(values: dict[str, float | None]) -> dict[str, int]:
    """ISIN -> 0 (low), 1 (mid), 2 (high) among the present values on one date."""
    present = sorted((v, k) for k, v in values.items() if v is not None and math.isfinite(v))
    n = len(present)
    return {k: min(2, (3 * i) // n) for i, (_, k) in enumerate(present)} if n >= 9 else {}


def panel(with_outcomes: bool = False) -> pl.DataFrame:
    mk = load()
    rows = []
    for j in quarter_ends(mk):
        feats = features(mk, j)
        cuts = {f: terciles({i: x[f] for i, x in feats.items()}) for f in FEATURES}
        pct = {f: _pcts({i: x[f] for i, x in feats.items()}) for f in FEATURES}
        for isin, x in feats.items():
            k = mk.isins.index(isin)
            r: dict[str, Any] = {"isin": isin, "ticker": mk.tickers.get(isin), "sector": mk.sectors[isin],
                                 "date": mk.grid[j], **{f: x[f] for f in FEATURES},
                                 **{f"t_{f}": cuts[f].get(isin) for f in FEATURES},
                                 **{f"p_{f}": pct[f].get(isin) for f in FEATURES}}
            if with_outcomes:
                e0, e1 = j + 1, j + 1 + H
                s, m = _ret(mk.tr[k], e0, e1, mk.traded[k]), _ret(mk.ew, e0, e1)
                r["gross"] = None if s is None or m is None else s - m
                r["net"] = None if r["gross"] is None else r["gross"] - COST
                path = mk.tr[k, e0: e1 + 1] / mk.ew[e0: e1 + 1]
                r["mae"] = float(np.nanmin(path / path[0]) - 1) if e1 < len(mk.grid) and np.isfinite(path[0]) else None
            rows.append(r)
    return pl.DataFrame(rows, infer_schema_length=None)


def _pcts(values: dict[str, float | None]) -> dict[str, float]:
    present = sorted((v, k) for k, v in values.items() if v is not None and math.isfinite(v))
    n = len(present)
    return {k: (i / (n - 1) if n > 1 else 0.5) for i, (_, k) in enumerate(present)}


# --------------------------------------------------------------------------- the registered test

def patterns() -> list[tuple[tuple[str, int], ...]]:
    out: list[tuple[tuple[str, int], ...]] = [((f, b),) for f in FEATURES for b in range(3)]
    out += [((f, a), (g, b)) for f, g in combinations(FEATURES, 2) for a in range(3) for b in range(3)]
    return out


def _mask(df: pl.DataFrame, pat: tuple[tuple[str, int], ...]) -> pl.Expr:
    e = pl.lit(True)
    for f, b in pat:
        e = e & (pl.col(f"t_{f}") == b)
    return e


def _name(pat: tuple[tuple[str, int], ...]) -> str:
    return " & ".join(f"{f} {('low', 'mid', 'high')[b]}" for f, b in pat)


def _stats(x: pl.DataFrame, col: str) -> dict[str, Any]:
    v = x[col].drop_nulls().to_numpy()
    if not len(v):
        return {"n": 0}
    q = np.quantile(v, [0.1, 0.25, 0.5, 0.75, 0.9])
    top5 = np.sort(v)[-5:].sum() / v.sum() if v.sum() > 0 else None
    clusters = [d.toordinal() for d in x.filter(pl.col(col).is_not_null())["date"].to_list()]
    b = cluster_bootstrap(v, clusters, 0.0, seed=23)
    return {"n": len(v), "stocks": x.filter(pl.col(col).is_not_null())["isin"].n_unique(), "mean": float(v.mean()),
            "median": float(q[2]), "q10": float(q[0]), "q25": float(q[1]), "q75": float(q[3]), "q90": float(q[4]),
            "positive": float((v > 0).mean()), "top5_share": top5, "low": b.low, "high": b.high, "p": b.p_value}


def test(run: bool) -> int:
    df = panel(with_outcomes=run)
    OUT.mkdir(parents=True, exist_ok=True)
    if not run:
        df.write_parquet(OUT / "panel_features_v1.parquet")
        print(f"panel: {df.height} stock-quarters, {df['isin'].n_unique()} stocks, {df['date'].n_unique()} quarters "
              f"(features only; outcomes not computed)")
        return 0
    df.write_parquet(OUT / "panel_v1.parquet")
    disc, test_ = df.filter(pl.col("date") < SPLIT), df.filter(pl.col("date") >= SPLIT)
    print(f"panel {df.height} obs; discovery {disc.height} ({disc['date'].n_unique()} quarters), "
          f"test {test_.height} ({test_['date'].n_unique()} quarters)")
    print(f"all obs: mean net {np.nanmean(df['net'].to_numpy(allow_copy=True).astype(float)):+.2%}, "
          f"mean gross {np.nanmean(df['gross'].to_numpy(allow_copy=True).astype(float)):+.2%}")
    rows = []
    for pat in patterns():
        x = disc.filter(_mask(disc, pat))
        sn, sg = _stats(x, "net"), _stats(x, "gross")
        rows.append({"pattern": _name(pat), "pat": pat, "n": sn["n"], "stocks": sn.get("stocks", 0),
                     "net": sn.get("mean"), "p_net": sn.get("p", 1.0), "gross": sg.get("mean"), "p_gross": sg.get("p", 1.0)})
    eligible = [r for r in rows if r["n"] >= MIN_DISC and r["stocks"] >= MIN_STOCKS]
    for key in ("net", "gross"):
        qs = bh_qvalues([r[f"p_{key}"] for r in eligible])
        for r, q in zip(eligible, qs, strict=True):
            r[f"q_{key}"] = q
    seek = [r for r in eligible if r["net"] > 0 and r["q_net"] <= Q]
    avoid = [r for r in eligible if r["gross"] < 0 and r["q_gross"] <= Q]
    print(f"patterns: {len(rows)}; with enough discovery data: {len(eligible)}; "
          f"seek survivors {len(seek)}, avoid survivors {len(avoid)}")
    results = []
    for kind, group, col in (("seek", seek, "net"), ("avoid", avoid, "gross")):
        for r in group:
            y = test_.filter(_mask(test_, r["pat"]))
            st = _stats(y, col)
            if st["n"] < MIN_TEST:
                verdict = "INCONCLUSIVE"
            elif kind == "seek":
                verdict = "PASS" if st["mean"] > 0 and st["low"] > 0 and st["median"] > 0 else "FAIL"
            else:
                verdict = "PASS" if st["mean"] < 0 and st["high"] < 0 and st["median"] < 0 else "FAIL"
            results.append({"kind": kind, "pattern": r["pattern"], "disc_n": r["n"], "disc_mean": r[col],
                            "disc_q": r[f"q_{col}"], "verdict": verdict, **{f"test_{k}": v for k, v in st.items()}})
            print(f"{kind:5s} {r['pattern']:45s} disc n={r['n']:4d} {r[col]:+.2%} q={r[f'q_{col}']:.3f} | test n={st['n']:4d} "
                  + (f"mean {st['mean']:+.2%} [{st['low']:+.2%}, {st['high']:+.2%}] median {st['median']:+.2%}"
                     if st["n"] else "") + f" -> {verdict}")
    pl.DataFrame([{k: v for k, v in r.items() if k != "pat"} for r in rows], infer_schema_length=None).write_parquet(
        OUT / "discovery_v1.parquet")
    if results:
        pl.DataFrame(results, infer_schema_length=None).write_parquet(OUT / "test_v1.parquet")
    print(f"RESULT: {sum(r['verdict'] == 'PASS' for r in results)} pattern(s) pass; "
          f"tests counted: {len(eligible)} discovery + {len(results)} test")
    return 0


# --------------------------------------------------------------------------- episodes and analogs

def episode_table() -> pl.DataFrame:
    mk = load()
    rows = []
    month_ends = [j for j in range(len(mk.grid) - 1) if mk.grid[j].month != mk.grid[j + 1].month]
    for k, isin in enumerate(mk.isins):
        for h, thr in ((63, 0.40), (250, 0.80)):
            for e in episodes(mk.tr[k], mk.traded[k], mk.ew, h, thr):
                prior = [j for j in month_ends if j <= e.start]
                feats = features(mk, e.start, mk.grid[prior[-1]] if prior else mk.grid[e.start])
                x = feats.get(isin, {})
                sec = mk.sectors[isin]
                after = min(e.end + 63, len(mk.grid) - 1)
                path = mk.tr[k, e.start: e.end + 1] / mk.ew[e.start: e.end + 1]
                path = path / path[0]
                rows.append({
                    "isin": isin, "ticker": mk.tickers.get(isin), "sector": sec, "horizon": h,
                    "kind": "winner" if e.relative > 0 else "loser",
                    "start": mk.grid[e.start], "end": mk.grid[e.end],
                    "stock_tr": _ret(mk.tr[k], e.start, e.end), "stock_price": _ret(mk.raw[k], e.start, e.end),
                    "market": _ret(mk.ew, e.start, e.end), "egx30_tr": _ret(mk.egx30_tr, e.start, e.end),
                    "sector_ew": _ret(mk.sector_ew[sec], e.start, e.end) if sec in mk.sector_ew else None,
                    "tbill": _ret(mk.tbill, e.start, e.end), "relative": e.relative,
                    "mfe": float(np.nanmax(path) - 1), "mae": float(np.nanmin(path) - 1),
                    "after_63": (_ret(mk.tr[k], e.end, after) if after > e.end else None),
                    "after_63_rel": (None if after <= e.end else
                                     (mk.tr[k, after] / mk.ew[after]) / (mk.tr[k, e.end] / mk.ew[e.end]) - 1),
                    "value_before": float(np.median(mk.value[k, max(0, e.start - 59): e.start + 1])),
                    "value_during": float(np.median(mk.value[k, e.start: e.end + 1])),
                    **{f"pre_{f}": x.get(f) for f in FEATURES}})
    return pl.DataFrame(rows, infer_schema_length=None)


def analogs(k_near: int = 25) -> pl.DataFrame:
    mk = load()
    hist = pl.read_parquet(OUT / "panel_v1.parquet").filter(pl.col("net").is_not_null())
    t = len(mk.grid) - 1
    now = features(mk, t)
    pct = {f: _pcts({i: x[f] for i, x in now.items()}) for f in FEATURES}
    cols = [f"p_{f}" for f in FEATURES]
    hmat = hist.select(cols).to_numpy().astype(float)
    rows = []
    for isin in now:
        v = np.array([pct[f].get(isin, np.nan) for f in FEATURES])
        have = np.isfinite(v)
        if have.sum() < 5:
            continue
        ok = np.isfinite(hmat[:, have]).all(axis=1)
        d = np.full(len(hmat), np.inf)
        d[ok] = np.sqrt(((hmat[ok][:, have] - v[have]) ** 2).sum(axis=1) * (len(FEATURES) / have.sum()))
        order = np.argsort(d)
        picked, per = [], Counter[str]()
        for i in order:
            if not math.isfinite(d[i]):
                break
            s = str(hist["isin"][int(i)])
            if per[s] >= 2 or s == isin:
                continue
            per[s] += 1
            picked.append(int(i))
            if len(picked) == k_near:
                break
        if len(picked) < 10:
            continue
        sel = hist[picked]
        net = sel["net"].to_numpy()
        rows.append({"isin": isin, "ticker": mk.tickers.get(isin), "sector": mk.sectors[isin], "date": mk.grid[t],
                     **{f: now[isin][f] for f in FEATURES},
                     "similarity": float(1 - d[picked].mean() / math.sqrt(len(FEATURES))),
                     "analogs": len(picked), "analog_stocks": sel["isin"].n_unique(),
                     "median_net": float(np.median(net)), "q10_net": float(np.quantile(net, 0.1)),
                     "q90_net": float(np.quantile(net, 0.9)), "share_positive": float((net > 0).mean()),
                     "median_mae": float(np.nanmedian(sel["mae"].to_numpy().astype(float))),
                     "nearest": ", ".join(f"{a} {b:%Y-%m}" for a, b in zip(sel["ticker"].to_list()[:5],
                                                                          sel["date"].to_list()[:5], strict=True))})
    return pl.DataFrame(rows, infer_schema_length=None)


def main(argv: list[str]) -> int:
    cmd = argv[0] if argv else "scan"
    OUT.mkdir(parents=True, exist_ok=True)
    mk = load()
    print(mk.note)
    if cmd == "scan":
        df = scan()
        df.write_parquet(OUT / f"gaps_{mk.grid[-1]}.parquet")
        for col, title in (("gap_3m_market", "3 months vs the market"), ("gap_1y_market", "1 year vs the market")):
            top = df.drop_nulls(col).sort(col, descending=True)
            print(f"\n{title}: best and worst (total return, EGP)")
            for r in pl.concat([top.head(8), top.tail(8)]).iter_rows(named=True):
                print(f"  {r['ticker']:6s} {r['sector'][:22]:22s} stock {r[col.replace('gap', 'tr').replace('_market', '')]:+7.1%} "
                      f"gap {r[col]:+7.1%}  vs EGX30 TR {r[col.replace('market', 'egx30')] or 0:+7.1%}  "
                      f"capacity EGP {r['capacity_egp'] / 1e3:,.0f}k/day")
    elif cmd == "episodes":
        df = episode_table()
        df.write_parquet(OUT / "episodes_v1.parquet")
        print(df.group_by("horizon", "kind").agg(pl.len(), pl.col("isin").n_unique().alias("stocks"),
                                                 pl.col("relative").median()).sort("horizon", "kind"))
    elif cmd == "panel":
        return test(run=False)
    elif cmd == "test":
        return test(run="--run" in argv)
    elif cmd == "analogs":
        df = analogs()
        df.write_parquet(OUT / f"analogs_{mk.grid[-1]}.parquet")
        print(df.sort("median_net", descending=True).select("ticker", "similarity", "analog_stocks", "median_net",
                                                           "q10_net", "q90_net", "share_positive", "nearest").head(15))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
