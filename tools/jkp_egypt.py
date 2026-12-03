"""Which of the world's replicated stock factors have worked in Egypt? (JKP Egypt factors)

    .venv/bin/python tools/jkp_egypt.py

Reads Jensen, Kelly & Pedersen's Global Factor Data for Egypt (``egy``,
capped value-weighted, monthly, 1997-04 -> 2025-12; CC BY-NC 4.0, kept
private in ``egx_data/external/jkp/``, never committed). The factors are
built by an independent team from the whole Egyptian market, delisted
companies included, and are signed so that a positive return means the
factor worked in the direction its original paper found.

Every rule was fixed before the results were seen
(``docs/research/atlas/batch0_jkp_egypt.md``): two halves (1997-2012,
2013-2025), Newey-West t with 6 lags, Benjamini-Hochberg across all factors,
and the Harvey-Liu-Zhu hurdle t >= 3. Returns are gross of costs and in the
factor's own currency convention; a long-short factor is not a tradable
long-only strategy on EGX. Writes ``egx_data/research/jkp_egypt.json``.
"""

from __future__ import annotations

import json
import math
from datetime import date
from pathlib import Path

import numpy as np
import polars as pl

from trader.signals import benjamini_hochberg

SOURCE = Path("egx_data/external/jkp/egy_all_factors_monthly_vw_cap.csv")
CLUSTERS = Path("egx_data/external/jkp/clusters.csv")
OUT = Path("egx_data/research/jkp_egypt.json")
SPLIT = date(2013, 1, 1)
NW_LAGS = 6
HURDLE = 3.0
FDR = 0.05
MIN_MONTHS = 60


def newey_west_t(x: np.ndarray, lags: int = NW_LAGS) -> float:
    """t-statistic of the mean with Newey-West (Bartlett) standard errors."""
    n = len(x)
    if n < 12:
        return float("nan")
    e = x - x.mean()
    var = e @ e / n
    for k in range(1, min(lags, n - 1) + 1):
        var += 2 * (1 - k / (lags + 1)) * (e[k:] @ e[:-k]) / n
    return float(x.mean() / math.sqrt(var / n)) if var > 0 else float("nan")


def summary(x: np.ndarray) -> dict[str, float | int]:
    return {"months": len(x), "mean_pct": float(x.mean() * 100) if len(x) else float("nan"),
            "t": newey_west_t(x)}


def verdict(full: dict, a: dict, b: dict, q: float) -> str:
    if full["months"] < MIN_MONTHS:
        return "too short"
    both = a["mean_pct"] > 0 and b["mean_pct"] > 0
    if full["t"] >= HURDLE and both:
        return "holds (t>=3, both halves)"
    if q <= FDR and both:
        return "supported (q<=0.05, both halves)"
    if full["mean_pct"] > 0 and both:
        return "weak (right sign, not significant)"
    if full["mean_pct"] > 0:
        return "unstable (sign flips between halves)"
    return "fails (wrong sign)"


def main() -> None:
    data = pl.read_csv(SOURCE, try_parse_dates=True).sort(["name", "date"])
    cluster = dict(pl.read_csv(CLUSTERS).iter_rows()) if CLUSTERS.exists() else {}
    rows = []
    for name, g in data.group_by("name", maintain_order=True):
        r = g["ret"].to_numpy()
        d = g["date"].to_list()
        early = np.array([v for v, day in zip(r, d, strict=True) if day < SPLIT])
        late = np.array([v for v, day in zip(r, d, strict=True) if day >= SPLIT])
        rows.append({"factor": name[0], "cluster": cluster.get(name[0], "unassigned"),
                     "median_stocks": float(g["n_stocks"].median() or 0),
                     "full": summary(r), "early": summary(early), "late": summary(late)})
    pvals = []
    for row in rows:
        t = row["full"]["t"]
        # two-sided normal p-value from the Newey-West t
        pvals.append(math.erfc(abs(t) / math.sqrt(2)) if np.isfinite(t) else 1.0)
    for row, q in zip(rows, benjamini_hochberg(pvals), strict=True):
        row["q"] = q
        row["verdict"] = verdict(row["full"], row["early"], row["late"], q)

    # themes: equal-weight the signed factors within each cluster, month by month (JKP's method)
    themes = {}
    with_cluster = data.join(pl.read_csv(CLUSTERS), on="name", how="inner") if CLUSTERS.exists() else None
    if with_cluster is not None:
        for (name,), g in with_cluster.group_by(["cluster"]):
            m = g.group_by("date").agg(pl.col("ret").mean()).sort("date")
            r, d = m["ret"].to_numpy(), m["date"].to_list()
            themes[name] = {"full": summary(r),
                            "early": summary(np.array([v for v, x in zip(r, d, strict=True) if x < SPLIT])),
                            "late": summary(np.array([v for v, x in zip(r, d, strict=True) if x >= SPLIT]))}

    counts: dict[str, int] = {}
    for row in rows:
        counts[row["verdict"]] = counts.get(row["verdict"], 0) + 1
    print(f"JKP Egypt factors: {len(rows)}; verdicts: {counts}")
    print("\nTHEMES (equal-weight of signed factors; mean % a month, Newey-West t)")
    for name, v in sorted(themes.items(), key=lambda kv: -kv[1]["full"]["t"]):
        print(f"  {name:20s} full {v['full']['mean_pct']:+.2f}% t {v['full']['t']:+.2f} | 1997-2012 "
              f"{v['early']['mean_pct']:+.2f}% t {v['early']['t']:+.2f} | 2013-2025 {v['late']['mean_pct']:+.2f}% "
              f"t {v['late']['t']:+.2f}")
    print("\nFACTORS THAT HOLD OR ARE SUPPORTED")
    for row in sorted(rows, key=lambda x: -x["full"]["t"]):
        if row["verdict"].startswith(("holds", "supported")):
            print(f"  {row['factor']:22s} {row['cluster']:20s} {row['full']['mean_pct']:+.2f}%/m t {row['full']['t']:+.2f} "
                  f"early {row['early']['mean_pct']:+.2f} late {row['late']['mean_pct']:+.2f} q {row['q']:.3f} "
                  f"n~{row['median_stocks']:.0f}")
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps({"source": str(SOURCE), "split": str(SPLIT), "factors": rows, "themes": themes},
                              indent=1, default=str), encoding="utf-8")
    print(f"\nwritten: {OUT} (private)")


if __name__ == "__main__":
    main()
