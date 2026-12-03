# DuckLake — deferred, not rejected

**Decision: not adopted now. The architecture must work on Parquet + DuckDB
alone, and it does.**

## What it is

DuckLake is a lakehouse format from the DuckDB team. Where Iceberg and Delta
keep table metadata as files alongside the data, DuckLake keeps it in a SQL
database and leaves only the data in Parquet. The catalog is a set of tables
you can query.

## What it would give OMIE

| capability | today | with DuckLake |
|---|---|---|
| snapshots / time travel | none — a rewrite replaces the file | every commit is a queryable snapshot |
| atomic multi-file commit | per-file rename only | transactional across files |
| schema evolution | rewrite and hope readers cope | tracked, with history |
| concurrent writers | unsafe | serialised through the catalog |
| statistics / pruning | whatever the Parquet footer holds | catalog-level, cheaper planning |

The genuinely attractive one is **time travel**. OMIE's whole premise is that
a research result must be reproducible, and "which version of CASE30 did this
study run against?" is currently answered only by the ingestion run id in the
manifest. DuckLake would answer it structurally.

## What it would cost

1. **A catalog becomes a hard dependency.** Today a Parquet file is readable
   by anything. Under DuckLake the *table* is only meaningful through the
   catalog, and losing it means reconstructing from raw files.
2. **Young.** Fewer readers, fewer battle-tested edges.
3. **It would duplicate machinery OMIE already has.** The bitemporal store
   already answers "what was knowable when" for the research path, with its
   own leakage suite. Two versioning systems with different semantics is a
   worse position than one.
4. **The workload does not need it.** 14,000 daily index rows, single writer,
   no concurrency. Every DuckLake advantage is for a problem OMIE does not
   yet have.

## When to revisit

Adopt when **two or more** hold:

- concurrent writers (scheduled collectors racing a manual backfill)
- a reproducibility requirement the manifest cannot meet — a published result
  that must be re-runnable against the exact historical dataset
- schema evolution on a large table where rewriting is expensive
- datasets past roughly 10 GB where catalog-level pruning pays
- a second consumer of the same Parquet that would benefit from transactions

Until then the honest position is that DuckLake solves real problems OMIE
does not have, and the cost of adopting early is a dependency on a catalog
for data that is currently just files.
