# 43. Parquet is the record, DuckDB is the engine

Date: 2026-09-20

## Status

Accepted. Implemented for index history; other datasets follow the same path.

## Context

EGX discovery work produced real collected data — 13,988 index rows across
CASE30 and CASE30USD — sitting as untracked JSON beside seventy-odd
exploratory scripts. It was correct and unqueryable: no schema, no
validation, no manifest, nothing that could answer "is this complete?"
without re-reading the file.

OMIE also already has `core.store.BitemporalStore`, which serves the research
engines. The question was whether to extend it or add a layer.

## Decision

A Raw → Bronze → Silver → Gold warehouse where **Parquet is the system of
record and DuckDB is a query engine over it**.

### The claim is tested, not asserted

Every DuckDB object is a view over Parquet. `db rebuild` deletes the database
and recreates it, and a test deletes the file mid-run and asserts identical
row counts. If a future aggregate must materialise it belongs in gold Parquet
with a view over it, so the property survives.

### The bitemporal store is not replaced

They answer different questions. The store answers *what was knowable on a
past date* — `asof`, `knowledge_date`, the leakage suite — which is what an
event study needs and what no analytical warehouse provides. The warehouse
answers *what is the best current view of history*, which is what dashboards
and factor work need.

Collapsing them would mean either giving up point-in-time semantics or
imposing them on bulk history that has no vintages. Both layers stay; the
boundary is documented in `DATA_ARCHITECTURE.md`.

### Zero is not a price

The design decision with the most consequence. EGX writes `0` for an
intraday high or low it never published. Measured: CASE30 has 1,823 such rows
(26%, all before 2005-05-12); **CASE30USD has 6,991 — every row it has.**

Stored as zero they are false prices, and `high >= close` fails on 8,818
rows. Stored as null they are what they are: a close and an open EGX
published, and extremes it did not. The conversion maps the sentinel before
validation, and OHLC relationships are checked only where both sides are
present.

`open` and `close` are deliberately **not** sentinel-mapped. A zero close is
a real anomaly and must reach validation rather than be hidden by a rule
written for a different column.

### Our errors fail; the source's errors are flagged

Validation separates two classes, and the separation is the most useful line
in the design:

- **Structural problems raise.** Duplicate dates, unsorted series, missing or
  non-positive close, wrong dtype. Each means the pipeline is broken.
- **Source inconsistencies are flagged and retained**, unless they exceed 1%
  of rows — at which point they stop resembling source noise and start
  resembling a column-mapping bug, which raises.

Reading `open` into `high` would put most rows in violation and fail the
build. The 5 genuinely inconsistent CASE30 rows (0.07%) pass through marked
`ohlc_inconsistent`. Dropping them was rejected: a hole in an index series
distorts every return computed across it, which is worse than a marked row.

### `totalPages` is an untrusted input

EGX reports 69 pages for 6,997 rows at page size 100, and `hasNextPage:
false` on page 1. A collector trusting either loses the newest 97 rows
without erroring. Page counts are derived as `ceil(totalCount / pageSize)`,
and the mismatch is recorded in the dataset manifest rather than ignored.

### Data is never committed

`egx_data/` is gitignored in full. ADR 0026 records that EGX's terms prohibit
redistribution, and this project ships code that acquires data, not the data.
Browser-automation artifacts — traces, storage state — are gitignored too:
they can carry cookies and full request headers.

## Consequences

**Both index datasets are migrated, validated and queryable**, with manifests
recording row counts, date ranges, duplicates, the 26%/100% missing-extremes
finding and the pagination mismatch. `data status` prints it.

**The warehouse is nearly empty and says so.** Sixteen of eighteen confirmed
BFF endpoints have no dataset. `DATASETS.md` marks them "not collected", which
is distinct from "implemented" — an endpoint whose parameters were read out
of a JS bundle is not a dataset.

**dbt-duckdb was not added.** The transformations that exist are one view and
one window function, and a dbt project wrapping two models would be
ceremony. The Parquet-as-record boundary is what makes dbt easy to add later:
its models would read the same files. Recorded as not-done rather than
claimed.

**No Parquet exists for prices or securities yet**, so those views are
skipped on rebuild rather than failing — the warehouse must work
half-populated, because it will be half-populated for a while.

## Alternatives rejected

**Make DuckDB the only store.** Simpler, and it makes the database the single
point of failure for data that took a browser session to collect. Parquet is
readable by anything; a `.duckdb` file is readable by DuckDB.

**Materialise silver and gold as tables.** Faster queries, and every one
becomes a copy that can go stale. Deferred until a measured query is too
slow.

**Adopt DuckLake now.** Its time-travel would genuinely help reproducibility.
It also adds a catalog dependency for a single-writer 14,000-row workload,
and would be a second versioning system alongside the bitemporal store's.
`DUCKLAKE_EVALUATION.md` sets the conditions for revisiting.

**ClickHouse.** For daily bars and fundamentals it is a distributed answer to
a local question.
