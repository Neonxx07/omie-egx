# 29. Yahoo as a second source; storing raw, verifying adjustment

Date: 2026-08-17

## Status

Accepted.

## Context

Phase 4a left three blockers: no multi-year EGX history, no corporate
actions, no benchmark. Yahoo Finance carries EGX under a `.CA` suffix and
resolves the first two. The benchmark is handled separately in ADR 0030.

This ADR records what was **verified** rather than assumed — the
instruction was explicit that yfinance's adjustment must not be taken on
trust, and that turned out to matter.

## Findings

### Yahoo publishes no raw price

Measured, not assumed. `Close` (with `auto_adjust=False`) is
**split-adjusted**: at COMI's 2025-12-17 split, EODHD's raw close on
2025-12-16 was exactly 1.1× Yahoo's `Close` for that day — the split factor.
(Real vendor prices are not reproduced in this repository; they are kept
privately under `egx_data/evidence/`.)
`Adj Close` additionally removes dividends (the `Close/Adj Close` ratio
jumps 1.049277 → 1.000000 across the 2026-04-07 dividend), and
`auto_adjust=True` simply returns `Adj Close`.

**Back-adjusted series are not point-in-time stable.** A new split rewrites
every prior value, so the `Close` for 2020 that Yahoo returns today differs
from last year's. A bitemporal store cannot hold a column that silently
rewrites its own history.

### Decision: store the reconstructed raw price

`raw(t) = Close(t) × Π(split ratios effective strictly after t)`, using the
ratios Yahoo itself publishes. This keeps the Yahoo adapter consistent with
the EODHD adapter (which already stores raw per `docs/BRIEF.md` §3) and
makes the two directly comparable.

Validated against EODHD's independently-sourced raw closes: **agreement to
0.0000** on every overlapping date checked.

### Corporate actions are the priority output, and they work

24 dividends and 10 splits for COMI, spanning 2000–2026. Seeded in the same
run as the prices they adjust — ingesting prices without them would leave
the store holding a series nothing can safely compute a return from.

`knowledge_date` is set to the action's effective date, because Yahoo
publishes no announcement date. This *understates* what the market knew
(ex-dividend dates are announced in advance) and is therefore the safe
direction for a leakage guarantee, but it is wrong in fact and is recorded
as such.

Bonus issues and splits are indistinguishable in Yahoo's data — both arrive
as a ratio in `Stock Splits`. The price arithmetic is identical, so only the
*label* is a guess.

### Two real defects in Yahoo's price data

Both found by reconciliation, neither visible in a single source.

**1. The split adjustment boundary disagrees with Yahoo's own action date.**
For COMI's 2025-12-17 split, Yahoo divides `Close` by 1.1 from
**2025-12-08** — nine sessions early. EODHD shows no discontinuity there
(an ordinary small move between 2025-12-07 and 2025-12-08). So the raw reconstruction is correct
after that boundary and **over-adjusted by 1.1 before it**; all 79
`adjustment_convention` discrepancies fell in 2025-08-17 → 2025-12-07 at a
ratio of exactly 1.100000.

The action *dates* are right — EODHD's price jump confirms 2025-12-17 — but
Yahoo's own adjustment is misaligned with them. Detected, not corrected;
correcting it needs a per-symbol audit of each split boundary.

> **Superseded in two ways by ADR 0032**, which ran that per-symbol audit.
> First, this is not a misplaced *boundary*: Yahoo adjusted a bounded block
> and left earlier sessions alone, so the series is internally inconsistent
> rather than offset. Second, the block measured here (2025-08-17 → 2025-12-07,
> 79 sessions) is not the block measured later (2025-12-08 → 2025-12-16, seven
> sessions) — Yahoo's back-adjusted history changed between the two runs. The
> numbers in this section are a vintage, not a property of the ticker.

