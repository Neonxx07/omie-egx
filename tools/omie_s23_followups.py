"""S23 follow-ups (owner brief 2026-12-07, autonomous session): EXPLORATORY.

    .venv/bin/python tools/omie_s23_followups.py audit       # the four avoid patterns, in depth
    .venv/bin/python tools/omie_s23_followups.py reversals   # what follows the top 5/10/20% three-month gainers
    .venv/bin/python tools/omie_s23_followups.py valuation   # loss risk by value, value x quality, kinds of "expensive"
    .venv/bin/python tools/omie_s23_followups.py earnings    # price and volume around results announcements

Every number here comes from 2019-2026 data S23 has already looked at (its 2023-2026 test included):
**none of it is a new out-of-sample result**. A finding becomes evidence only through the forward
journal. No new pattern search: each study answers one question the owner asked, with its measures
fixed in ``docs/research/atlas/s23_followups_2026-12-07.md`` before running.

Market: ``omie_gaps.load()`` (total return in EGP, actions and glitches cleaned). Intervals: 90%,
bootstrap of whole formation dates (``trader.discovery.cluster_bootstrap``, seed 23). "Excess" =
a stock's return minus the equal-weighted market's; "demeaned" = minus the mean of every stock in the
panel on the same date, so a pattern is compared with what else could have been held that quarter.
Outputs (private) in egx_data/research/s23_followups/.
"""

from __future__ import annotations

import bisect
import sys
from datetime import date, datetime
from functools import cache
from pathlib import Path
from typing import Any

import numpy as np
import polars as pl

sys.path.insert(0, str(Path(__file__).resolve().parent))
import omie_gaps as g  # noqa: E402

from trader.discovery import cluster_bootstrap  # noqa: E402
from trader.event_drift import surprise  # noqa: E402
from trader.fundamental_score import score_companies  # noqa: E402
from trader.gaps import independent_runs  # noqa: E402
from warehouse.currency import egp_per_usd, quote_currencies  # noqa: E402

OUT = g.ROOT / "egx_data" / "research" / "s23_followups"
PANEL = g.OUT / "panel_v1.parquet"
HORIZONS = {"1m": 21, "3m": 63, "6m": 126, "12m": 250}
PATTERNS = {
    "value low & quality mid": (("value", 0), ("quality", 1)),
    "value mid & rs_1m low": (("value", 1), ("rs_1m", 0)),
    "quality high & rs_1m low": (("quality", 2), ("rs_1m", 0)),
    "quality high & off_high low": (("quality", 2), ("off_high", 0)),
}
COSTS = (0.004, 0.012, 0.020)          # fees only (EGP 10k) / realistic / conservative round trip


# --------------------------------------------------------------------------- shared

def ci(values: np.ndarray, dates: list[date]) -> tuple[float, float, float]:
    """Mean and its 90% interval, resampling whole formation dates."""
    b = cluster_bootstrap(values, [d.toordinal() for d in dates], 0.0, seed=23)
    return float(values.mean()), b.low, b.high


def describe(x: pl.DataFrame, col: str) -> dict[str, Any]:
    x = x.filter(pl.col(col).is_not_null())
    v = x[col].to_numpy()
    if len(v) < 2:
        return {"n": len(v)}
    m, lo, hi = ci(v, x["date"].to_list())
    q = np.quantile(v, [0.05, 0.1, 0.25, 0.5, 0.75, 0.9])
    return {"n": len(v), "stocks": x["isin"].n_unique(), "mean": m, "low": lo, "high": hi, "median": float(q[3]),
            "q05": float(q[0]), "q10": float(q[1]), "q25": float(q[2]), "q75": float(q[4]), "q90": float(q[5]),
            "below_0": float((v < 0).mean()), "below_-20": float((v < -0.2).mean())}


def pct(x: Any) -> str:
    return "n/a" if x is None else f"{float(x) * 100:+.1f}%"


