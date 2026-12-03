# OMIE testing protocol: how a hypothesis earns a class

Binding for every test of an Atlas hypothesis (ADR 0050). It exists because
each failure mode below has already happened somewhere: in the literature,
in OMIE's own history (ADR 0031: our own specification produced false
significance), or both.

## 1. Before any data is touched

* **Pre-register** in a dated `batchN_*.md`:
  * exact rule, universe, horizons, cost, periods, statistics, verdict rule;
  * the expected sign, from the source.
* **Count it.** Every test enters `trial_ledger.csv` (batch, hypothesis,
  variant, date). Multiple-testing corrections use the ledger's running
  total, not just the current batch. Deflated Sharpe uses the same count.
* **Variants are tests.** Each extra threshold, horizon or filter is
  another row in the ledger.

## 2. No look-ahead

* A signal uses only data with a timestamp at or before its own close.
  Entry is at the **next** close.
* **Macro series:**
  * IMF and World Bank values are used one month late (CPI) or two months
    late, unless a publication date is held;
  * CBE decisions on their announcement date;
  * FX re-dated to the Egyptian day (ADR 0047).
* **Disclosures** are dated by their first public timestamp, never by the
  period they describe.
* **Financial statements** are used from their filing date, or fiscal
  year-end + 4 months where it is unknown.

## 3. Survivorship and data integrity

* **Survivorship:** OMIE's universe is today's listed companies, so
  delisted firms are missing. Every result states this; reversal, value and
  distress rules are the most flattered. The JKP Egypt factors include
  delisted firms and serve as the cross-check.
* **Corporate actions:**
  * a window containing a quarantined session is ineligible (an
    unexplained jump, or an action without a factor);
  * rights issues need their TERP factor (documented ledger);
  * splits and bonuses are confirmed against EGX's own raw step.
* **Dividends are missing** (price returns). This biases against
  high-yield, value and low-volatility rules; it is stated, never ignored.
* **Carried-over closes** (no trade) are not returns. A window must be
  mostly real trades.

## 4. Statistics

* **Three periods:**
  * the first only sets direction;
  * the second validates;
  * the last is untouched until the run.
* Walk-forward where a rule has parameters.
* **Inference:**
  * whole calendar months are resampled (stocks in one month share a
    market);
  * Newey-West t for time series;
  * a joint test across all rules tried: White's Reality Check, Hansen SPA
    or Romano–Wolf StepM. Implementation pending: `arch` needs an owner
    licence decision; otherwise written in `packages/inference`.
* **Bars:**
  * Benjamini–Hochberg q ≤ 0.10 across the family and the ledger;
  * the Harvey–Liu–Zhu hurdle t ≥ 3 for anything called "holds";
  * report the hit rate, median **and** mean (a right-skewed edge is a
    different thing from a high hit rate).
* **Cross-sectional signals:**
  * monthly Spearman IC, IC information ratio, decay over 1–12 months;
  * long-only top bucket minus the equal-weighted universe (EGX shorting is
    largely unavailable).

## 5. Costs and capacity

* **Net of:**
  * broker fees + EGX/MCDR/FRA + stamp duty (`trader.costs`);
  * an estimated half-spread on each side (Roll on closes now, Corwin–Schultz
    once OHLC history exists);
  * impact growing with order size relative to 20-day value traded.
* A trade above 10% of 20-day value traded is not counted.
* **Price limits:** an entry on a limit-up day may be unfillable. Results
  are reported without such entries, and with entry one session later.

## 6. What a result may claim

| achievement | what it means | can it justify a trading tool? |
|---|---|---|
| **predicts** | the signal comes before the move, out of sample | not alone |
| **explains** | it accounts for a move after the fact | no |
| **fundamentals** | it identifies improving or deteriorating companies | not alone |
| **actionable** | predicts, net of costs, long-only, out of sample, and confirmed by the live journal | **yes** |

## 7. Classes

* **Proven:**
  * replicated globally;
  * actionable on EGX in OMIE's own out-of-sample test;
  * confirmed by ≥ 30 scored live journal predictions (ADR 0049).
* **Promising:**
  * credible global evidence; **and**
  * either Egypt factor evidence (JKP `egy` "holds"/"supported") or an
    OMIE result that repeated but has not met every bar.
* **Unproven:** theory, anecdote, or Egypt evidence that is weak, unstable
  or against.
* **Rejected:** failed a rigorous OMIE test (direction flipped out of
  sample) or failed the live record.

A class changes only by a recorded test. AI agents propose and explain;
they never change a class.
