# Data architecture

## The layers

```mermaid
flowchart TD
    P[EGX BFF · other providers] --> R[RAW<br/>exactly what came back]
    R --> B[BRONZE<br/>normalized, stable schema<br/>Parquet]
    B --> S[SILVER<br/>clean analytical entities<br/>validated]
    S --> G[GOLD<br/>returns · factors · event studies]
    B --> D[(DuckDB<br/>views over Parquet)]
    S --> D
    G --> D
    D --> RS[Research · backtest]
    D --> AI[OMIE AI]
```

## The rule that makes it work

**Parquet is the system of record. DuckDB is a query engine.**

Every DuckDB object is a *view over Parquet*, never a copy. The claim is
tested rather than asserted: `omie-warehouse db rebuild` deletes the database
and recreates it, and a test deletes the file mid-run and asserts identical
row counts afterwards. If a future aggregate must materialise, it belongs in
gold Parquet with a view over it, so the property survives.

Views also mean a Parquet rewrite is visible immediately — no reload step to
forget.

## Layer responsibilities

| layer | holds | rule |
|---|---|---|
| **raw** | provider responses verbatim, plus how they were requested | **append-only.** A provider that answers differently tomorrow is evidence; overwriting destroys the only copy |
| **bronze** | one row per source row, renamed and typed | no business logic. The only judgement is mapping a documented sentinel to null |
| **silver** | clean entities, deduplicated, validated | validation runs **before** the write, so the warehouse never holds data its own schema rejects |
| **gold** | returns, factors, event studies, signals | derived; always rebuildable |

AI sits on top of gold and never inside it. **No AI-generated value enters
the source-of-truth layers.**

## Directory layout

```
egx_data/
  index_history/        raw collected JSON (preserved, never moved)
  raw/{bff,external,metadata}/
  bronze/{securities,prices,indices,fundamentals,financials,
          news,disclosures,investor_flows,reference}/
  silver/{securities,daily_prices,index_daily,financial_statements,
          news,disclosures,investor_flows}/
  gold/{returns,valuation,factors,event_studies,anomalies,
        sector_analysis,company_snapshots,signals}/
  duckdb/omie.duckdb
  manifests/  checkpoints/  logs/
```

Partitioning is Hive-style where it earns its keep —
`bronze/indices/index=CASE30/data.parquet` — and **one file per index, not
one per API response**. Seven thousand daily rows is a small Parquet file;
seventy fragments would cost an open per read for nothing.

## Writes are atomic

Every Parquet write goes to `*.parquet.tmp` and is then renamed. A reader
never sees a half-written file, and an interrupted migration leaves the
previous version intact.

## Validation

Pandera schemas live in `warehouse/validation/`. Two classes of problem,
treated differently on purpose:

- **Structural problems raise.** Duplicate dates, unsorted series, missing or
  non-positive close, wrong dtype. Each means *this pipeline* is broken, and a
  broken pipeline must not write.
- **Source inconsistencies are flagged and retained** — unless they exceed
  1% of rows, at which point they stop resembling source noise and start
  resembling a column-mapping bug, which raises.

That ceiling is the design's most useful line: reading `open` into `high`
would put most rows in violation and fail the build, while the 5 genuinely
inconsistent CASE30 rows (0.07%) pass through marked.

## Where Polars and DuckDB each belong

| | used for |
|---|---|
| **Polars** | ingestion normalization, Python-side transforms, feature engineering |
| **DuckDB** | joins, aggregations, analytical SQL, cross-dataset and research queries |

Neither replaces the other. Polars shapes a dataset on the way in; DuckDB
answers questions once it is there.

## Commands

```bash
uv run omie-warehouse init              # create the tree
uv run omie-warehouse migrate indexes   # raw JSON -> bronze -> silver
uv run omie-warehouse db rebuild        # recreate DuckDB from Parquet
uv run omie-warehouse db status
uv run omie-warehouse data status       # every dataset, from its manifest
uv run omie-warehouse data validate
uv run omie-warehouse providers
```

## Relationship to the existing bitemporal store

OMIE already has `core.store.BitemporalStore` (DuckDB), which serves the
research engines: `asof` queries, `knowledge_date` vs `effective_date`, the
leakage suite, the immutable run log. **It is not replaced.**

The two answer different questions. The bitemporal store answers *what was
knowable on a past date*, which is what an event study needs. The warehouse
answers *what is the best current view of history*, which is what analytics
and dashboards need. Point-in-time acquisition continues through
`egxdata.service`; bulk historical collection lands in the warehouse.