def line(name: str, d: dict[str, Any]) -> str:
    if d.get("n", 0) < 2:
        return f"| {name} | {d.get('n', 0)} | – | – | – | – | – | – |"
    return (f"| {name} | {d['n']} | {d['stocks']} | {pct(d['mean'])} [{pct(d['low'])}, {pct(d['high'])}] | "
            f"{pct(d['median'])} | {pct(d['q10'])} | {d['below_0']:.0%} | {d['below_-20']:.0%} |")


HEAD = "| group | n | stocks | mean [90%] | median | 10th pct | share < 0 | share < −20% |\n|---|---|---|---|---|---|---|---|"


@cache
def market_caps() -> pl.DataFrame:
    """Mubasher market value in EGP (dollar listings converted) by ISIN and date."""
    mc = (pl.read_parquet(g.S / "mubasher_daily" / "mubasher_daily.parquet", columns=["isin", "trade_date", "market_cap"])
          .drop_nulls().filter(pl.col("market_cap") > 0).sort("trade_date"))
    usd = {i for i, c in quote_currencies(g.ROOT / "egx_data").items() if c == "USD"}
    if usd:
        fx = egp_per_usd(pl.read_parquet(g.S / "index_daily" / "index_daily.parquet"))
        days = sorted(fx)
        conv = [fx[days[bisect.bisect_right(days, d) - 1]] if i in usd and bisect.bisect_right(days, d) else 1.0
                for i, d in zip(mc["isin"], mc["trade_date"], strict=True)]
        mc = mc.with_columns(pl.col("market_cap") * pl.Series(conv))
    return mc


@cache
def enriched() -> pl.DataFrame:
    """The S23 panel plus size, liquidity, forward paths and the engine's growth pillar on each date."""
    saved = OUT / "enriched.parquet"
    if saved.exists() and saved.stat().st_mtime > PANEL.stat().st_mtime:
        return pl.read_parquet(saved)
    p = _enrich()
    p.write_parquet(saved)
    return p


def _enrich() -> pl.DataFrame:
    mk = g.load()
    p = pl.read_parquet(PANEL)
    rows = []
    for r in p.select("isin", "date").iter_rows():
        k, j = mk.isins.index(r[0]), mk.grid.index(r[1])
        out: dict[str, Any] = {"isin": r[0], "date": r[1],
                               "liquidity": float(np.median(mk.value[k, max(0, j - 59): j + 1])),
                               "rs_3m": _rel(mk, k, j - 63, j)}
        out |= forward(mk, k, j)
        rows.append(out)
    e = pl.DataFrame(rows, infer_schema_length=None)
    mc = market_caps().rename({"trade_date": "date"})
    p = p.join(e, on=["isin", "date"]).sort("date").join_asof(mc, on="date", by="isin", strategy="backward",
                                                               tolerance="10d")
    growth = pl.DataFrame([{"isin": i, "date": d, "growth": gr}
                           for d in p["date"].unique().sort() for i, gr in _growth(d).items()],
                          schema={"isin": pl.String, "date": pl.Date, "growth": pl.Float64})
    p = p.join(growth, on=["isin", "date"], how="left")
    base = p.group_by("date").agg(pl.col("gross").mean().alias("base_gross"))
    p = p.join(base, on="date").with_columns((pl.col("gross") - pl.col("base_gross")).alias("demeaned"))
    for c in ("liquidity", "market_cap", "vol_60"):
        p = p.with_columns(pl.col(c).rank().over("date").truediv(pl.col(c).count().over("date"))
                           .alias(f"p_{c}" if c != "vol_60" else "p_vol"))
    return p.with_columns([(pl.col(f"p_{c}") * 3).floor().clip(0, 2).cast(pl.Int8).alias(f"t3_{c}")
                           for c in ("liquidity", "market_cap", "vol")])


@cache
def _growth(t: date) -> dict[str, float | None]:
    import omie_fundamentals as f
    mub_end = date(2026, 11, 15)
    return {s.isin: s.growth for s in score_companies(f.companies(t, history=t <= mub_end)) if s.status == "ranked"}


