# 7. "Always both EGP and USD" is not enforced inside `Evidence`

Date: 2026-08-15

## Status

Accepted — flagging a downstream implication now, per §10 ("if a phase
reveals that a later phase's assumption is wrong, say so immediately").

## Context

`docs/BRIEF.md` §1 states the invariant: "Returns carry their numeraire. EGP
and USD, always both, never implicit." But the `Evidence` dataclass is given
verbatim in the same section with a single `numeraire: Currency | None`
field, not a pair. `Bar.currency` is likewise a single `Currency` — correct,
since a bar's raw OHLCV really is denominated in one currency (EGP for EGX
tickers, USD for gold); it's a *return computed from* two bars, or an
Evidence value derived from them, that needs both numeraires.

## Decision

Implement `Evidence` and `Bar` exactly as specified (single `numeraire`/
`currency` field) rather than inventing a paired type not in the brief. The
"always both" invariant is a constraint on how a later engine *uses*
`Evidence`, not a field to add to the type now: an engine that reports a
return should emit two `Evidence` objects (`numeraire=Currency.EGP` and
`numeraire=Currency.USD`), not one `Evidence` with two values crammed in.

No FX rate source exists yet either — CBE EGP/FX (§3) isn't wired up in any
phase built so far, so a EGP→USD conversion couldn't be computed today even
if the type existed.

## Consequences

- Whichever phase first computes a return (event study, gold model) must,
  by convention rather than by type-level enforcement, always emit the EGP
  and USD `Evidence` pair together. There is currently nothing in the type
  system stopping a future engine from emitting only one. Worth a lint rule
  or a thin `EvidencePair`/helper once an engine exists to justify it —
  premature to build against no consumer today.
- CBE FX ingestion is not scoped to a specific phase number in the brief. It
  will need to land no later than whichever phase first needs a real EGP→USD
  conversion (Phase 4, EGX event study, at the latest).
