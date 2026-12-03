# C7 v1: does an F5 veto improve the monthly value portfolio? (preregistered 2026-11-28)

Owner 2026-11-28: "yes register and run the F5 veto". Roadmap §11a rule 17 says a fall card
≥ 60% vetoes a new buy. No type reaches 60% (F5 shows 45%), so that rule can never fire. This
test is the owner-approved replacement: **veto on F5 at any shown chance**. Rule 16 (stop) is
not tested: no rise type passes, so there are no winners to set a stop from. Fixed **before
any return is counted**. Tool: `tools/omie_c7_veto.py`; its first run is the only run of v1.

## Feasibility count made before this file (no returns looked at)

B2-VQ's 912 held stock-months (2019→, `research/b2vq_2026-11-16.parquet`) include 27 where
the stock was in F5 at some session of the same month. The veto will act rarely.

## Portfolio

The registered B2-VQ backtest (`trader.value_quality.backtest`, variant B2-VQ, same data,
sectors, quarantine, `reference/tbill_monthly.csv`), the only monthly top-10 value portfolio
with a history. (The live paper portfolio v1 has none; a pass here is evidence for using the
veto there, not proof.)

## The veto

At each month-end formation session t: a stock **not already held** that was in F5
(`trader.situations`, same inputs as C3) on any of the 20 market sessions up to and including
t cannot be bought that month; the next ranked stock fills the slot (sector cap as usual).
A held stock is never sold because of F5 (rule 17: the veto never forces a sale).

## Outcome

Monthly net return (after costs) of B2-VQ + veto minus B2-VQ, per month. Periods as B2-VQ:
direction 2019–2021, validation 2022–2023, holdout 2024→.

## Pass rule (all of)

1. At least 20 vetoed buys over 2019→ (fewer: **inconclusive**, not used, recorded).
2. Mean monthly difference > 0 in validation **and** in holdout.
3. Over validation + holdout together, the month-block bootstrap (2,000 draws, seed 7) 90%
   lower bound of the mean difference is above 0.

Pass → the veto is proposed for the paper portfolio (owner decides; v1's ledger is never
edited, it would be a new version). Fail or inconclusive → not used. One test in the ledger.

## Limits stated now

Survivors only; price returns (no dividends); B2-VQ itself failed its holdout gate, so a
veto that helps it says little about a portfolio that works.
