# 49. Every prediction is recorded before its outcome, scored after it, and the live record governs

Date: 2026-10-27

## Status

Accepted by the repository owner, who made it mandatory: OMIE's predictive
knowledge must keep accumulating and improving, every day, by design.
Implements the live track record that ADR 0048 §2 required, and amends
ADR 0044 for one job (below).

## Context

Every signal OMIE emits rests on a backtest over the history it holds. A
backtest can be wrong in ways that only the future shows: the market changes,
the data has a flaw nobody saw, or many setups were tried and the survivors
looked good by luck. The only evidence that cannot be fitted after the fact
is a prediction written down *before* its outcome existed.

## Decision

1. **Every Eye run** verifies the prediction journal, scores every prediction
   whose horizon has passed, and writes the day's new predictions. The Eye has
   no option to skip it (`trader.journal`, called from `trader.eye.build_brief`).
2. **What is predicted:** every scanner signal that fires (actionable or not,
   so the losers stay in the record), and every trend-rule window's call on
   EGX 30 against cash over the next 20 sessions. Each carries the probability
   OMIE claims, the base rate it must beat, its inputs and its data date. New
   kinds of prediction join the same journal under their own family.
3. **The journal is append-only and chained:** each line holds the SHA-256 of
   the line before. A changed, removed or reordered line is reported at the
   top of the brief.
4. **Scored once, by the same rule as the backtest;** voided, with the reason,
   when a corporate action or a data gap of more than 10 days falls in the
   window. A repeat firing while a prediction is open is not a new trial.
5. **The live record governs.** With 30 or more scored predictions, a family
   whose live hit rate beats its base rate with a Benjamini–Hochberg q ≤ 0.10
   (across families) is `live edge`: its signals are actionable even where the
   backtest is thin. One whose live record falls significantly below what
   OMIE claimed is `contradicted`: its signals become `no_edge`, whatever the
   backtest says. The rule lives in `Signal.status`, so no caller can bypass it.
6. **Calibration is measured:** the Brier score of OMIE's claims against the
   Brier score of the base rate ("skill"), per family. Positive skill means
   OMIE's claims are worth more than quoting the base rate.
7. **ESTHMR data is never an input** (ADR 0048 §5); a prediction naming it is
   refused.
8. **The journal is private** (`egx_data/journal/`, gitignored, 0600).

### The daily schedule, and ADR 0044

The Eye needs the warehouse, polars and DuckDB, so it cannot meet ADR 0044's
≤64 MB budget. Measured 2026-10-27 with `/usr/bin/time -l`: **1.5 s, 190 MB
peak, once a day**, nothing resident between runs. The owner accepts this for
the Eye job only (`scripts/omie-eye-schedule`, 18:15, after the 17:30
capture). The capture job keeps ADR 0044 unchanged. Because macOS TCC protects
`~/Documents`, the Eye job needs a one-time Full Disk Access grant to its
interpreter, given by the owner; the job bypasses nothing.

## Consequences

* The first live verdicts need 30 scored predictions per family: at today's
  scan size, months for most stock setups, and about 30 × 20 sessions for each
  trend-rule window, since its predictions do not overlap. Until then every
  family reads "learning"; that is the honest state.
* The record can make OMIE more cautious automatically, and more confident
  only by the same evidence standard as ADR 0048.
* A run on stale data predicts nothing new (the open prediction blocks it), so
  running the Eye twice a day never double-counts.
