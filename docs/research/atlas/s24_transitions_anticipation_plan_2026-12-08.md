# S24 plan: valuation transitions and earnings anticipation (written before running, 2026-12-08)

Owner directive "post-session priorities", items P2-b and P2-c. **Exploratory.** The 2019–2026
data was already used in S23, so no result here becomes a rule. A finding worth keeping goes to the
forward journal or a new pre-registration with unseen data. Each question below is answered
**once**, with the groups and measures fixed here, and each is shown separately for 2019–2022 and
2023–2026. These are not new pattern searches. Ledger: recorded as exploratory (0 confirmatory tests).

Tool: `tools/omie_s23_followups.py transitions | anticipation`. Panel and outcomes as in S23:
quarter-end stock-quarters, next 63 sessions, gross excess over the equal-weighted market, and the
same minus the average stock that quarter ("demeaned"). Intervals 90%, resampling whole dates.

## A. Valuation transitions (healthy re-rating vs speculative overvaluation)

From the fundamental engine on each date and on the date four quarters earlier (same company):
* E = earnings yield × market value (annual earnings known on the date);
* B = book/price × market value;
* M = market value.

Changes over the year: price ΔM, earnings ΔE (only if both E are positive), book ΔB, and the P/E
change (1+ΔM)/(1+ΔE) − 1.

Groups (fixed; a stock-quarter may fall in none):

| group | definition |
|---|---|
| healthy re-rating | ΔM ≥ +30% and ΔE ≥ +30% |
| speculative expansion | ΔM ≥ +30% and ΔE ≤ 0 (or earnings turned negative) |
| cheapening with growth | ΔM ≤ 0 and ΔE ≥ +30% |
| expansion then deterioration | P/E change ≥ +50% and quality percentile fell ≥ 0.2 |
| P/B expansion without book growth | P/B change ≥ +50% and ΔB ≤ +10% |
| everything else with both years known | reference |

Measures per group and period: n, stocks, mean [90%] and median of the demeaned excess, share below 0,
share below −20%.

Continuous check: stock-quarters split into thirds by the P/E change; top third minus bottom third,
demeaned, with an interval, per period.

**Reading:** "healthy vs speculative" is **supported** only if speculative expansion trails healthy
re-rating in both periods with non-overlapping intervals. Otherwise the conclusion is that the
difference is not shown.

## B. Earnings anticipation

The S23 follow-up events (5,987 first announcements, 2019-04 to 2026-09; the reaction starts after
EGX's 14:30 close).

Before the announcement:
* excess return over 20 and 5 sessions;
* value traded in the 5 sessions before against the 60 before that;
* the stock's 6-month relative strength;
* its fundamental value and quality thirds (engine as of the announcement date).

Questions:
1. Does the pre-announcement drift say which way results go? Measure P(profit up > 20% or
   loss-to-profit) by third of the 20-session drift, and the AUC of the drift for good vs bad
   results (good = up > 20% or loss-to-profit; bad = down > 20% or profit-to-loss).
2. Does pre-announcement volume (top third of the volume ratio) carry the same information?
3. After the reaction (+2..+61 sessions), do the drift thirds differ, and does any cell beat the
   1.2% cost with its interval clear of it **in both periods**?

**Reading:** "the market anticipates" if the AUC is above 0.55 with an interval excluding 0.5 in
both periods. A tradable edge needs question 3 to pass in both periods. If it does, that is still
only a lead for a pre-registered forward test, not a strategy.

## Not possible (stated before running)

* Revenue and cash-flow changes at quarterly frequency: annual filings only (D7).
* Market expectations: no consensus estimates for EGX.
* Intraday timing: daily closes only.