def _rel(mk: g.Market, k: int, i0: int, i1: int) -> float | None:
    s, m = g._ret(mk.tr[k], i0, i1, mk.traded[k]), g._ret(mk.ew, i0, i1)
    return None if s is None or m is None else s - m


def forward(mk: g.Market, k: int, j: int) -> dict[str, float | None]:
    """From the session after j: excess vs the market and EGX30 TR, absolute total return, worst drawdown
    of the stock, and the best / worst point of its path against the market (MFE / MAE)."""
    out: dict[str, float | None] = {}
    e0 = j + 1
    for name, h in HORIZONS.items():
        e1 = e0 + h
        s = g._ret(mk.tr[k], e0, e1, mk.traded[k])
        m, x = g._ret(mk.ew, e0, e1), g._ret(mk.egx30_tr, e0, e1)
        out[f"abs_{name}"] = s
        out[f"ex_{name}"] = None if s is None or m is None else s - m
        out[f"ex30_{name}"] = None if s is None or x is None else s - x
        if s is not None and e1 < len(mk.grid):
            path = mk.tr[k, e0: e1 + 1]
            rel = path / mk.ew[e0: e1 + 1]
            rel = rel / rel[0]
            out[f"dd_{name}"] = float((path / np.fmax.accumulate(path) - 1).min())
            out[f"mfe_{name}"], out[f"mae_{name}"] = float(np.nanmax(rel) - 1), float(np.nanmin(rel) - 1)
        else:
            out[f"dd_{name}"] = out[f"mfe_{name}"] = out[f"mae_{name}"] = None
    return out


def member(p: pl.DataFrame, pat: tuple[tuple[str, int], ...]) -> pl.Expr:
    e = pl.lit(True)
    for f, b in pat:
        e = e & (pl.col(f"t_{f}") == b)
    return e


def _period(p: pl.DataFrame, which: str) -> pl.DataFrame:
    return p if which == "all" else p.filter((pl.col("date") < g.SPLIT) if which == "discovery" else
                                             (pl.col("date") >= g.SPLIT))


def _mix(x: pl.DataFrame, col: str) -> str:
    c = x[col].drop_nulls()
    return " / ".join(f"{(c == b).to_numpy().mean():.0%}" for b in range(3)) if len(c) else "n/a"


# --------------------------------------------------------------------------- 1. avoid patterns

def audit() -> list[str]:
    p = enriched().filter(pl.col("gross").is_not_null())
    out = ["## 1. The four avoid patterns\n",
           "Gross excess over the next 63 sessions; *demeaned* = minus the average stock that quarter.\n"]
    for name, pat in PATTERNS.items():
        out.append(f"### {name}\n\n{HEAD}")
        for per in ("discovery", "test", "all"):
            x = _period(p, per)
            m = x.filter(member(x, pat))
            out.append(line(f"{per}: excess", describe(m, "gross")))
            out.append(line(f"{per}: demeaned", describe(m, "demeaned")))
            out.append(line(f"{per}: every stock", describe(x, "gross")))
        m = p.filter(member(p, pat))
        runs = independent_runs(list(zip(m["isin"], m["date"], strict=True)), list(p["date"].unique().sort()))
        d = describe(m, "demeaned")
        out += ["",
                f"* {m.height} observations, {m['isin'].n_unique()} stocks, **{runs} independent runs** "
                "(consecutive quarters of one stock counted once)",
                f"* worst point against the market within the quarter (MAE): median {pct(m['mae'].median())}; "
                f"stock drawdown median {pct(m['dd_3m'].median())}",
                f"* 6 and 12 months later: excess median {pct(m['ex_6m'].median())} / "
                f"{pct(m['ex_12m'].median())}",
                f"* liquidity thirds (low/mid/high): {_mix(m, 't3_liquidity')}; size thirds: {_mix(m, 't3_market_cap')}",
                "* sectors: " + ", ".join(f"{s} {n}" for s, n in m.group_by("sector").len().sort("len", descending=True)
                                          .head(5).iter_rows()),
                ("* gain from switching a matching holding into an average stock, after the switch's round trip "
                 "(cost → gain): " + ", ".join(f"{c:.1%} → {pct(-d['mean'] - c)}" for c in COSTS))
                if d.get("n", 0) > 1 else "",
                ""]
    # overlap and incremental information
    t = p.with_columns([member(p, pat).alias(n) for n, pat in PATTERNS.items()])
    names = list(PATTERNS)
    out.append("### Overlap (all periods; share of the row pattern's observations also in the column's)\n")
    out.append("| | " + " | ".join(names) + " |\n|---|" + "---|" * len(names))
    for a in names:
        na = t.filter(pl.col(a)).height
        out.append(f"| {a} | " + " | ".join(f"{t.filter(pl.col(a) & pl.col(b)).height / na:.0%}" if na else "–"
                                              for b in names) + " |")
    t = t.with_columns(pl.sum_horizontal([pl.col(n).cast(pl.Int8) for n in names]).alias("matches"))
    out.append(f"\n### Incremental: number of patterns matched\n\n{HEAD}")
    for per in ("discovery", "test"):
        x = _period(t, per)
        for k, cond in (("0", pl.col("matches") == 0), ("1", pl.col("matches") == 1), ("2+", pl.col("matches") >= 2)):
            out.append(line(f"{per}: {k} matched, demeaned", describe(x.filter(cond), "demeaned")))
    out.append("")
    t.drop([c for c in t.columns if c.startswith(("abs_", "ex30_", "mfe_"))]).write_parquet(OUT / "audit_panel.parquet")
    return out


