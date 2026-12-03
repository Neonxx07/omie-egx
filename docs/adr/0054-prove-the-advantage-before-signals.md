# 54. Prove an advantage before producing signals

Date: 2026-11-16

## Status

Accepted by the repository owner (2026-11-16 decision after the cards v1 and B2-VQ
results). ADRs 0049, 0050, 0052 and 0053 stand. Roadmap §11a stands except where this ADR
adds a stricter rule.

## Context

The first real runs found no tradable advantage: B2-VQ "not shown", and in cards v1 only F5
passes, barely. The audit (`docs/research/atlas/audit_2026-11-16_data_and_c3_method.md`)
found data and method weaknesses that could make a chance look better than it is:
survivorship, bad prints, missing dividends, no multiple-testing correction, and no money
benchmark.

## Decision

The objective is not more signals. It is a system that can prove **when, why and under what
conditions** it has a genuine investment advantage.

1. **Forward journal first (C5).** R3 and F5 are tracked forward in a hash-chained paper
   journal: every signal, entry price, timestamp, expected direction, and performance at 1,
   4, 8 and 12 weeks. Watch-only: nothing is shown as an action and nothing is traded.
2. **Data before strategies.** No new strategy until the data fix list D1–D7 of the audit
   is done or its limit is written in `docs/research/atlas/data_limitations.md`:
   unmapped tickers and failed downloads, delisted companies, dividends, corporate actions
   and split adjustments.
3. **Audit every method** for look-ahead, survivorship, multiple testing, costs and
   benchmark fairness before its results are trusted.
4. **Out of sample, walk-forward.** Development data and validation data are separate and
   named at registration. A new version is developed on years ≤ Y and validated on later
   years with a gap equal to its longest holding window. The final period is touched once.
   A validation result is never used to tune the same strategy; a change after seeing it
   is a new version, validated on data it has not seen.
5. **Benchmarks.** Every strategy reports its net result against Egyptian T-bills, EGX30
   and equal-weight buy-and-hold of its own pool, over the same days, after trading costs,
   with dividends once D5 exists (until then each table says "price only").
6. **No new technical indicators or arbitrary trading rules.** Future research is on
   fundamental value, earnings quality, cash flows, liquidity, institutional activity,
   corporate events and macro relationships. Registered price-based types (R4, F3, D1, D2,
   U1, Trend and Stretch features) keep their recorded results; none is added.
7. **Money stays in the existing low-risk allocation (T-bills)** until a strategy
   shows a statistically credible, repeatable net advantage: it passes its registered
   validation, its forward record, and the benchmark table, with the number of tests stated.
8. **No silent changes.** Every change to a registered rule is a new numbered version;
   old versions and their results are kept. A strategy becomes a live card only on
   evidence: validation passed **and** a forward record of at least 30 matured calls that
   meets its registered promotion rule.

## Consequences

* C6 (nightly cards) shows no action card until rule 8 is met; it may show "No clear
  signal" lines and the forward journal's status.
* A rule like cards v1's pass rule needs a family-wise correction in its next version
  (audit B7).
* Research time moves from new rules to data repair and to the fundamental and event data
  that the Atlas found to work in Egypt (ADR 0050).
