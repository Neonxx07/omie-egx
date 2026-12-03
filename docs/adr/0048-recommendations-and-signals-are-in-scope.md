# 48. Owner decision: recommendations and trading signals are in scope

Date: 2026-10-27

## Status

Accepted by the repository owner. **Supersedes `RESEARCH_ETHICS.md` §2
("Never a recommendation") and `docs/BRIEF.md` §5's "never BUY / SELL" for
the new `trader` product only.** Follows the process in `GOVERNANCE.md` §7.

## Context

OMIE was specified as a research instrument that never emits BUY, SELL, HOLD
or a price target. On 2026-10-27 the owner set a new direction: an EGX
trading toolkit modelled on Jake Schincariol's Day Trader skills
([`docs/design/egx-trader.md`](../design/egx-trader.md)), which plans entries
and exits and states the odds of trades. The owner decided that OMIE must
allow recommendations and signals.

The same day, a check of four standard warning signals found they gave **no**
warning before the Sep–Oct 2026 fall and, historically, only tilt the odds
(×1.2–1.4) ([`RESULTS_WARNING_SIGNALS_2026.md`](../research/RESULTS_WARNING_SIGNALS_2026.md)).
A signal shown without its record would therefore overstate itself.

## Decision

1. **Signals and recommendations are allowed**, as a distinct, labelled
   product: the `trader` module of the platform. A signal may say BUY or SELL
   and give an entry, a stop and a target.
2. **Every signal carries its own evidence, or it is not emitted as
   actionable:** how many times the same setup fired before, how often it
   worked over the stated horizon, the unconditional base rate for the same
   security and horizon, the data date it was computed from, and — once
   recorded — its own live paper-trading track record. Below a minimum
   sample, the output is "insufficient evidence", not a signal.
3. **Research outputs stay neutral.** The valuation readings, event pages and
   study results keep the existing guard
   (`core.interpretation.find_verdict_language` and its tests). Signals never
   appear inside research output, and research never silently becomes a
   signal.
4. **No order execution.** Signals are planned and paper-traded only (D13).
5. **ESTHMR data is never a signal input.** Its terms forbid turning its data
   into trading advice; signals use OMIE's own captured data only, and the
   signal record names its inputs so this is checkable.
6. **Publishing signals to other people** (the website, contributors, any
   channel) waits for Egyptian legal advice on investment-advice licensing
   (FRA) — decision D14. Until then signals are for the owner's own use.
7. **Unchanged:** `RESEARCH_ETHICS.md` §1 — insider analysis names
   securities, never individuals; information flow, never accusation. EGX
   insider disclosures are tracked per security.

## Consequences

* `RESEARCH_ETHICS.md` §2, `PRODUCT_VISION.md`, `README.md`,
  `COMMUNITY_TRUST.md`, `ROADMAP.md` and the contributor white paper are
  updated to match.
* The existing verdict-language tests keep passing unchanged; they now guard
  the research half of the product.
* Contributors still may not promote securities or post tips
  (`COMMUNITY_TRUST.md` §8): OMIE's signals are computed, evidenced and
  tracked; community posts are evidence about events.
