# 25. Phase 5: one page for every asset, with the empty state as a type

Date: 2026-08-16

## Status

Accepted.

## Context

`docs/BRIEF.md` §5 requires searching an asset and getting one page —
price, fair-value range, evidence, historical event reactions, divergence,
risks, what would invalidate this — simple enough for a non-technical
reader. The Definition of Done requires searching "GOLD" **or** "COMI".

The difficulty is that COMI has price fixtures and **no research engine**.
There is no equity valuation model and no event study (Phase 4b), and real
EGX data acquisition is blocked (`docs/data-sources/egx.md`). So most of
COMI's page has nothing to show.

The tempting failures were: fill the page with something (invent an equity
model, or reuse gold's), or leave sections blank so the page looks broken.

## Decisions

### The empty state is a type, not a null

`core.research.Unavailable` carries a `reason`, a plain-language
`explanation`, and `blocked_by` — what would change the answer. Every
section on the page is `Value | Unavailable`. There is no third state, so a
page **cannot** render a blank or a zero where an answer is missing; the
type system forbids it rather than a convention discouraging it.

`UnavailableReason` distinguishes three cases, and the distinction carries
most of the value:

- `NOT_APPLICABLE` — structurally does not apply. **Gold's fundamental
  analysis is this**: gold has no cash flows, no balance sheet, no earnings.
  That is an *answer*, not a gap, and it is the same reason its model is a
  macro-state model rather than a DCF. Rendered as neutral information, and
  it carries no `blocked_by` because nothing would unblock it.
- `ENGINE_NOT_BUILT` — meaningful for this asset, not yet written. **COMI's
  valuation is this.**
- `DATA_UNAVAILABLE` — engine exists, data missing or not permitted.

Collapsing "gold has no fundamentals" and "the equity model isn't written"
into one blank space would lose exactly what a reader most needs.

### COMI shows raw prices, then stops

No fair value, no divergence, no quality score, computed by any means. The
`Unavailable` for COMI's valuation states *why* the gold model is not reused
— it prices a non-yielding substitution asset from macro conditions, whereas
a bank has cash flows, a balance sheet and a sector, so applying it would
produce a number with no meaning. A test asserts that reasoning is present,
because "nobody got round to it" and "this would be meaningless" are
different statements.

`invalidations` is itself `Unavailable` for COMI: "what would invalidate
this" needs a thesis, and there is none. An empty bullet list would have
implied there was nothing to say.

COMI still shows **risks**, because absence of analysis does not mean
absence of caveats — and they matter more when there is no model to
contextualise them.

### A new package: `omie-research`

The UI must not decide which engines apply to which asset — that is research
logic. That decision needs to see both `omie-core` and `omie-gold`, so it
cannot live in either without inverting the dependency direction. Hence a
thin composition package holding the asset catalogue and view assembly, and
no engines.

The generic fixture loaders moved from `gold.fixtures` to `core.fixtures` at
the same time; they were never gold-specific, only gold-first, and COMI's
prices should not be loaded via the gold package. `gold.fixtures`
re-exports them so existing callers are unaffected.

### The architecture guard now discovers packages

`tests/test_ui_architecture.py` previously hardcoded `{streamlit, core,
gold}`. It now derives the allowed set from the directories under
`packages/`, so adding a package does not require hand-loosening the guard —
and a separate test asserts discovery actually found the expected packages,
so a broken glob cannot silently permit everything.

### Fixture-vs-real is stated per asset, on the page

`DataSource.is_real` is required, not defaulted, and rendered as a prominent
banner. Everything in this repository is synthetic; a page that does not say
so invites a reader to mistake a seeded random walk for a market. Stated per
asset rather than once globally, because the moment one asset gains a real
feed the distinction becomes per-page.

The page also warns when a price series is **not continuous** —
`PriceSummary.is_continuous`, computed in `packages/` since deciding what
counts as a break is a judgement about data, not layout. Both fixture series
are discontinuous (gold's largest gap is 823 days, COMI's 4,999), and
presenting either as one unbroken history would be misleading.

## Consequences

- Adding an engine later changes only the catalogue: the page structure,
  the UI, and every test above stay as they are.
- Two mistakes were caught by tests during this phase and fixed rather than
  worked around: a page-content assertion checked one field for a phrase the
  page states in another (the test was wrong, not the copy), and the
  Hypothesis per-example deadline began firing spuriously as the suite grew.
  The latter is now disabled in a root `conftest.py` with the reasoning
  recorded — per-example store construction is fixture setup cost, not the
  behaviour under test, and a leakage suite that fails intermittently for
  timing reasons is one people learn to re-run instead of read.
- A free-text search box was not built. With two assets a select list is
  simpler for a non-technical reader and needs no matching logic — which
  would otherwise have been either logic in the UI or a package function
  built for a problem that does not exist yet.