# --------------------------------------------------------------------------- 2. post-rally reversals

def reversals() -> list[str]:
    p = enriched().filter(pl.col("rs_3m").is_not_null())
    p = p.with_columns(pl.col("rs_3m").rank(descending=True).over("date").truediv(pl.col("rs_3m").count().over("date"))
                       .alias("top_share"))
    groups = {"top 5%": pl.col("top_share") <= 0.05, "top 10%": pl.col("top_share") <= 0.10,
              "top 20%": pl.col("top_share") <= 0.20, "the other 80%": pl.col("top_share") > 0.20}
    out = ["## 2. After a big three-month gain\n",
           "Stocks ranked each quarter-end by their past 63 sessions against the market. Forward windows "
           "overlap across quarters for 6 and 12 months: the intervals resample whole dates, still optimistic there.\n"]
    for h in HORIZONS:
        out.append(f"### Next {h}: excess over the market\n\n{HEAD}")
        for n, cond in groups.items():
            out.append(line(n, describe(p.filter(cond), f"ex_{h}")))
        out.append("")
    out.append("### Top 10%: other measures (medians)\n\n| horizon | absolute TR | vs EGX30 TR | stock drawdown | best vs market (MFE) | worst vs market (MAE) |\n|---|---|---|---|---|---|")
    top = p.filter(groups["top 10%"])
    for h in HORIZONS:
        out.append(f"| {h} | {pct(top[f'abs_{h}'].median())} | {pct(top[f'ex30_{h}'].median())} | "
                   f"{pct(top[f'dd_{h}'].median())} | {pct(top[f'mfe_{h}'].median())} | {pct(top[f'mae_{h}'].median())} |")
    out.append(f"\n### Top 10%, next 3m excess, by group\n\n{HEAD}")
    for col, label in (("t3_liquidity", "liquidity"), ("t3_market_cap", "size"), ("t3_vol", "volatility")):
        for b, w in enumerate(("low", "mid", "high")):
            out.append(line(f"{label} {w} third", describe(top.filter(pl.col(col) == b), "ex_3m")))
    for s, _ in top.group_by("sector").len().sort("len", descending=True).head(6).iter_rows():
        out.append(line(f"sector: {s}", describe(top.filter(pl.col("sector") == s), "ex_3m")))
    out.append(f"\n### Did the size of the gain matter? (top 10%, by period)\n\n{HEAD}")
    for per in ("discovery", "test"):
        out.append(line(f"{per}: top 10%", describe(_period(top, per), "ex_3m")))
        out.append(line(f"{per}: other 80%", describe(_period(p.filter(groups['the other 80%']), per), "ex_3m")))
    out.append("")
    p.select("isin", "ticker", "date", "rs_3m", "top_share", *[c for c in p.columns if c.endswith(tuple(HORIZONS)) and c != "rs_3m"]) \
        .write_parquet(OUT / "reversals.parquet")
    return out


