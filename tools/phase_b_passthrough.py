"""Runs docs/research/PREREG_PHASE_B_INFLATION_PASSTHROUGH.md exactly as written.

    .venv/bin/python tools/phase_b_passthrough.py
"""

from __future__ import annotations

import json
from datetime import date, datetime

from core.store import BitemporalStore
from macro.distributed_lag import log_changes, pass_through

ALPHA = 0.05 / 3
SPLIT = date(2018, 1, 1)


def series(store: BitemporalStore, sid: str) -> dict[date, float]:
    rows = store.macro_observations_asof(sid, asof=datetime.max)
    latest: dict[date, float] = {}
    for o in rows:                      # last-known value per month
        latest[o.effective_date] = o.value
    return latest


def _half(y: dict, x: dict, lags: int, controls: dict, **window: date) -> dict:
    """A half as registered; if it cannot be estimated, say so, and report a
    clearly labelled sensitivity run with a looser observations guard."""
    try:
        return {"registered": pass_through(y, x, lags, controls=controls, **window).summary()}
    except ValueError as error:
        relaxed = pass_through(y, x, lags, controls=controls, min_obs_per_param=2.0, **window)
        return {"registered": {"insufficient": str(error)},
                "sensitivity_not_registered": relaxed.summary()}


def run(label: str, y: dict, x: dict, lags: int, controls: dict) -> dict:
    full = pass_through(y, x, lags, controls=controls)
    first = _half(y, x, lags, controls, end=date(2017, 12, 31))
    second = _half(y, x, lags, controls, start=SPLIT)

    def positive(half: dict) -> bool:
        reg = half["registered"]
        return "cumulative" in reg and reg["cumulative"] > 0

    supported = (full.cumulative > 0 and full.p_one_sided < ALPHA
                 and positive(first) and positive(second))
    return {"edge": label, "supported": supported, "alpha": round(ALPHA, 4),
            "full": full.summary(), "2010-2017": first, "2018-end": second}


def main() -> None:
    store = BitemporalStore("omie_egx.duckdb")
    cpi = log_changes(series(store, "EGY_CPI_ALL_IX"))
    food = log_changes(series(store, "EGY_CPI_FOOD_IX"))
    fx = log_changes(series(store, "EGY_FX_EOP"))
    brent = log_changes(series(store, "WB_BRENT_USD_BBL"))
    wheat = log_changes(series(store, "WB_WHEAT_US_HRW_USD_MT"))
    out = [
        run("E6 Brent -> CPI", cpi, brent, 6, {"fx": (fx, 6)}),
        run("E7 wheat -> food CPI", food, wheat, 6, {"fx": (fx, 6)}),
        run("E8 EGP/USD -> CPI", cpi, fx, 12, {"brent": (brent, 6), "wheat": (wheat, 6)}),
    ]
    print(json.dumps(out, indent=1, default=str))


if __name__ == "__main__":
    main()
