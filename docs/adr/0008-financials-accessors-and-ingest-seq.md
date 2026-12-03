# 8. `all_versions`/`as_first_reported` on financials, backed by `ingest_seq`

Date: 2026-08-15

## Status

Accepted — amends [ADR 0006](0006-single-asof-query-api.md), which left
"pick the current best figure per period" as an unimplemented engine
concern. This ADR adds two read methods that make the *history* of a period
queryable without deciding "which figure is best" — that judgement call is
still deferred.

## Context

`financials_asof(entity, asof)` returns every visible row across all fiscal
periods. Two things it doesn't give a caller directly:

1. All versions of *one specific* period (an event study around a
   restatement needs exactly this).
2. "What did the market actually see first" for a period — the version an
   event study anchored on the original filing date must use, since using a
   later, better-known restated figure at that date would be a leak in
   substance even though `knowledge_date` filtering would technically still
   pass.

## Decision

- `all_versions(entity, fiscal_period, asof)` — all rows for one period
  visible as of `asof`, oldest `knowledge_date` first.
- `as_first_reported(entity, fiscal_period, asof)` — the earliest-known
  visible version, or `None`. Implemented as `all_versions(...)[0]`.
- Added `ingest_seq` as an internal, monotonically increasing tiebreaker
  column on the `financials` table (assigned by `seed_financials` in call
  order, never exposed on `FinancialStatement`). Without it, two versions of
  the same period sharing an identical `knowledge_date` have no *documented*
  order — DuckDB gives no ordering guarantee absent an explicit sort key, so
  relying on scan order for `as_first_reported` would be relying on an
  implementation detail, not a contract.

  **Caveat, reported honestly:** the Phase 2 leakage suite's tie-collision
  property test (`test_as_first_reported_is_deterministic_even_with_tied_knowledge_dates`)
  did not actually observe nondeterminism when run against the pre-`ingest_seq`
  query (`ORDER BY effective_date, knowledge_date` alone) — DuckDB's scan
  order happened to match insertion order in every run against this small,
  single-threaded, in-memory table. This was added pre-emptively, once the
  gap was noticed while writing the test, not because the suite caught a
  live failure. It stays in because "happens to work given DuckDB's current
  scan behavior on tiny tables" is not something to depend on going forward
  (larger tables, parallel scans, or a future DuckDB version could all break
  it silently).

## Consequences

- `financials_asof`'s row order is now `effective_date, knowledge_date,
  ingest_seq` instead of `effective_date, knowledge_date` — a pure
  tie-break addition, not a behavior change for the common case of distinct
  knowledge dates.
- `ingest_seq` only orders within a single `BitemporalStore` instance's
  lifetime; it is not a substitute for a real filing sequence number from a
  future MCDR/FRA ingestion pipeline, which should populate `knowledge_date`
  precisely enough that ties are rare in practice. This is a correctness
  floor for the fixture-driven store, not a claim about real-world ordering.