# --------------------------------------------------------------------------- 3. valuation and loss risk

def valuation() -> list[str]:
    p = enriched().filter(pl.col("gross").is_not_null()).sort("date")
    # the same stock four quarters earlier, for "became expensive" and "quality fell"
    p = p.with_columns([pl.col(c).shift(4).over("isin", order_by="date").alias(f"{c}_4q") for c in ("p_value", "p_quality")])
    p = p.with_columns(pl.col("date").shift(4).over("isin", order_by="date").alias("date_4q"))
    lagged = (pl.col("date") - pl.col("date_4q")).dt.total_days().is_between(330, 400)
    out = ["## 3. Valuation and loss risk\n", "Value thirds among ranked companies on each date (low = most expensive).\n",
           HEAD]
    for b, w in enumerate(("expensive (value low)", "middle", "cheap (value high)")):
        for per in ("discovery", "test"):
            out.append(line(f"{w}, {per}", describe(_period(p.filter(pl.col("t_value") == b), per), "gross")))
    out.append(line("no score (excluded or unfiled)", describe(p.filter(pl.col("t_value").is_null()), "gross")))
    out.append("\n### Value x quality: mean excess, share below the market, n (all periods)\n")
    out.append("| value \\ quality | low | mid | high |\n|---|---|---|---|")
    for b, w in enumerate(("expensive", "middle", "cheap")):
        cells = []
        for q in range(3):
            cell = p.filter((pl.col("t_value") == b) & (pl.col("t_quality") == q))["gross"]
            cells.append(f"{pct(cell.mean())}, {(cell < 0).to_numpy().mean():.0%}, {len(cell)}" if len(cell) else "–")
        out.append(f"| {w} | " + " | ".join(cells) + " |")
    exp = p.filter(pl.col("t_value") == 0)
    kinds = {
        "growing (growth pillar ≥ 0.5)": pl.col("growth") >= 0.5,
        "not growing (growth < 0.5)": pl.col("growth") < 0.5,
        "quality fell ≥ 0.2 in a year": lagged & (pl.col("p_quality_4q") - pl.col("p_quality") >= 0.2),
        "became expensive (value pct fell ≥ 0.3 in a year)": lagged & (pl.col("p_value_4q") - pl.col("p_value") >= 0.3),
        "was already expensive a year before": lagged & (pl.col("p_value_4q") < 1 / 3),
        "speculative run (rs_6m and turnover_trend top third)": (pl.col("t_rs_6m") == 2) & (pl.col("t_turnover_trend") == 2),
    }
    out.append(f"\n### Kinds of expensive (value low only; kinds overlap)\n\n{HEAD}")
    for n, cond in kinds.items():
        out.append(line(n, describe(exp.filter(cond), "gross")))
    out.append(line("all expensive", describe(exp, "gross")))
    out.append("\n### Loss prevention vs winner discovery\n")
    win = p.filter(pl.col("gross") > 0.30)
    lose = p.filter(pl.col("gross") < -0.20)
    for n, x in (("stock-quarters > +30%", win), ("stock-quarters < −20%", lose), ("all", p)):
        s = x.filter(pl.col("t_value").is_not_null())
        out.append(f"* {n}: {x.height}; of the scored {s.height}: cheapest third {(s['t_value'] == 2).to_numpy().mean():.0%}, "
                   f"dearest third {(s['t_value'] == 0).to_numpy().mean():.0%}")
    out.append("")
    return out


# --------------------------------------------------------------------------- 4. results announcements

