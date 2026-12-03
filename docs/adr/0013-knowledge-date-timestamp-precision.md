# 13. `knowledge_date` becomes a timestamp for corporate actions and financials

Date: 2026-08-16

## Status

Accepted.

## Context

Phase 4's event study (not yet built) anchors t=0 on the day a disclosure
became public. EGX trades Sunday–Thursday, 10:00–14:15 EET (docs/BRIEF.md
§3). A corporate action or financial statement published at, say, 16:00 —
after that day's close — is only actually *actionable* by the market from
the next trading day. A `knowledge_date` with day-only precision cannot
distinguish "announced during trading hours today" from "announced after
close today," and those two cases should produce different t=0 days. This
was raised as an open question in review: should `knowledge_date` be a
timestamp instead of a date, for the tables where publication *time* (not
just date) determines event-study alignment?

Not every table has this concern:
- `bars` — a bar is inherently a whole-day aggregate; there's no intraday
  instant a bar itself becomes "known" independent of the trading day it
  describes. Day precision is sufficient.
- `universe` — listings and delistings are administrative/regulatory
  actions dated by calendar day in every source this project uses (MCDR,
  FRA). No sub-day precision is knowable or meaningful here.
- `structural_breaks` — macro/market-level regime facts (EGX closure, EGP
  devaluation), dated by day. Sub-day precision isn't meaningful for these
  either.
- `corporate_actions` and `financials` — both are *disclosure events*:
  something was announced or filed at a specific moment, and that moment's
  relationship to market hours is exactly what determines t=0. These two
  need timestamp precision.

## Decision

- `CorporateAction.knowledge_date` and `FinancialStatement.knowledge_date`
  change from `date` to `datetime`. The corresponding DuckDB columns change
  from `DATE` to `TIMESTAMP`. `corporate_actions_asof`, `financials_asof`,
  `all_versions`, and `as_first_reported` all take `asof: datetime` now
  instead of `asof: date`.
- `bars_asof`, `universe_asof`, and `structural_breaks_asof` keep
  `asof: date` — deliberately not migrated, per the reasoning above.
- Timestamps are naive and stored/compared as **UTC** by convention (not
  EGX local time / EET). This avoids taking on a timezone-handling
  dependency and DST-transition edge cases in Phase 1/2, while still fixing
  the precision problem. Converting to EET (or EEST during DST) for
  "is this before or after the 14:15 close" logic is an engine-layer
  concern for whichever phase builds the event study — the store's job is
  only to preserve the instant precisely, not to interpret it against a
  trading calendar.
- `Evidence.asof` and `Bar`/`UniverseMembership`/`StructuralBreak`'s
  `knowledge_date` are unchanged (still `date`) — out of scope for this
  decision; `Evidence.asof` in particular is specified verbatim in
  docs/BRIEF.md §1 and wasn't part of the question asked.

## Consequences

- Different `*_asof` methods on the same store now take different `asof`
  types (`date` for three tables, `datetime` for two). This is intentional
  and reflects a genuine precision difference in the underlying facts, not
  an inconsistency to "fix" by forcing everything to one type. A future
  engine that wants "one asof instant" across all six tables will need to
  derive both a `date` and a `datetime` from that instant itself — a
  reasonable thing to ask of an engine, not of the store.
- All existing call sites (tests, the planted-future dataset, the leakage
  suite) were migrated to construct `datetime` values for corporate actions
  and financials.
- A real MCDR/FRA ingestion pipeline (Phase 4+) must capture and preserve
  actual publication timestamps, converted to UTC at ingestion time — this
  ADR only fixes the schema's capacity to hold that precision; it does not
  by itself make the fixture-stage `datetime(..., 0, 0)`-style test data any
  more realistic than the dates they replaced.
