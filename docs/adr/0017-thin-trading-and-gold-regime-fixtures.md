# 17. Thin-trading ticker and gold macro-regime fixture blocks

Date: 2026-08-16

## Status

Accepted.

## Context

Two gaps identified ahead of Phase 3a/4:

1. `docs/BRIEF.md` §1 (Phase 4) requires a Dimson/Scholes-Williams
   thin-trading beta correction, because "EGX has many names that don't
   trade daily; naive OLS betas on non-synchronous data are severely
   biased." Nothing in the fixture set exercised this — all 5 EGX tickers
   traded every single fixture day.
2. Phase 3's gold macro-state valuation model has regime-dependence as its
   core premise (§2: drivers are "real yields (dominant in most regimes)...
   macro regime, trend"). The only GOLD fixture data was the 2025 main
   window (84 days, one unremarkable stretch) — not enough to represent
   more than one regime, let alone test that the model's driver weights
   actually shift across regimes.

## Decision

**THINCO** — a new, fictional EGX small-cap ticker, seeded into the same
2025 main estimation window as the 5 liquid peers. ~40% of trading days
(35/84, seeded) get a real price print; the other ~60% are stale: the
exchange was open, nobody traded, so the row repeats the last real close at
`volume=0`, `halt_flag=False`. This is deliberately not represented as a
halt — nothing suspended trading, there simply wasn't a counterparty, which
is a different phenomenon a future engine must tell apart from a formal
suspension. No new schema needed: `Bar`'s existing `volume`/`halt_flag`
combination already expresses "thinly traded, not halted" without a new
field.

**Gold macro-regime blocks** — two dedicated GOLD segments, separate from
the 2025 main window, each a synthetic random walk with a
regime-representative drift/volatility profile (not a reproduction of real
historical LBMA/spot prices — consistent with ADR 0004's synthetic-fixtures
decision):
- 2020-02-03 .. 2020-04-30: positive drift, elevated volatility (stands in
  for the COVID-crash-into-QE regime — real yields went deeply negative and
  gold rallied hard in this window historically).
- 2022-08-01 .. 2022-10-31: negative drift, tighter volatility (stands in
  for the Fed-hiking regime — real yields rose sharply and gold was
  pressured, historically bottoming around this window before recovering on
  central-bank buying, per the World Gold Council's own reporting of record
  2022 central-bank purchases — directly relevant to the WGC adapter this
  precedes).

These use an ordinary Monday–Friday calendar, not EGX's Sunday–Thursday
(`docs/adr/0016`) — gold trades globally, on no exchange's calendar in
particular.

## Consequences

- `eod_prices.csv` grows from 570 to 784 rows and `universe.csv` from 8 to 9
  (THINCO's own listing row). The brief's "~500 rows" (§2) was already a
  soft target exceeded once by the first realism audit; this is a second,
  smaller, similarly justified increase.
- THINCO has no disclosures in `disclosures.csv` — not asked for, and adding
  some wasn't necessary to exercise thin trading specifically.
- The two gold regime blocks are deliberately short (~2-3 months each) sample
  windows, not continuous multi-year daily history — enough to give a
  future model two contrasting regimes to compare without the fixture set
  growing by another ~700 rows for a continuous 2019-2022 series that
  nothing else needs.

## A bug found while building this, worth recording

The generator script originally shared one global `random` stream across
every block. Adding THINCO and the gold blocks *before* the disclosures
block in execution order shifted every random draw disclosures.csv made
afterward — silently moving D008/D009/D010 to different dates than the ones
the SWDY halt / TMGH limit-up / EAST limit-down scenarios were hardcoded
against, breaking the narrative alignment documented in ADR 0016 without
any test catching it (nothing reads these fixtures yet — see ADR 0016's own
consequences section).

Fixed two ways, not just one:
1. Each block now gets its own independent `random.Random(seed)` instance,
   so unrelated blocks can never perturb each other's output again.
2. More fundamentally, `apply_scenarios` no longer hardcodes calendar dates
   at all — it derives the halt/limit-hit dates from the *actual* generated
   disclosure records (`find_disclosure(disclosures, "D008")`, etc.), so the
   scenario dates are correct by construction regardless of what the
   disclosure generator produces. Three disclosures (D008/D009/D010) that
   these scenarios anchor to are pinned to fixed dates inside the price
   window (`PINNED_DISCLOSURE_DATES`) rather than left to the random
   cumulative walk, since that walk runs deliberately wider than the price
   window (disclosures span Feb–Sep 2025; prices only Jan–Apr) and isn't
   guaranteed to land inside it.

Neither the RNG-isolation fix alone nor date-pinning alone would have been
sufficient on its own to prevent a recurrence — RNG isolation stops
cross-block interference, but a future edit to the disclosure generator's
own logic could still move D008/D009/D010; deriving dates from the actual
records is what makes the link durable.

