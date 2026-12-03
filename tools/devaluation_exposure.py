"""Run docs/research/PREREG_DEVALUATION_EXPOSURE.md as registered, on corrected data.

    .venv/bin/python tools/devaluation_exposure.py

Prints the three primary statistics. The per-company table is a derived
per-security series, so it is written only to
``egx_data/research/devaluation_exposure.json`` (gitignored, ADR 0046) and
never printed.
"""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path

import duckdb
import numpy as np
import polars as pl

from eventstudy.exposure import (
    WindowSpec, carry_prices, event_car, fisher_combine, log_returns, placebo_p,
    spearman_permutation,
)

SEED = 20261017
PLACEBOS = 1000
EARLY = (date(2016, 11, 3), date(2022, 3, 21))
LATE = (date(2022, 10, 27), date(2023, 1, 11), date(2024, 3, 6))
EXCLUSION = 60          # sessions either side of every structural break
MIN_SECURITIES = 10     # placebo dates with fewer valid CARs are skipped
SPEC = WindowSpec()

#: Corrected data (2026-10-18): adjusted prices include documented actions,
#: and every quarantined session (warehouse.corporate_actions) is excluded
#: from estimation and from any window containing it -- on event AND placebo
#: dates. The original 2026-10-17 output is kept privately as
#: egx_data/research/devaluation_exposure_ORIGINAL_2026-10-17.json.
QUARANTINE = "egx_data/gold/corporate_action_quarantine/quarantine.parquet"


