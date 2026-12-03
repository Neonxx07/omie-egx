# 15. Nothing calls `log_run` outside tests yet — deferred, not a bug

Date: 2026-08-16

## Status

Accepted (deferral, not a fix).

## Context

docs/BRIEF.md §1 (Phase 1): "Experiment log — add now, not later. Every
research or backtest run appends to an immutable log... Nothing reads it
yet." A review asked whether anything is actually writing to it yet, noting
that it "must be written from the first run, even though nothing reads it."

## Finding

`BitemporalStore.log_run` exists, is tested
(`test_experiment_log_is_append_only_and_nothing_reads_it_yet`), and works.
But nothing in `packages/core/src` outside of tests calls it. This is
because **no engine exists yet that produces a run to log.** A "run" in the
brief's sense is a research or backtest execution — an event study, a gold
valuation, a divergence score computation — and none of those exist before
Phase 3 (gold, end-to-end) and Phase 4 (EGX event study). There is
currently nothing in this codebase that *does* research, only the schema to
record and query facts.

## Decision

Defer. Do not fabricate a placeholder engine or a synthetic "run" just to
exercise `log_run` outside of tests — that would be scope creep (a fake
feature standing in for a real one) rather than a fix to anything broken.
The write path itself is implemented and tested now, per the brief's "add
now, not later" instruction about the *log*, not about having a caller for
it yet. The first real caller will be whichever engine Phase 3 builds
(the gold macro-state valuation model is next in the build order).

## Consequences

- If Phase 3 is built without wiring its runs into `log_run`, that is a real
  gap to flag at that time — this ADR is the marker to check against.
- No code change from this item. Tracked here so "is anything writing to
  it yet" has a documented, deliberate answer instead of silence.
