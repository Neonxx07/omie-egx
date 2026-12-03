# 5. DuckDB as the bitemporal registry engine

Date: 2026-08-15

## Status

Accepted

## Context

`docs/BRIEF.md` §6 requires picking DuckDB or Postgres for the bitemporal
registry and writing an ADR, and explicitly rules out a dedicated
time-series database ("At ~1.5M rows it is pure operational burden"). §6
also fixes the analytics stack as "DuckDB over partitioned Parquet."

## Decision

Use DuckDB for the bitemporal registry too, not a separate Postgres
instance. It is embedded (no server process, no ops burden for a research
tool run locally), it is already the analytics engine per §6, and 1.5M rows
is comfortably within DuckDB's single-process design envelope. `duckdb` is
MIT-licensed, so it clears the Phase 0 license gate.

## Consequences

- One engine, one dependency, one connection type across the whole `core`
  package — no ORM, no second database to install or run.
- If OMIE later needs concurrent multi-writer access (e.g. a shared research
  server rather than local runs), DuckDB's single-writer model would force a
  revisit. Not a Phase 1 concern — no such deployment exists yet, and public
  deployment is an explicit open question (§11) requiring separate legal
  review before it's built at all.
- `packages/core`'s `BitemporalStore` owns a single `duckdb.connect(...)`
  connection per instance; there is no shared global connection.
