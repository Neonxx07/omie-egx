# 16. Fixture realism audit: calendar, halts, limits, gaps, universe

Date: 2026-08-16

## Status

Accepted.

## Context

A review asked whether the committed fixture data (from Phase 0, ADR 0004)
actually exercises the EGX-specific correctness hazards `docs/BRIEF.md` calls
out, now that Phase 1's domain model (`Bar.halt_flag`/`limit_hit`,
`UniverseMembership`, timestamped `knowledge_date`) actually exists to be
exercised. It didn't:

1. **`eod_prices.csv` had no `halt_flag`/`limit_hit` columns at all** — the
   CSV schema was written before Phase 1 defined `Bar`, and was never
   updated. No zero-volume days, no limit-hit days, no multi-day gaps beyond
   ordinary weekends.
2. **The fixture window (2025-01-02 .. 2025-04-29) doesn't span any of the
   6 seeded structural breaks** (`docs/BRIEF.md` §5) — all of which predate
   2025.
3. **`disclosures.csv` had no time-of-day at all** — just `disclosure_date`.
   No way to test the after-close-publication scenario ADR 0013 exists
   because of.
4. **No `universe.csv` fixture existed.** No delisting example, no
   pre-listing-announcement example — nothing to exercise `universe_asof`
   or the full-snapshot contract (ADR 0011) against.

A fifth issue, not asked about but found during the audit: **the existing
generator used a Monday–Friday trading calendar**, not EGX's actual
Sunday–Thursday week (`docs/BRIEF.md` §3). Every fixture bar was dated on a
day EGX wouldn't have been open (or missing a day it would have been) — the
most basic possible realism failure for an "EGX-specific" fixture. Flagged
and fixed alongside the four asked questions since it's the same category of
issue and touches the same file.

## Decision

Regenerated `fixtures/eod_prices.csv` and `fixtures/disclosures.csv`, and
added `fixtures/universe.csv`:

- **Calendar fixed** to Sunday–Thursday for the whole main window.
- **Halts:** HRHO gets one isolated single-day halt; SWDY gets a
  3-consecutive-trading-day halt ahead of a real disclosure in the fixture
  (its special-dividend announcement) — one single-day and one multi-day
  example, on different tickers so each is easy to find and reason about
  independently.
- **Limit-hits:** TMGH limit-up the same day as its dividend-increase
  disclosure (published during trading hours — same-day reaction is
  plausible); EAST limit-down the next trading day after its dividend-cut
  disclosure (published on a Friday, when EGX isn't open).
- **Structural break span:** added a dedicated COMI-only historical segment,
  2010-12-01 .. 2011-04-29, with a genuine gap (no rows, not flagged rows)
  over the 2011-01-27 .. 2011-03-23 closure and a sharp reopening drop — the
  same episode is both the multi-day-gap example and the structural-break
  example, which is realistic (it's the same event) rather than two
  artificial, unrelated scenarios. Only COMI got this treatment; nothing
  else in the fixture needed pre-2011 history, so the other 5 assets'
  windows weren't extended (per docs/BRIEF.md §10, don't add scope beyond
  what's needed).
- **`disclosure_time_eet`** column added: 6 of the 20 disclosures are after
  the 14:15 EET close.
- **`fixtures/universe.csv`** added: the 5 EGX tickers (simple, never
  delisted), a fictional delisted entity (`OLDIND`, two rows — full listing
  then full-state delisting amendment, per ADR 0011), and a fictional
  pre-listing announcement (`NEWIPO`, `knowledge_date` before
  `listed_from`).

Total price rows grew from 504 to 570 (66 in the 2011 block) — the brief's
"~500 rows" (§2) was a rough target, not a hard cap, and generating the
required scenarios needed slightly more.

## Consequences

- No engine code changed. `packages/core/src` is untouched by this ADR —
  only `fixtures/*.csv` and this documentation.
- These fixtures still aren't wired into `BitemporalStore` by any loader
  (that's Phase 2's leakage-suite-first, then Phase 4's real loader) — this
  audit makes the *committed data* realistic; it doesn't yet make anything
  read it.
- `disclosures.csv` still isn't shaped like `CorporateAction` rows (it
  covers a broader taxonomy than the 8-member `CorporateActionType` enum) —
  that mismatch is pre-existing and out of scope for a fixture-realism
  audit; it's a schema-mapping question for whichever phase builds the
  disclosure ingestion loader.
- Anyone regenerating these fixtures from scratch should keep the EGX
  Sunday–Thursday calendar in mind — it's easy to reintroduce the
  Monday–Friday bug by reaching for a generic "business days" helper.
