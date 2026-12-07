# S23 follow-ups: results (2026-12-07), EXPLORATORY

Plan: `s23_followups_2026-12-07.md` (commit 6d87522, written before running). Tool:
`tools/omie_s23_followups.py`; full tables in `egx_data/research/s23_followups/*.md` (private).
**Data already seen in S23, so nothing here is new out-of-sample evidence.** Intervals are 90%,
resampling whole formation dates. Not added to the trial ledger: no rule was tested for adoption.

## Summary

| question | answer |
|---|---|
| Are the 4 avoid patterns real against what else could be held? | **Yes, for this sample.** All 4 stay negative after subtracting the average stock each quarter, with intervals below 0 in both periods. Switching out pays even at a 2% round trip (+2.6% to +5.6% a quarter). |
| Are they 4 findings? | **No, about 2.** "value low & quality mid" overlaps none of the others. The other three share 15–55% of their cases. |
| Does matching more of them add information? | Only in the test period (2+ matched −5.7% vs 1 matched −2.9%). In discovery it is the reverse, so this is not established. |
| Does a big 3-month gain predict a fall? | **Only for the top 5%**: −4.6% the next quarter and −8.8% over six months against the market, both intervals below 0. The top 10% and 20% show no reliable effect, and small caps kept rising. **The S23 "winners give back about a fifth" figure was inflated by choosing episodes with hindsight.** |
| Is valuation better at avoiding losses than finding winners? | **Yes, moderately.** The dearest third makes up 44% of the scored quarters that fell more than 20% (34% of all), but 31% of those that rose more than 30%. The cheapest third makes up 35% of the >30% winners against 33% of all: no help finding winners. |
| Which "expensive" is dangerous? | **Becoming expensive within a year (−8.8%, interval below 0) and falling quality (−7.9%, interval just crosses 0).** Growth did not rescue expensive stocks. Speculative runs were not worse on average. |
| Earnings: does the market anticipate or react? | **Both, modestly.** Prices drift the right way in the 20 sessions before (good results +0.8%; profit-to-loss −2.1%). The 2-session reaction is under 1%, and volume rises only 1.2×. After the reaction, good results add +1.4% over 60 sessions, which is **not enough to beat a 1.2% cost with confidence**. No tradable drift, as in the 2026-11-14 pilot. |

## 1. The four avoid patterns

Demeaned excess over the next 63 sessions, gross (the average stock that quarter is subtracted):

| pattern | runs* | discovery | test | 6m / 12m median excess** | liquid / large | gain from switching at 2% |
|---|---|---|---|---|---|---|
| value low & quality mid | 61 | −10.8% [−15.5, −6.7] | −6.3% [−11.9, −0.7] | −23% / −48% | 54% top-third liquidity | +5.6% |
| value mid & rs_1m low | 162 | −8.4% [−14.0, −3.8] | −3.9% [−7.0, −0.6] | −17% / −34% | 64% | +3.7% |
| quality high & rs_1m low | 133 | −6.4% [−9.0, −4.2] | −3.9% [−7.2, −0.6] | −14% / −28% | 67%, 66% large | +2.6% |
| quality high & off_high low | 85 | −10.7% [−14.7, −6.4] | −3.5% [−6.5, −0.5] | −20% / −40% | 71%, 61% large | +4.1% |

\* consecutive quarters of one stock count as one run. \*\* every stock: −10.6% / −20.2% (medians are
negative for most EGX stocks because a few big winners lift the market average).

* Every effect **shrank by about half from discovery to test**. That is the usual decay of a
  discovered pattern, so expect it to shrink again forward.
* The four patterns are mostly **liquid, larger stocks**, so the observations are about stocks
  someone would actually hold. They are not illiquid noise.
* Sectors: real estate, health care and food (value low & quality mid); non-bank financials,
  real estate and IT/media (the "quality high" pair).
* "quality high & …" means a good business whose price is falling. In the S23 lookalike check, the
  ones that kept falling were the more expensive ones. A falling price alone is not the signal.

## 2. After a big three-month gain

Excess over the market after the formation quarter-end; top groups ranked by the past 63 sessions:

| group | next 1m | next 3m | next 6m | next 12m (mean / median) |
|---|---|---|---|---|
| top 5% | −2.5% [−4.9, +0.1] | **−4.6% [−8.9, −0.1]** | **−8.8% [−14.5, −2.9]** | +2.2% / −30.5% |
| top 10% | −0.6% | +0.3% [−3.6, +4.4] | −1.3% | +3.1% / −25.0% |
| top 20% | +0.6% | +1.1% | −0.4% | +3.3% / −22.1% |
| other 80% | +0.1% | −0.2% | −0.0% | −2.9% / −20.2% |

* The top 10% gained **+4.9% in absolute total return** over the next quarter (median), +36.5%
  over 12 months. They trailed EGX30 TR by only 1.8% over 3 months. A big gain does **not** mean
  the stock must fall.
* The risk is wider, not lower: the top 10%'s median drawdown is −21% within 3 months and −37%
  within 12; 32% trailed the market by more than 20% over 3 months (19% for the rest).
