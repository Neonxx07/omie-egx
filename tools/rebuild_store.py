"""Rebuild ``omie_egx.duckdb`` from the licensed sources.

The store is gitignored and regenerable, so a schema change is a re-pull
rather than a migration. A migration would be code maintained forever for a
one-off, and the thing it migrates is a cache.

Every pull goes through the adapters, so the ADR 0034 completeness invariant
applies: a run that cannot account for every received row raises, and this
script does not catch it. A store built from a pull that lost rows is exactly
what the invariant exists to prevent.

Run: ``uv run python tools/rebuild_store.py``
"""

from __future__ import annotations

import json
import os
from datetime import date, timedelta

from core.store import BitemporalStore
from core.types import EntityRef
from egxdata.adapters.eodhd import BENCHMARK_TICKER, VENUE, EodhdAdapter

DATABASE = "omie_egx.duckdb"

#: Equities to pull. Deliberately short: the free tier serves a rolling year,
#: so a wide pull would spend requests to store the same insufficient window
#: many times over.
EQUITIES = ("COMI",)


def main() -> int:
    if os.path.exists(DATABASE):
        # Rebuilt, not amended. An append-only store must not be handed a
        # second copy of rows it already holds.
        os.remove(DATABASE)
        print(f"removed stale {DATABASE}")

    store = BitemporalStore(DATABASE)
    adapter = EodhdAdapter(allow_prompt=False)

    # The free tier serves a rolling year; asking wider costs nothing and
    # records what the vendor actually returns rather than what we guessed.
    end = date.today()
    start = end - timedelta(days=400)

    summaries: list[dict[str, object]] = []

    benchmark_run, validation = adapter.run_benchmark(store, start, end)
    summaries.append(
        {
            "series": f"{BENCHMARK_TICKER} (index)",
            "run_id": benchmark_run.run_id,
            "completeness": benchmark_run.result.get("completeness"),
            "validation": validation.summary(),
        }
    )

    for ticker in EQUITIES:
        run = adapter.run(store, ticker, start, end)
        summaries.append(
            {
                "series": ticker,
                "run_id": run.run_id,
                "completeness": run.result.get("completeness"),
            }
        )

    # --- EGP/USD, the numeraire everything USD-denominated depends on ----
    from egxdata.fx import compare, fetch_eodhd, fetch_yahoo, run_fx_ingestion, validate_against_breaks
    from core.seeds import STRUCTURAL_BREAKS

    primary = fetch_yahoo(period="10y")
    run_fx_ingestion(store, primary)
    check = fetch_eodhd(adapter)
    agreement = compare(primary, check)
    currency_breaks = [
        b for b in STRUCTURAL_BREAKS
        if "deval" in b.description.lower() or "float" in b.description.lower()
    ]
    summaries.append(
        {
            "series": "EGP/USD",
            "primary": primary.summary(),
            "cross_check": {"vendor": check.source, **agreement.summary()},
            "structural_break_confirmation": [
                c.summary() for c in validate_against_breaks(primary, currency_breaks)
            ],
        }
    )

    print(json.dumps(summaries, indent=2, default=str))

    print("\n--- stored ---")
    for entity in [
        EntityRef(ticker=BENCHMARK_TICKER, venue=VENUE),
        *[EntityRef(ticker=t, venue=VENUE) for t in EQUITIES],
    ]:
        bars = store.bars_asof(entity, asof=date.max)
        sources = store.sources_for(entity)
        span = f"{bars[0].effective_date} -> {bars[-1].effective_date}" if bars else "-"
        print(f"{entity.ticker:<8} {len(bars):>5} bars  {span}  sources={sources}")

    print(f"\nexperiment runs logged: {len(store.experiment_runs())}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
