# The EGX 30 trend rule vs buy-and-hold vs cash (2005–2026)

**Run 2026-10-27.** The rule is textbook and was not fitted: hold EGX 30 while
its close is above its N-session average, otherwise hold cash at the T-bill
yield (IMF series to 2025-08, then 19% — the CBE overnight deposit rate);
act at the next session; 0.3% cost per switch. Source data: OMIE's CASE30
history (EGX BFF) and captures; T-bill yields from the IMF in the store.
Recomputed live by `trader.regime.backtest` on every `tools/omie_eye.py` run.

## Results, in EGP

| period | buy-and-hold | trend rule (200-day) | cash |
|---|---|---|---|
| 2005–2015 | 9.3% / year | **18.4%** | 10.5% |
| 2016–2026 | 21.1% | **23.6%** | 18.5% |
| 2005–2026, starting after the average is built | 14.2% | **20.2%** | 14.4% |

Worst fall from a peak: buy-and-hold about −70%; trend rule about −26% to −29%.

Sensitivity, 2005–2026, trend rule per year: 100-day 21.0–23.8%; 150-day
17.8–20.3%; 200-day 19.1–21.0%; 250-day 17.3–19.0% (0.6% vs 0.3% cost per
switch). Every variant beat cash.

In USD the ranking is the same and every figure is much lower (pound
depreciation): buy-and-hold ~1.7%/year, trend rule ~5.2%, cash ~3.1%.

## What this says, and does not

* Measured: on this history, being in EGX 30 only while it trends up beat
  both holding it and holding cash, in both halves and for every average
  length tried — mostly by **avoiding the deep falls**.
* The average gain is about **1.5% a month**, roughly what cash pays at
  today's 19%; the rule's advantage is a few percent a year, not "a few
  percent every month". About a third of months are losing months.
* Not included: dividends (CASE30 is a price index), taxes, the cost of
  holding an index basket or ETF; results depend on the start date (2005 was
  a very strong year).
* One rule on one market's history is not proof of a future edge; this is a
  record, kept up to date by every run.
