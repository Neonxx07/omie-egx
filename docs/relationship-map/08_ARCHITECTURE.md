# 08 — Architecture proposal

**2026-10-09.** Deliverable 8. How the relationship map fits into OMIE
**without** a new framework, database or platform. Everything below reuses a
component that already exists and is tested.

## Principle

Two stores already exist and have the right jobs. The map adds **tables and
adapters**, not systems.

| need | existing component | addition |
|---|---|---|
| macro series, point-in-time | `core.store.BitemporalStore` (`macro_observations`, `knowledge_date`) | new adapters on the `gold.adapters` pattern: **IMF**, **EIA**, **World Bank**, **DefiLlama**; FRED gains the liquidity series |
| prices, universe, flows at scale | warehouse (Parquet + DuckDB views) | view specs for corporate actions and adjusted prices (missing today) |
| bridge between the two | — | DuckDB `ATTACH 'omie_egx.duckdb' AS store (READ_ONLY)` inside the warehouse connection; views read macro as-of |
| relationship knowledge | — | `relationships.json` in git → `rel_node`, `rel_node_series`, `rel_edge` (doc 04) |
| test results | `core.trials`, experiment log | `rel_evidence` in `gold/relationship_evidence/`, one row per test, `run_id` linked |
| statistics | `eventstudy`, `inference`, numpy/scipy | **statsmodels** (BSD-3) for stationarity, cointegration, Granger, VAR/VECM |
| calendar | `egxdata.calendar` (weekday only) | observed-session calendar from CASE30, with structural breaks as no-interpolation gaps |

## Data flow

```
official API ──adapter──▶ macro_observations (bitemporal, knowledge_date = vintage or retrieval)
EGX BFF ──collector──▶ raw ▶ bronze ▶ silver ▶ gold (adjusted prices, returns)
relationships.json ──load──▶ rel_node / rel_edge
                                   │
              test runner ◀────────┘   reads both stores AS OF the test date
                   │
                   ▼
         rel_evidence  +  experiment_log (trial count)  ──▶  evidence matrix (generated)
```

## Rules the design enforces

* **As-of reads only.** A test at date *t* sees macro rows with
  `knowledge_date ≤ t + publication_lag`. Vintage sources make this exact;
  others use the recorded conservative lag.
* **Session alignment.** A US release on Thursday maps to EGX's next session
  (Sunday). Alignment happens in one function, tested, not in each test.
* **Returns for associations.** Levels only inside an explicit cointegration
  test.
* **Regimes are a column.** Every evidence row states its regime; nothing is
  estimated across a float without saying so.
* **Every test is a trial.** The runner writes the experiment log before it
  writes evidence, so adjusted p-values always know the trial count.
* **Lightness.** Acquisition adapters are stdlib HTTP plus polars at the
  normalise step, operator-run. Nothing heavy joins the scheduled path.

## Why not a graph database, Qlib or OpenBB

At tens to hundreds of edges, recursive SQL in DuckDB answers every path
question the brief poses. A graph database adds a service to run, a second
query language, and no capability needed at this size. Qlib and OpenBB would
each replace point-in-time, licence-gated infrastructure with a larger, looser
equivalent (doc 03). Revisit only if the registry reaches thousands of edges
queried interactively.

## Implementation order (detail in 09)

1. Fix the audit's defects: idempotent structural-break seed; warehouse view
   specs; `db rebuild`.
2. The store bridge (`ATTACH`) and the observed-session calendar.
3. Registry loader + `rel_evidence` writer + matrix generator, with tests.
4. Adapters, one at a time, each with fixture tests: IMF → EIA → World Bank →
   FRED liquidity series (needs the owner's free key) → DefiLlama.
5. statsmodels-backed test methods behind the same runner.
