# 6. `BitemporalStore` is the only asof query API; no raw table access

Date: 2026-08-15

## Status

Accepted

## Context

`docs/BRIEF.md` §1 (Phase 1): "All reads go through one `asof`-parameterized
query API. Raw table access is never exposed to callers." Six tables need
this: bars, universe, corporate actions, structural breaks, financials, and
the experiment log — each with its own shape, so a single generic
`query(table, asof)` method would either lose type information or need a
union return type per table anyway.

## Decision

- One class, `core.store.BitemporalStore`, is the only supported way to read
  or write any of these six tables. Each table gets its own typed
  `*_asof(...)` read method (`bars_asof`, `universe_asof`,
  `corporate_actions_asof`, `structural_breaks_asof`, `financials_asof`) plus
  `experiment_runs()` (read-back for tests only — nothing consumes it yet,
  per §1).
- The DuckDB connection is a name-mangled private attribute
  (`self.__conn`, i.e. `_BitemporalStore__conn`). There is no method that
  accepts or returns a raw connection, cursor, or SQL string.
- Writes are append-only `seed_*`/`log_run` methods — no `update`/`delete` is
  exposed anywhere, which is what makes "a restatement is a new row, never an
  overwrite" true by construction rather than by convention.
- Every table carries `knowledge_date`, including universe membership,
  corporate actions, and structural breaks — the brief states the general
  bitemporal rule once ("every fact carries `effective_date` and
  `knowledge_date`") and then only spells out the extra fields particular to
  each table; we took the general rule as applying uniformly, including to
  amendments (e.g. a delisting is itself not knowable before it happens, so
  it gets its own `knowledge_date` distinct from `listed_from`).

## Consequences

- Adding a seventh table later means adding one more method to
  `BitemporalStore`, not a new access path.
- `financials_asof` deliberately returns every row visible as of `asof`,
  including both an original and a later restatement once each is
  individually visible — it does not collapse to "the current best figure
  per period." That collapse is an engine-level judgement call (which
  belongs in `Evidence.assumptions`, not silently in the store), so it is
  left to whichever later phase consumes financials.
- Phase 2's leakage suite (`tests/leakage/`, not built yet) is the
  adversarial, planted-future-information version of what
  `packages/core/tests/test_store.py` checks here directly; this ADR's tests
  are ordinary unit tests proving the filter works, not the dedicated
  property-based suite the brief calls "the project's reputation."
