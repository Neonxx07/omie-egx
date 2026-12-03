# 50. Research first, trading second: OMIE becomes a stock intelligence engine

Date: 2026-10-30

## Status

Accepted by the repository owner. Changes what drives the roadmap: ADR 0048
(signals are in scope) and ADR 0049 (the prediction journal) stand.

## Context

The first market-driver study
(`docs/research/RESULTS_MARKET_DRIVERS_2026.md`) found, on the 40 stocks
OMIE can study:

* about two thirds of weekly price movement is company-specific;
* the EGX 30 carried 1% of these stocks' large moves since 2021;
* one signal of 48 survived an untouched period, and only provisionally;
* every large company-level fall checked had a dated filing behind it (a
  bonus issue, a regulator's suspension, an audit query). OMIE holds none of
  that history.

The trading track (X1–X7, from 2026-10-27) was building tools around signals
that do not yet exist. The bottleneck is understanding and evidence, not
features.

## Decision

1. **OMIE is a market and company intelligence engine first, a trading
   system second.** Five layers:
   * **market intelligence:** rates, inflation, EGP, liquidity, regimes,
     flows;
   * **company intelligence:** financial health, announcements, contracts,
     debt, competitive position;
   * **price intelligence:** why prices move;
   * **predictive research:** what happens next, with probabilities and
     failure conditions;
   * **decision intelligence:** opportunity ranking, downside, return versus
     cash, no-trade.
2. **Roadmap order:**
   * R-A, Global Research Atlas;
   * R-B, Company Intelligence (a historical timeline per EGX company);
   * R-C, Signal Discovery;
   * R-D, Predictive Research (forecast report card);
   * R-E, Portfolio and protective tools;
   * R-F, Trading interface;
   * R-G, Public platform.

   **New trading features are paused** until a strategy passes historical
   and out-of-sample validation. Maintenance of the existing Eye, scanner,
   pre-trade check and journal continues.
3. **The Atlas is a catalogue, and tests come in pre-registered batches.**
   * Every candidate hypothesis is recorded with its source, exact rule,
     required data and global evidence class before any EGX test.
   * Tests run in batches. Every batch counts toward the multiple-testing
     family of all earlier tests (a ledger of every test ever run).
   * Evidence classes:
     * **Proven:** replicated globally *and* validated out of sample on EGX.
     * **Promising:** credible research, not yet validated on EGX.
     * **Unproven:** theory or anecdote.
     * **Rejected:** failed a rigorous test.
   * Worldwide evidence is never treated as proof for Egypt.
4. **Cause → signal → outcome.** Signal research links a real-world change
   (dated, from a primary source), the observable evidence before the
   market's reaction, and the measured outcome against a benchmark. It asks
   whether the evidence came early enough to act on.
5. **Four achievements, kept apart in every result and journal entry:**
   * a signal that **predicts** a move;
   * one that **explains** a move after the fact;
   * one that identifies **improving or deteriorating fundamentals**;
   * one that is **actionable after costs**.

   Only the last justifies a trading tool.
6. **The journal records hypotheses as well as signals** (extends ADR 0049).
   Each entry carries: hypothesis, signal date, expected direction, horizon,
   expected range, benchmark, and the achievement type it claims. Once
   scored, it adds the actual return, result (correct / incorrect /
   inconclusive) and an explanation. The explanation is written after
   scoring, never edits the prediction, and is labelled as interpretation.
7. **AI agents are researchers, never judges.**
   * They may survey literature, read and type company events, propose
     hypotheses and explain results.
   * They may not declare a signal valid, change a deterministic output, or
     turn a plausible story into a causal claim.
   * Only the deterministic statistics (pre-registered test, out-of-sample
     period, multiple-testing correction, live record) can promote a signal.
   * ESTHMR stays a read-only research aid and never an input (ADR 0048 §5).
8. **External projects lend methods, not conclusions.** QuantConnect LEAN,
   Qlib, vectorbt, OpenBB and Jake's pack are studied for methodology.
   * Code is adopted only through the licence gate. OpenBB fails it and
     stays a methods reference only.
   * No external strategy is assumed to work.

## Consequences

* The next deliverable is the Atlas (`docs/research/atlas/`): at least 50
  methodologies, academic and replication evidence, open-source repositories,
  Jake's mapping, signal catalogues by family, data requirements per signal,
  the testing protocol, and an EGX validation plan.
* Company Intelligence is gated by data access, not engineering:
  * dated disclosure history (EGX's daily request budget, ADR 0046);
  * text-native financial statements (D7).

  Its pace is set by those, and the Atlas says which hypotheses wait on which.
* The community website and public release keep their gates (EGX permission,
  legal advice, D1/D2/D14) and move to the end.
* **Unchanged:** nothing executes orders; publishing trade calls to others
  still needs Egyptian legal advice.
