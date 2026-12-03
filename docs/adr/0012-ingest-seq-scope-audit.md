# 12. `ingest_seq` generalized to a shared counter; audited across tables

Date: 2026-08-16

## Status

Accepted.

## Context

ADR 0008 added `ingest_seq` to `financials` only, as a tiebreaker for
`as_first_reported` when two versions share a `knowledge_date`. ADR 0010's
`universe_asof` fix introduced a second "collapse to one row" query
(`ROW_NUMBER() OVER (PARTITION BY ... ORDER BY knowledge_date DESC)`) with
the exact same class of problem: two amendment rows sharing a
`knowledge_date` have no defined order without an explicit tiebreaker.

A review asked to (a) extend `ingest_seq` to `universe_asof` and (b) check
whether every other "latest/first row wins" query has the same gap.

## Decision

- `self.__next_seq` is now one counter shared by every `seed_*` write method
  (previously `financials` had its own `__next_financials_seq`). It is
  assigned in call order across the whole store instance, giving a single,
  consistent "insertion order" tiebreaker usable anywhere it's needed rather
  than a bespoke counter per table.
- `universe` gained an `ingest_seq` column. `universe_asof`'s `ROW_NUMBER()`
  window now orders by `knowledge_date DESC, ingest_seq DESC` — on a tie,
  the amendment inserted *later* wins (it supersedes), matching how
  `financials_asof`'s ordering favors the amendment inserted *earlier* for
  `as_first_reported` (a different, intentionally opposite tiebreak
  direction — "most recently known" vs. "first known" are different
  questions).
- Audited every other read method for the same "collapse multiple rows for
  one identity into one" pattern:
  - `bars_asof` — no collapse; every visible bar for an entity is returned.
    No natural single-entity grouping key requiring a "winner."
  - `corporate_actions_asof` — no collapse, and deliberately not given one.
    See ADR 0006's amendment note: multiple corporate actions for the same
    entity legitimately coexist (a dividend and a buyback in the same
    period); there's no identity key that would make "latest wins" mean
    "supersedes" rather than "silently drops a real, separate event." If
    MCDR correction/retraction handling is added later, it will need an
    explicit action identity (e.g. an `action_id` or "corrects" reference)
    before a collapse query would be safe — that's a schema decision for
    whichever phase adds real MCDR ingestion, not something to guess at now.
  - `structural_breaks_asof` — fixed, small, non-amendable seed list; no
    collapse needed.
  - `experiment_log`/`experiment_runs` — pure append log, no per-identity
    state to collapse.

## Consequences

- Only `universe_asof` and `financials_asof`'s first-reported path needed
  (and now have) a deterministic tiebreaker.
- `corporate_actions` remaining un-collapsed is a documented, deliberate
  choice, not an oversight — recorded here so it isn't re-flagged as the
  same bug shape without re-deriving this reasoning.