**2. Closed sessions are padded with stale prices.** Yahoo emits rows for
EGX holidays carrying the previous close at zero volume — three consecutive
sessions at one identical close in the live data. This is vendor forward-fill, the exact
thing `docs/BRIEF.md` §4 forbids, committed before the data reaches us. The
adapter's `halt_flag = volume == 0` rule excludes them from returns, which
is the right outcome by a slightly wrong route: they are non-sessions, not
halts.

### Adjustment verification is separate from adjustment

`egxdata.adjustment` **checks** rather than adjusts, and deliberately shares
no arithmetic with any adjuster: a verifier reusing the adjuster's code
would prove only that the arithmetic is self-consistent. For each action it
compares the observed move across the effective date against the move the
action alone implies, and classifies the series as `UNADJUSTED`, `ADJUSTED`
or `INDETERMINATE`.

`INDETERMINATE` is a real third answer, not a fudge — a small dividend is
genuinely indistinguishable from ordinary trading, and folding that into
either verdict would be a false claim.

Run against the stored raw COMI series: 34 actions checked, **9 unadjusted**
(all splits), worst false return at the 2010 2:1 split. That is the
concrete form of the hazard: a naive event study would read the split's
mechanical fall as an abnormal return on a day nobody lost anything.

### Reconciliation classifies rather than chooses

`docs/BRIEF.md` §4 forbids silently choosing one source. `egxdata.reconcile`
picks none — it classifies each disagreement as `MISSING_IN_A`,
`MISSING_IN_B`, `ADJUSTMENT_CONVENTION`, `PRICE_MISMATCH` or
`VOLUME_MISMATCH`, and says so in its own output.

The classification carries the diagnosis. "142 discrepancies" is useless;
"79 explained by a known split ratio, 5 vendor-padded non-sessions, 2
genuinely unexplained" tells a reader what to investigate. Only the last
category needs a human.

## Consequences

- `yfinance` added to `omie-egx` (Apache-2.0; the whole tree clears the
  licence gate). Its *endpoint* is the concern, not its licence — see
  `docs/data-sources/yahoo.md` §2, which states plainly that this project
  does not satisfy Yahoo's terms the way it satisfies EODHD's, and that an
  owner decision is warranted before anything built on it is published.
- Tests inject the ticker factory, so the suite runs with no network and no
  key. The two defects above are encoded as fixtures, so a future change
  that papers over either one fails.
- `tests/leakage/` extended for the channel corporate actions open: an
  adjustment reaches *backwards* through a whole series, so using an action
  before its `knowledge_date` would retroactively encode the future into
  every prior price.
- **`Bar` still has no `source` field** (outstanding since Phase 4a), so
  reconciliation runs at ingestion rather than over stored data. That is the
  main structural gap remaining in this area.
- The two unexplained price mismatches (2026-06-17, 2026-06-22) are open.

## A licence-gate hole, found while adding this dependency

`yfinance` pulls in `peewee`, which ships **no licence metadata at all** —
no `license` field, no `license_expression`, no classifiers. `pip-licenses`
reports it as `UNKNOWN`, and **the CI gate passed it**.

That is a real gap in the gate, not in `peewee`. The gate is a *denylist*
(`--fail-on="GPL;LGPL;AGPL;…"`), so it fails closed on a known-bad licence
and **fails open on an unknown one** — which is backwards for a check whose
purpose is preventing copyleft from entering `packages/`.

`peewee` itself is fine: its repository `LICENSE` is verbatim MIT and GitHub
detects it as MIT. Verified from source rather than assumed, precisely
because the metadata could not be relied on.

**Not fixed here**, because the fix is a judgement call that belongs with
the owner: adding `UNKNOWN` to the denylist would fail the build today and
require an explicit, documented allowlist entry for every dependency whose
metadata is merely sloppy. That is the right shape — an allowlist rather
than a denylist, per ADR 0003's original reasoning — but it is a CI policy
change, not part of a data-source task. Recorded so it is not discovered
later by something worse than `peewee`.
