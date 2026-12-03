# 20. The leakage suite had no coverage of `macro_observations`

Date: 2026-08-16

## Status

Accepted — records a gap found and closed, not a design change.

## Context

A Phase 3b review asked whether `MacroObservation` carries both a reference
period and a release date, on the reasoning that FRED revises series and
publishes with a lag, so a single date would leave a hole in exactly the
data the gold model depends on.

**It does carry both** — `effective_date` (reference period) and
`knowledge_date` (publication timestamp, taken from FRED's own
`realtime_start`), with revisions stored as additional rows rather than
overwrites, and `macro_observations_asof` filtering `knowledge_date <=
asof`. ADR 0018 established this deliberately. So the answer to the question
asked was: no hole.

But checking it surfaced a real adjacent gap. `tests/leakage/` was written
in Phase 2. `macro_observations` was added in Phase 3a, *after*. The suite
that exists specifically to prove the bitemporal discipline holds had
**zero tests touching the macro table** — the discipline was implemented
there but unverified by the thing whose entire job is verifying it. Every
other table in the store was covered.

This is the more dangerous shape of gap than the one the review suspected:
not a missing field, which would be visible in the schema, but missing
*proof* of a correctness property, which is invisible until it breaks.

## Decision

Added `tests/leakage/test_macro_revisions.py`, covering:

- The publication-lag window: a series describing a period is invisible
  until its own `knowledge_date`, property-tested with `asof` generated as
  an offset from that boundary (the adversarial strategy shape ADR 0014
  established for the rest of the suite).
- Revision non-leakage: January CPI first published at 310.3 and revised to
  310.1 must read as 310.3 to any query positioned between the two vintages.
- Arbitrary revision chains: a query sees exactly the prefix of vintages
  published by then — never a later one, never a gap.
- The quarterly long-lag case specifically: a WGC Q3 central-bank figure
  published in November must be invisible at every point during Q3, the
  failure mode that would make the gold model look prescient about
  official-sector demand.

All four passed on first run — the implementation was already correct. That
is the expected and desired outcome for a coverage gap: the tests document
and lock in behaviour that was right but unproven.

## Consequences

- Any future table added to the store should get leakage coverage in the
  same commit, not a phase later. The pattern that produced this gap —
  Phase 2 wrote the suite, Phase 3a added a table — will recur when Phase 4
  adds EGX tables unless it is deliberately prevented.
- These tests guard the model's inputs. The model's own end-to-end leakage
  behaviour is tested separately in
  `packages/gold/tests/test_gold_model.py::test_valuation_ignores_observations_published_after_asof`,
  which plants future-published data and asserts the valuation does not move.
