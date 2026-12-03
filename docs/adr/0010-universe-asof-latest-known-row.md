# 10. `universe_asof` uses the latest known row per entity, not a union

Date: 2026-08-15

## Status

Accepted — fixes a real bug in `universe_asof` (ADR 0006), caught by the
Phase 2 leakage suite.

## Context

A membership amendment (e.g. recording a delisting once it's known) is
stored as a *new* row for the same `(ticker, venue)` with a later
`knowledge_date` — the original listing row is never overwritten, consistent
with every other table in the registry. `universe_asof`'s original query
filtered `knowledge_date <= asof` and then independently evaluated the
`delisted_at` condition on *every visible row*, effectively OR-ing them: if
any visible row for the entity had `delisted_at IS NULL` (the original
listing row, which by definition never gets updated), that row alone would
vote "still listed" forever — even long after a later row recorded the
delisting and that row's `knowledge_date` had also become visible.

This was caught by
`tests/leakage/test_planted_future_information.py::test_advancing_asof_past_every_plant_reveals_all_of_it`:
a planted delisting, once its `knowledge_date` was in the past relative to
`asof`, should have disappeared from the universe — it didn't. A
Hypothesis property test
(`test_universe_asof_uses_the_latest_known_row_not_a_union_of_all_visible_rows`
in `tests/leakage/test_no_future_knowledge.py`) confirms this across random
listing/delisting/knowledge-date combinations.

Notably, Phase 1's own hand-written test for this
(`test_universe_asof_reconstructs_membership_and_excludes_survivors_bias`)
did not catch it, because that test's first row already had `delisted_at`
set from the earliest `knowledge_date` (an unrealistic setup that happened
to sidestep the union bug rather than exercise it). The planted-future
dataset used a cleaner, more realistic shape — the original listing row
genuinely has no `delisted_at` — which is exactly what exposed the bug.

## Decision

`universe_asof` now selects, per `(ticker, venue)`, only the row with the
maximum `knowledge_date <= asof` (via a `ROW_NUMBER() OVER (PARTITION BY
ticker, venue ORDER BY knowledge_date DESC)` window function), and applies
the listed/delisted filter only to that single latest-known row. Earlier
rows for the same entity are superseded history, not additional independent
facts.

## Consequences

- This is the same "latest known amendment wins" pattern financials already
  needed conceptually (`as_first_reported` vs. "current best figure" — see
  ADR 0008) — `universe_asof` needed its analogue: not "first known", but
  "most recently known".
- No caller-visible API change — `universe_asof`'s signature and return type
  are unchanged, only its correctness.
- If a future table needs the same "row that most recently amended a
  standing fact, not a union of every visible row" pattern, this
  `ROW_NUMBER() OVER (PARTITION BY ... ORDER BY knowledge_date DESC)` shape
  is the one to reach for.