* By group (top 10%, next 3 months): **small caps continued** (+8.8% [+0.6, +17.4]), while
  mid and large caps trailed (−4.4%, −3.1%). Real estate and construction continued; food and
  non-bank financials reversed (−7.0% each).
* The two periods disagree (discovery top 10% +4.7%, test −3.1%), so momentum versus reversal is
  not stable on EGX at this horizon.
* **Anti-chasing filter:** supported for forward watch only at the **top 5%**, and only as a
  risk flag ("the top 5% of 3-month gainers trailed the market over the next 3–6 months on
  average; small caps did not"). It is not a reason to sell.

## 3. Valuation and loss risk

Excess over the next quarter, gross:

| value third | discovery | test | share < −20% (test) |
|---|---|---|---|
| expensive | −4.2% [−8.8, +0.4] | −2.5% [−5.5, +0.5] | 24% |
| middle | −3.0% [−5.6, −0.6] | −1.1% [−3.0, +0.6] | 18% |
| cheap | +0.7% [−4.4, +5.8] | −0.3% [−2.6, +1.8] | 15% |
| no score | +0.8% (all periods) | | |

Value × quality, mean excess (all periods). The worst cell is **expensive & mid quality**
(−7.7%, 74% below the market); the best is **cheap & mid quality** (+2.8%). Kinds of expensive:

| kind (most expensive third only) | n | mean [90%] | share < 0 |
|---|---|---|---|
| became expensive within a year | 47 | **−8.8% [−12.8, −5.3]** | 74% |
| quality fell ≥ 0.2 percentile | 51 | −7.9% [−16.6, +1.1] | 76% |
| already expensive a year before | 223 | −3.9% [−7.5, −0.4] | 72% |
| not growing | 332 | −3.4% [−5.8, −1.0] | 70% |
| growing | 247 | −2.7% [−7.0, +1.8] | 67% |
| speculative run (6m and turnover top third) | 109 | +0.3% [−6.1, +7.0] | 64% |

Why expensive & middling quality does badly: the price assumes a better business than the filings
show. Most such cases had just become expensive, through a price rise without the earnings to
match. That is a plausible reading, not a proven cause.

Stocks with no fundamental score (excluded or no filings, two-thirds of the panel) did slightly
**better** than scored ones (+0.8%): the riskiest small stocks also hold the biggest winners.

## 4. Results announcements (5,987 events, 2019-04 → 2026-09)

| kind | n | 20 sessions before | reaction (2) | +2..+60 after | volume × |
|---|---|---|---|---|---|
| profit up > 20% | 2,364 | +0.8% [+0.2, +1.4] | +0.9% [+0.7, +1.1] | +1.4% [+0.2, +2.5] | 1.20 |
| loss to profit | 508 | +1.4% [+0.1, +2.8] | +0.7% | +2.4% [−0.0, +4.8] | 1.14 |
| within ±20% | 1,250 | +0.5% | −0.3% | −1.8% [−3.2, −0.3] | 1.13 |
| down > 20% | 1,371 | −0.7% | −0.4% | −1.4% | 1.07 |
| profit to loss | 483 | **−2.1% [−3.4, −0.6]** | −0.2% | −3.1% [−5.6, −0.4] | 1.03 |

* Medians are negative in every row (−3.8% after good results), so the positive means come
  from a minority of large moves. This is the same skew as the S23 episodes: **good results
  sometimes precede a big winner, but the typical stock does not move much.**
* Bad results are partly priced in before publication (−2.1% over 20 sessions for
  profit-to-loss). That is consistent with leakage or anticipation; the data cannot tell which.
* Revenue, cash-flow and expectation surprises **cannot be measured**: the forms give net profit
  only, and there is no consensus data for EGX.

## 5. Benchmarks (priority 5)

* **EGX70 EWI from 2017-01 and EGX100 EWI from 2020-05**, daily, from TradingView's EGX bars (the
  ADR 0056 tool), saved privately in `egx_data/silver/index_tv/`.
  * Checked against EGX's own published closes: EGX70 within 0.0002% on all 21 shared sessions;
    EGX30 within 0.1% on 99.9% of 4,981 sessions.
  * Both are **price** indices, with no dividends.
  * The gap scanner now reports `gap_*_egx70` and `gap_*_egx100`.
* Our equal-weighted total-return market tracks EGX70 EWI with a 0.96 daily correlation and grew
  ×16.3 from 2019, against ×12.0 for EGX70 EWI. The difference is about the dividend yield.
  EGX30 TR grew only ×4.95. **EGX30 is not representative of EGX stocks: since 2019 the equal-weighted
  market grew about 3× as much.** Any result "against EGX30" flatters small-cap strategies.
* Still missing: sector indices, total-return versions of EGX70/100, and size-matched benchmarks
  (our equal-weighted sector indices stand in).

## What changes (none of it a trading rule)

1. The **C5 forward journal from 2027-Q1** records, before outcomes:
   * the 4 avoid patterns as registered;
   * the top-5% 3-month-gainer risk flag;
   * "became expensive within a year".

   This list was fixed here, on 2026-12-07.
2. Research notes show these flags **beside** the fundamental rank, never folded into it.
3. The S23 statement "winners give back about a fifth" is corrected here: that was hindsight
   selection. The unbiased figure is −4.6% for the top 5% and about 0 for the top 10%.