def main() -> None:
    idx = (pl.read_parquet("egx_data/silver/index_daily/index_daily.parquet")
           .filter(pl.col("index_name") == "CASE30").sort("trade_date"))
    calendar: list[date] = idx["trade_date"].to_list()
    mkt = log_returns(np.asarray(idx["close"].to_list(), dtype=float))
    pos = {d: i for i, d in enumerate(calendar)}

    adj = pl.read_parquet("egx_data/gold/adjusted_prices/adjusted_prices.parquet").filter(
        pl.col("actions_checked"))
    names = dict(pl.read_parquet("egx_data/silver/securities/securities.parquet")
                 .select(["isin", "ticker"]).iter_rows())
    secs: dict[str, np.ndarray] = {}
    for isin in sorted(adj["isin"].unique().to_list()):
        s = adj.filter(pl.col("isin") == isin)
        secs[isin] = log_returns(carry_prices(calendar, dict(zip(s["trade_date"], s["close"]))))

    quarantine = pl.read_parquet(QUARANTINE)
    quarantined: dict[str, frozenset[int]] = {}
    for isin, session in quarantine.select(["isin", "session"]).iter_rows():
        k = next((i for i, d in enumerate(calendar) if d >= session), None)
        if k is not None:
            quarantined[isin] = quarantined.get(isin, frozenset()) | {k}

    with duckdb.connect("omie_egx.duckdb", read_only=True) as con:
        breaks = sorted({r[0] for r in con.sql(
            "select starts from structural_breaks").fetchall()})
    events = [d for d in breaks if d in EARLY + LATE]
    assert set(events) == set(EARLY + LATE), f"registered events not in the store: {events}"

    def t0_of(day: date) -> int:
        return next(i for i, d in enumerate(calendar) if d >= day)

    # ---- events
    per_event: dict[str, dict[str, dict[str, float | str | None]]] = {}
    for day in events:
        t0 = t0_of(day)
        per_event[day.isoformat()] = {
            isin: (lambda c: {"reaction": c.reaction, "pre": c.pre, "beta": c.beta,
                              "excluded": c.excluded})(event_car(r, mkt, t0, SPEC, quarantined.get(isin, frozenset())))
            for isin, r in secs.items()}

    # ---- placebo dates
    blocked = set()
    for b in breaks:
        if b in pos or any(d >= b for d in calendar):
            k = t0_of(b)
            blocked.update(range(k - EXCLUSION, k + EXCLUSION + 1))
    pool = [i for i, d in enumerate(calendar)
            if date(2008, 1, 1) <= d <= date(2026, 6, 30) and i not in blocked]
    rng = np.random.default_rng(SEED)
    draws = sorted(rng.choice(pool, size=PLACEBOS, replace=False).tolist())
    placebo_sd: list[float] = []
    placebo_pre: list[list[float]] = []
    for t in draws:
        cars = [event_car(r, mkt, t, SPEC, quarantined.get(isin, frozenset()))
                for isin, r in secs.items()]
        reactions = [c.reaction for c in cars if c.reaction is not None]
        if len(reactions) < MIN_SECURITIES:
            continue
        placebo_sd.append(float(np.std(reactions, ddof=1)))
        placebo_pre.append([c.pre for c in cars if c.pre is not None])

    groups = [sum(placebo_pre[i:i + len(events)], [])
              for i in range(0, len(placebo_pre) - len(events) + 1, len(events))]
    placebo_pooled = [float(np.mean(g)) for g in groups if g]

    def primary(table_by_event: dict[str, dict[str, dict[str, float | str | None]]]) -> dict:
        """H1-H3 exactly as registered, on a given set of security-events."""
        h1 = {}
        for day, table in table_by_event.items():
            reactions = [v["reaction"] for v in table.values() if v["reaction"] is not None]
            sd = float(np.std(reactions, ddof=1))
            h1[day] = {"n": len(reactions), "sd": sd, "p": placebo_p(sd, placebo_sd)}
        h1_p = fisher_combine([v["p"] for v in h1.values()])

        def mean_reaction(isin: str, days: tuple[date, ...]) -> float | None:
            vals = [table_by_event[d.isoformat()][isin]["reaction"] for d in days]
            vals = [v for v in vals if v is not None]
            return float(np.mean(vals)) if vals else None
        pairs = [(e, l) for isin in secs
                 if (e := mean_reaction(isin, EARLY)) is not None
                 and (l := mean_reaction(isin, LATE)) is not None]
        rho, h2_p, h2_n = spearman_permutation([p[0] for p in pairs], [p[1] for p in pairs],
                                               seed=SEED)
        observed_pre = [v["pre"] for t in table_by_event.values() for v in t.values()
                        if v["pre"] is not None]
        pooled = float(np.mean(observed_pre))
        h3_p = placebo_p(pooled, placebo_pooled, two_sided=True)
        alpha = 0.05 / 3
        return {
            "H1": {"per_event": h1, "fisher_p": h1_p, "reject_at_0.0167": h1_p < alpha},
            "H2": {"spearman_rho": rho, "p_one_sided": h2_p, "n_companies": h2_n,
                   "reject_at_0.0167": h2_p < alpha},
            "H3": {"mean_pre_car": pooled, "n_company_events": len(observed_pre),
                   "p_two_sided": h3_p, "reject_at_0.0167": h3_p < alpha},
        }

    summary = {
        "preregistration": "docs/research/PREREG_DEVALUATION_EXPOSURE.md",
        "securities": len(secs), "events": [d.isoformat() for d in events],
        "placebo_dates_used": len(placebo_sd), "placebo_groups_for_H3": len(placebo_pooled),
        "data": "CORRECTED 2026-10-18: documented actions applied; quarantined sessions excluded",
        "quarantined_sessions": quarantine.height,
        "REGISTERED_METHOD_ON_CORRECTED_DATA": primary(per_event),
        "excluded": {d: {names.get(i, i): v["excluded"] for i, v in t.items() if v["excluded"]}
                     for d, t in per_event.items()},
    }
    private = Path("egx_data/research"); private.mkdir(parents=True, exist_ok=True)
    per_company = {names.get(i, i): {d: per_event[d][i] for d in per_event} for i in secs}
    (private / "devaluation_exposure.json").write_text(
        json.dumps({**summary, "per_company_PRIVATE": per_company}, indent=1, default=str))
    print(json.dumps({k: v for k, v in summary.items() if k != "excluded"}, indent=1, default=str))
    print("excluded security-events:", sum(len(v) for v in summary["excluded"].values()))


if __name__ == "__main__":
    main()
