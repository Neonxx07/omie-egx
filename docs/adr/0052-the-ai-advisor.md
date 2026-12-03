# 52. The AI advisor: the owner's right hand, scored like any prediction

Date: 2026-11-04

## Status

Accepted by the repository owner. Amends ADR 0050 §7 ("AI agents are
researchers, never judges") for one role. ADR 0048 (signals in scope), ADR
0049 (the prediction journal) and ADR 0050's research-first order stand.

## Context

The owner's direction, 2026-11-04: OMIE heads towards AI agents that read
the news and the filings and act as an advisor, "a right hand person" who
tells the owner what to do. The agents do not trade.

Evidence on AI trading calls is thin and mixed. Live contests in which
language models traded real money (Alpha Arena, late 2025) saw most of them
lose. Lopez-Lira and Tang (2023) found headline readings predicted next-day
US returns, most in small stocks, with the effect shrinking. On EGX a call
must also clear an estimated median round-trip cost of about 1.2%.
So an advisor is useful only if its record is measured.

## Decision

1. **An AI advisor gives the owner advice: buy, avoid or hold**, with
   reasons, from what OMIE holds (value rank and flags, EGX results history,
   prices, corporate actions, the owner's position). It never places an order;
   the owner trades at their broker.
2. **Every buy and avoid is a journal prediction, written before the
   outcome** (`trader.advisor`, families `advisor:buy` and `advisor:avoid`):
   the stock against cash over 20 sessions, at the advisor's stated
   confidence, against this stock's own historical frequency as the bar. The
   journal's existing rules apply: append-only, scored once, void across a
   corporate action, one open call per stock and family.
3. **The advisor shows its own record with every answer.** Until it has a
   scored record that beats its bar, its advice is labelled unproven.
4. **What the advisor still may not do** (ADR 0050 §7 otherwise stands):
   change the deterministic screen or its flags, declare a signal valid,
   use ESTHMR as an input, or publish advice. Advice is for the owner only;
   advice to others would need a licence from Egypt's Financial Regulatory
   Authority.
5. **First slice (2026-11-04):** on demand, through Claude Code
   (`/omie-advisor`, `tools/omie_advise.py`). A nightly advisor that writes
   into the brief and a news agent that reads every EGX disclosure follow,
   once the owner chooses how they run (a scheduled Claude Code run on the
   owner's subscription, or the Claude API at a monthly cost).

## Consequences

* The owner gets direct advice now, and within a few months a measured
  answer to "is the advisor any good?".
* A bad advisor costs nothing but the owner's attention if the record is
  read; the brief and the skill put it first.
* The advisor is only as good as the data: net profit and P/E today; book
  value, debt and cash flow as statement reading improves.
