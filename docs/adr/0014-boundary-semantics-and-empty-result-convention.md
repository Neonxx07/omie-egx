# 14. Boundary semantics stated once; empty-vs-raise confirmed consistent

Date: 2026-08-16

## Status

Accepted — this ADR mostly confirms existing behavior and centralizes its
documentation; the one behavior change is a new test, not a code fix.

## Context

A review asked three related questions:

1. Does `universe_asof` actually filter on both axes — `knowledge_date <=
   asof` *and* `listed_from <= asof` *and* `(delisted_at IS NULL OR
   delisted_at > asof)`? Is there a test for the "known but not yet listed"
   case (e.g. an IPO announced ahead of its listing date)?
2. Every `<=` vs `<`/`>` boundary choice across the store's queries should
   have its intended semantics stated in one place, not scattered.
3. What does each `*_asof` method return when nothing is visible — empty,
   or does it raise?

## Findings

1. **Confirmed correct, previously untested.** Reading `store.py`,
   `universe_asof` already filters all three conditions — this was not a
   bug. But no test isolated the "known ahead of time, not yet effective"
   case (`knowledge_date < listed_from <= future asof`) from the more common
   "not yet known at all" case; the existing property test always generated
   `knowledge_date >= listed_from`. Added
   `test_universe_asof_excludes_a_known_but_not_yet_effective_listing` in
   `tests/leakage/test_no_future_knowledge.py`, which pins `knowledge_date`
   strictly before `listed_from` and confirms the entity is excluded until
   `listed_from` arrives regardless of how long the listing has been known.
2. **Semantics were consistent but stated only in scattered docstrings.**
   Centralized into one docstring block at the top of `store.py`:
   `knowledge_date <= asof` (inclusive) and window-start fields
   (`listed_from`) are inclusive; window-end fields (`delisted_at`) are
   exclusive — ranges are half-open `[start, end)`. Also documented there:
   `structural_breaks_asof` deliberately does not filter on whether `asof`
   falls inside `[starts, ends]` — it returns every break *known* as of
   `asof`, regardless of whether that break has already ended, because a
   model built today must not interpolate across a break even if the break
   itself is long over.
3. **Already consistent, now with a regression test.** Every list-returning
   method (`bars_asof`, `universe_asof`, `corporate_actions_asof`,
   `structural_breaks_asof`, `financials_asof`, `all_versions`) returns `[]`
   when nothing is visible. `as_first_reported` is the one single-item
   accessor and returns `None` in that case. Nothing raises for "not found"
   anywhere. Added
   `test_every_asof_method_returns_empty_not_an_exception_when_nothing_is_visible`
   in `packages/core/tests/test_store.py` to pin this down as a regression
   test, since it was previously true by construction but unstated as a
   contract.

## Decision

Keep all three behaviors as-is (none were bugs); add the one missing test
case (1) and the one consistency regression test (3); state the boundary
convention once, in `store.py`'s module docstring, as the single source of
truth other docstrings point back to instead of restating.

## Consequences

- No behavior change to the store. Two new tests exist so these properties
  don't silently regress.
- Future tables should follow the same empty-list / `None`-for-single-item
  convention rather than introducing exceptions for "not found," to keep
  this contract uniform.