def earnings() -> list[str]:
    mk = g.load()
    a = (pl.read_parquet(g.S / "statement_announcements" / "statement_announcements.parquet")
         .filter(pl.col("isin").is_in(mk.isins)).drop_nulls(["announced_at", "net_profit", "comparative_net_profit"])
         .sort("announced_at").unique(["isin", "period_end"], keep="first"))
    rows = []
    idx = {i: k for k, i in enumerate(mk.isins)}
    for r in a.iter_rows(named=True):
        at = datetime.fromisoformat(r["announced_at"])
        if at.date() < date(2019, 4, 1):
            continue
        # j0: last session closed before the news could be traded (EGX closes 14:30 Cairo)
        day = at.date() if at.hour * 60 + at.minute >= 14 * 60 + 30 else date.fromordinal(at.date().toordinal() - 1)
        j0 = bisect.bisect_right(mk.grid, day) - 1
        k = idx[r["isin"]]
        if j0 < 60 or j0 + 61 >= len(mk.grid):
            continue
        s = surprise(r["net_profit"], r["comparative_net_profit"])
        kind = ("unknown" if s is None else "loss to profit" if r["comparative_net_profit"] < 0 < r["net_profit"]
                else "profit to loss" if r["net_profit"] < 0 < r["comparative_net_profit"]
                else "up > 20%" if s > 0.2 else "down > 20%" if s < -0.2 else "within ±20%")
        before = np.median(mk.value[k, j0 - 60: j0])
        rows.append({"isin": r["isin"], "date": mk.grid[j0], "kind": kind, "surprise": s,
                     "pre_20": _rel(mk, k, j0 - 20, j0), "pre_5": _rel(mk, k, j0 - 5, j0),
                     "react_2": _rel(mk, k, j0, j0 + 2), "post_20": _rel(mk, k, j0 + 2, j0 + 22),
                     "post_60": _rel(mk, k, j0 + 2, j0 + 61),
                     "volume_ratio": float(np.median(mk.value[k, j0 + 1: j0 + 6]) / before) if before > 0 else None})
    e = pl.DataFrame(rows, infer_schema_length=None)
    e.write_parquet(OUT / "earnings_events.parquet")
    out = ["## 4. Results announcements\n",
           f"{e.height} first announcements per company and period (2019-04 → 2026-09) with a comparative "
           "figure. Kind = net profit against the same period a year before, as the form reports it. "
           "Windows against the equal-weighted market: −20 and −5 sessions before, the 2-session reaction, "
           "then sessions +2..+22 and +2..+61 (after the reaction; a buyer after the news gets only these).\n",
           "| kind | n | before −20 | before −5 | reaction (2) | after +20 | after +60 | volume ×  |\n|---|---|---|---|---|---|---|---|"]
    for kind in ("up > 20%", "loss to profit", "within ±20%", "down > 20%", "profit to loss", "unknown"):
        x = e.filter(pl.col("kind") == kind)
        if x.height < 10:
            continue
        cells = []
        for c in ("pre_20", "pre_5", "react_2", "post_20", "post_60"):
            v = x.filter(pl.col(c).is_not_null())
            m, lo, hi = ci(v[c].to_numpy(), v["date"].to_list())
            cells.append(f"{pct(m)} [{pct(lo)}, {pct(hi)}]")
        out.append(f"| {kind} | {x.height} | " + " | ".join(cells) + f" | {np.nanmedian(x['volume_ratio'].to_numpy().astype(float)):.2f} |")
    out.append("\nMedians, not means, for the same windows:\n\n| kind | before −20 | reaction | after +60 |\n|---|---|---|---|")
    for kind in ("up > 20%", "loss to profit", "within ±20%", "down > 20%", "profit to loss"):
        x = e.filter(pl.col("kind") == kind)
        if x.height >= 10:
            out.append(f"| {kind} | {pct(x['pre_20'].median())} | {pct(x['react_2'].median())} | {pct(x['post_60'].median())} |")
    out.append("")
    return out


def main(argv: list[str]) -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    studies = {"audit": audit, "reversals": reversals, "valuation": valuation, "earnings": earnings}
    names = argv[1:] or list(studies)
    for n in names:
        text = "\n".join(studies[n]())
        (OUT / f"{n}.md").write_text(text + "\n", encoding="utf-8")
        print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
