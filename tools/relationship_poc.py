"""Proof of concept for the relationship map (docs/relationship-map/10).

Tests registry edges M1 (USD translation of EGX30) and C1/C2 (EGP
devaluations -> EGX30 in EGP and USD) on data already held. Read-only on both
stores; prints a JSON report.

    .venv/bin/python tools/relationship_poc.py
"""

from __future__ import annotations

import json
import statistics
from datetime import date

import duckdb
import polars as pl

WAREHOUSE_INDEX = "egx_data/silver/index_daily/index_daily.parquet"
STORE = "omie_egx.duckdb"
PRE_EVENT = (-10, -1)
WINDOWS = ((0, 5), (0, 20))
PLACEBO_YEARS = 2
PLACEBO_EXCLUSION = 30
M1_TOLERANCE = 0.001   # 0.1 percentage points


def load() -> tuple[list[date], dict[date, float], dict[date, float], dict[date, float], list[date]]:
    idx = pl.read_parquet(WAREHOUSE_INDEX)
    egp = {r["trade_date"]: r["close"] for r in
           idx.filter(pl.col("index_name") == "CASE30").iter_rows(named=True)}
    usd = {r["trade_date"]: r["close"] for r in
           idx.filter(pl.col("index_name") == "CASE30USD").iter_rows(named=True)}
    con = duckdb.connect(STORE, read_only=True)
    fx = {d: v for d, v in con.execute(
        "SELECT effective_date, value FROM macro_observations WHERE series_id = 'EGP_PER_USD'"
    ).fetchall()}
    breaks = sorted({d for (d,) in con.execute(
        "SELECT DISTINCT starts FROM structural_breaks WHERE description ILIKE '%EGP%'").fetchall()})
    con.close()
    sessions = sorted(set(egp) & set(usd))
    return sessions, egp, usd, fx, breaks


def m1(sessions: list[date], egp: dict, usd: dict, fx: dict) -> dict:
    days = [d for d in sessions if d in fx]
    rows = []
    for a, b in zip(days, days[1:]):
        r_egp = egp[b] / egp[a] - 1
        r_fx = fx[b] / fx[a] - 1
        r_usd = usd[b] / usd[a] - 1
        translated = (1 + r_egp) / (1 + r_fx) - 1
        rows.append((b, r_usd - translated, r_fx))
    residuals = [abs(x) for _, x, _ in rows]
    worst = sorted(rows, key=lambda t: -abs(t[1]))[:8]
    within = sum(1 for x in residuals if x <= M1_TOLERANCE)
    return {
        "days": len(rows),
        "median_abs_residual_pp": round(statistics.median(residuals) * 100, 4),
        "share_within_0.1pp": round(within / len(rows), 4),
        "pass": statistics.median(residuals) <= M1_TOLERANCE,
        "worst_days": [{"date": str(d), "residual_pp": round(x * 100, 3), "fx_move_pp": round(f * 100, 3)}
                       for d, x, f in worst],
    }


def cum(series: dict, sessions: list[date], i0: int, w: tuple[int, int]) -> float | None:
    a, b = i0 + w[0] - 1, i0 + w[1]
    if a < 0 or b >= len(sessions):
        return None
    return series[sessions[b]] / series[sessions[a]] - 1


def placebo_rank(series: dict, sessions: list[date], i0: int, w: tuple[int, int],
                 value: float, break_idx: list[int]) -> tuple[float, int]:
    span = 250 * PLACEBO_YEARS
    pool = []
    for j in range(max(1, i0 - span), i0 - PLACEBO_EXCLUSION):
        if any(abs(j - k) <= PLACEBO_EXCLUSION for k in break_idx):
            continue
        r = cum(series, sessions, j, w)
        if r is not None:
            pool.append(r)
    below = sum(1 for r in pool if r < value)
    return (below / len(pool) if pool else float("nan")), len(pool)


def events(sessions: list[date], egp: dict, usd: dict, breaks: list[date]) -> list[dict]:
    pos = {d: i for i, d in enumerate(sessions)}
    def day0(d: date) -> int:
        return next(i for i, s in enumerate(sessions) if s >= d)
    break_idx = [day0(b) for b in breaks]
    out = []
    for b, i0 in zip(breaks, break_idx):
        row: dict = {"devaluation": str(b), "day0_session": str(sessions[i0])}
        for label, series in (("egp", egp), ("usd", usd)):
            for w in (PRE_EVENT,) + WINDOWS:
                v = cum(series, sessions, i0, w)
                key = f"{label}_{w[0]}_{w[1]}"
                if v is None:
                    row[key] = None
                    continue
                pct, n = placebo_rank(series, sessions, i0, w, v, break_idx)
                row[key] = {"return_pct": round(v * 100, 2), "placebo_percentile": round(pct, 3), "placebo_n": n}
        out.append(row)
    _ = pos
    return out


def main() -> None:
    sessions, egp, usd, fx, breaks = load()
    ev = events(sessions, egp, usd, breaks)
    signs = {
        "egp_0_5_positive": sum(1 for e in ev if e["egp_0_5"] and e["egp_0_5"]["return_pct"] > 0),
        "usd_0_5_negative": sum(1 for e in ev if e["usd_0_5"] and e["usd_0_5"]["return_pct"] < 0),
        "n": len(ev),
    }
    print(json.dumps({"M1": m1(sessions, egp, usd, fx), "C1_C2": ev, "sign_count": signs}, indent=1))


if __name__ == "__main__":
    main()
