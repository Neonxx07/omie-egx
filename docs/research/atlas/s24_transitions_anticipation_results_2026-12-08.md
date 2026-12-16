# S24 results: valuation transitions and earnings anticipation (2026-12-08)

Plan, committed before running: `s24_transitions_anticipation_plan_2026-12-08.md` (0818b7f). Run
once: `tools/omie_s23_followups.py transitions anticipation`. **Exploratory**: 2019–2026 was already
used in S23, so nothing here becomes a rule. Ledger row `s24_explore` counts 0 confirmatory tests.
Research only: nothing here places, suggests or sizes a trade (ADR 0050, 0054).

**Deviation from the plan (disclosed):** in B, each announcement's value and quality thirds come
from the last S23 quarter-end on or before the announcement, not from an engine run on the
announcement date itself. That would have meant one engine run per event date, which costs too much.
The fundamental data can therefore be up to one quarter old.

## A. Valuation transitions: verdict "not shown"

3,405 stock-quarters had both years known. Outcome: demeaned excess return over the next 63
sessions (the stock's excess minus the average stock's that quarter).

| group | 2019–22 mean [90%] | 2023–26 mean [90%] | 2023–26 share < −20% |
|---|---|---|---|
| healthy re-rating (price ≥ +30%, earnings ≥ +30%) | +3.4% [−1.2, +7.0] n=103 | −0.5% [−2.3, +1.4] n=555 | 19% |
| speculative expansion (price ≥ +30%, earnings ≤ 0 or turned negative) | +0.9% [−5.6, +5.5] n=158 | −1.7% [−4.2, +1.0] n=330 | 22% |
| cheapening with growth | −0.4% [−7.8, +3.1] n=117 | +1.1% [−5.1, +8.7] n=69 | 13% |
| expansion then deterioration | −9.3% [−18.9, +3.0] n=14 | −2.6% [−9.0, +2.7] n=40 | 22% |
| P/B expansion without book growth | +2.6% [−8.7, +10.3] n=203 | −1.0% [−3.2, +1.1] n=415 | 25% |
| everything else | −0.6% [−2.5, +1.3] n=742 | −0.2% [−1.5, +1.3] n=1,056 | 20% |

* **Reading rule:** speculative expansion must trail healthy re-rating in both periods with
  non-overlapping intervals. It trails in both periods by 2.5 and 1.2 points, but the intervals
  overlap widely. **The difference is not shown.**
* **P/E-change thirds:** the top-minus-bottom spread is +0.1% [−6.9, +6.3] in 2019–22 and −2.4%
  [−4.6, +0.1] in 2023–26. In 2023–26 the "P/E rose most" third alone is −1.8% [−2.7, −0.8].
  This is one period only, and the spread's interval touches zero. It is a lead, not a finding.
* "Expansion then deterioration" is the worst group in both periods, but it has only 14 and 40 cases.
* Every group's median is negative (−3% to −8%). Single-stock outcomes are skewed: a few big winners
  lift the mean. That is the case for every group here, not just one.

## B. Earnings anticipation: partly yes, but not tradable

5,987 first announcements: 2,872 good (profit up more than 20%, or loss to profit) and 1,854 bad
(down more than 20%, or profit to loss).

| measure before the announcement | AUC 2019–22 [90%] | AUC 2023–26 [90%] | rule: > 0.55, interval excludes 0.5, both periods |
|---|---|---|---|
| 20-session excess return | 0.558 [0.526, 0.585] | 0.538 [0.516, 0.563] | **fails** (2023–26 below 0.55) |
| 5-session excess return | 0.523 [0.498, 0.548] | 0.517 [0.492, 0.543] | fails |
| value traded, 5 sessions vs the 60 before | 0.505 | 0.502 | fails: no information |
| 6-month relative strength | 0.594 [0.565, 0.625] | 0.593 [0.568, 0.617] | **passes** |

* **The 20-session drift carries a small, weak signal.** The share of good results rises from 48% to
  61% (2019–22) and from 63% to 71% (2023–26) across the drift thirds. It does not reach the bar.
* **Volume before the announcement says nothing.** The share of good results is flat across its
  thirds (53–55% and 67%).
* **Six-month relative strength does reach the bar.** Stocks that outperformed over six months
  tend to report better results, steadily across both periods. The likely reading is that
  profit trends persist and prices already follow them. This is not evidence of leaked results.
* **Quality.** The high-quality third reported good results more often (68% and 75%, against 51%
  and 58% for the middle third). The value thirds show little difference.
* **After the reaction (+2..+61 sessions): no cell clears the 1.2% cost with its interval in
  both periods.** The tradable-edge test therefore fails.
  * On the avoid side, bad results in the middle drift third give −3.6% [−6.0, −1.0] in 2019–22 and
    −3.5% [−6.2, −0.9] in 2023–26. That is a loss to avoid, not a gain to buy, and it was found
    after seeing the data.
  * Good results with a strong run-up beforehand do not keep outperforming in 2023–26
    (−0.1% [−2.0, +1.8]).

## What follows

* No strategy and no new flag come from S24. By the plan, a lead can only become a pre-registered
  forward test judged on unseen data.
* Leads worth a forward pre-registration (written, not run):
  1. "P/E rose most" third as an avoid flag;
  2. bad result with a middle drift, avoid over the next quarter.
* Nothing changes in the paper portfolios or the S23 forward journal.
