# 22. Latest-known-at-`asof` is correct for macro research, including backtests

Date: 2026-08-16

## Status

Accepted — **corrects ADR 0021**, which contained a wrong claim. No code
behaviour changes.

## Context

ADR 0021 documented the gold model's vintage selection (latest vintage
published on or before `asof`) and added:

> **A backtest of this model would need as-first-reported and would need its
> own selector.**

That is wrong, and wrong in a way that would have caused real damage if
someone acted on it — it invites a future contributor to "fix" a correct
implementation by swapping in `as_first_reported`, which would make
backtests *less* accurate while appearing more rigorous.

## The correction

**Latest-known-at-`asof` is the correct default for macro research,
including backtesting.**

Point-in-time correctness is already supplied by the store's
`knowledge_date <= asof` filter, which runs before any vintage selection
happens. Everything that survives that filter was genuinely public at
`asof`. Among those survivors, the *latest* vintage is precisely what a
researcher standing at `asof` would have had on their screen.

Taking the *first* vintage instead would return a number that had already
been superseded by `asof` — something nobody believed at that moment. For a
backtest that is not conservatism, it is a different and less accurate
reconstruction of history.

`BitemporalStore.as_first_reported` remains correct for the question it was
built for (ADR 0008): *what did the market see at the instant of the
original announcement?* — which is what an announcement-reaction event
study needs, because the surprise is measured against the initial print
regardless of later revision. That is a different question, not a stricter
version of the same one.

Restated as a rule:

| Question | Selector |
|---|---|
| What was known at `asof`? | `knowledge_date <= asof`, then latest vintage |
| What did the market react to on announcement day? | `as_first_reported` |

## Verification

Per the instruction not to change working behaviour unless tests
demonstrate an actual bug, this was verified rather than altered.
`test_valuation_uses_the_latest_vintage_visible_and_ignores_later_ones` was
strengthened to assert **both** halves:

- a revision published *before* `asof` **is** used, so the valuation must
  move; and
- a revision published *after* `asof` is **not** used, so it must not move.

The previous version asserted only the second half, which would have passed
even if the model ignored revisions entirely. Both halves pass against the
existing implementation. No behaviour was changed.

## Consequences

- The misleading paragraph in ADR 0021 is struck through in place and
  points here, rather than being deleted — an ADR that was acted on should
  show its own correction.
- The reasoning is also stated at the implementation site
  (`gold.regime.latest_visible_by_effective_date`), since that is where a
  contributor considering the "fix" would actually be reading.
