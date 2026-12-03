# Batch 1 results — exploratory pilot (2026-10-30)

**Classification: exploratory.** No hypothesis is upgraded to Proven by
this run (owner instruction). The confirmatory run repeats it unchanged at
about 150 stocks and gets its own report.

## Frozen configuration

| item | value |
|---|---|
| hypotheses | [`batch1_prereg.md`](batch1_prereg.md), unchanged |
| runner | `tools/batch1.py` at commit `eb3b8eb` (committed before the run; `runner_uncommitted = false`) |
| dataset snapshot | SHA-256 (first 16 hex) of 9 inputs, stored in `egx_data/research/batch1_pilot.json` → `config.inputs_sha256_16`: adjusted prices, quarantine, index history, securities, corporate actions, macro store, JKP file |
| sample | 40 securities with action-checked EGX history (24 food and beverage, 6 construction, 6 real estate, 4 other; **2 of 31 EGX 30 members**); session grid 2005-01-02 → 2026-10-29 |
| periods | 2005–2015 sets direction · 2016–2020 validates · 2021–2026 untouched until the run |
| costs | 0.308% round trip (broker + EGX/MCDR/FRA + stamp at EGP 50,000), plus, for "after spread", each stock's Roll spread estimated on 250 sessions of closes (median **1.19%**; the median replaces an undefined estimate) |
| multiple testing | Benjamini–Hochberg over the ledger: 71 earlier tests + 22 primary tests now = 93. The earlier tests' p-values are entered as 1, which is conservative |
| joint test | Hansen SPA and Romano–Wolf StepM (`arch` 8.0.0; stationary bootstrap, block 6, 2,000 draws, seed 20261030) on the three monthly long-only strategies, test period |

**Corrections after the first execution.** Both were implementation errors;
no hypothesis or setting changed. Commit `eb3b8eb`.
* **Item 8:** event windows where the stock had no price yet produced NaN.
  They are now skipped.
* **Item 9:** the first run used the IMF average *deposit* rate as the CBE
  rate. It drifts in small steps, so "cuts" fired in 127 months. It now uses
  the IMF *discount* rate, with a cut being a fall of ≥ 0.25 points: 22 cuts
  since 2005, matching the known easing cycles of 2009, 2013, 2018–20 and
  2025.

**Limitations that apply to everything below:**
* survivorship (today's listed stocks only);
* price returns without dividends;
* mostly small caps;
* the price-limit regime table is unverified, so a ±9.5% day is a labelled
  proxy for a limit day;
* Roll spreads on closes are noisy estimates.

## Results

### 1. The 20-day breakout: what drives it, and does it survive costs?

| subgroup (5-session hold) | 2005–15 | 2016–20 | 2021–26 (untouched) | verdict |
|---|---|---|---|---|
| all breakouts | +0.21% | +0.29% | **+0.98%** (p 0.001) | (as before) |
| low MAX (not lottery-like) | +0.14% | +0.10% | +0.92% (q 0.11) | repeated, not significant |
| high MAX | −0.06% | +0.12% | +0.82% | rejected |
| volume-confirmed | +0.06% | −0.05% | +0.98% | rejected |
| not volume-confirmed | +0.45% | +0.89% | +0.98% | repeated, not significant |
| liquid third | −0.17% | +0.01% | +0.71% | rejected |
| illiquid third | +0.08% | +0.72% | +1.32% | repeated, not significant |
| **all, after estimated spread** | **−1.29%** | **−1.07%** | **−0.61%** | **not actionable** |

* **It is not a lottery effect.** Low-MAX breakouts do at least as well as
  high-MAX ones.
* **"Volume confirmation" adds nothing.** The breakouts that repeated were
  the ones *without* a volume surge.
* **It leans illiquid,** which is exactly where trading costs are highest.
* **After each stock's estimated spread, the average breakout trade loses
  in every period.** At today's estimated costs, the only provisional price
  signal is **not actionable**.
  * It stays a research lead (it predicts relative to the base rate).
  * Any live test must score it after spread.
  * Real spreads, from OHLC, which OMIE holds only since 2026-10-08, will
    settle whether Roll overstates them.

### 2. Momentum and the 52-week high (monthly, long-only top third minus equal-weight)

| signal | mean monthly IC 2005–15 / 2016–20 / 2021–26 | long-only net a month, 2021–26 | verdict |
|---|---|---|---|
| 3-1 momentum | −0.012 / −0.004 / −0.038 | −0.70% | rejected (long-only); IC repeated but **negative** |
| 12-1 momentum | +0.024 / +0.017 / −0.021 | −1.29% | rejected |
| 52-week high | +0.024 / +0.018 / +0.010 | −0.19% | IC repeated (positive, not significant); long-only rejected |

* **The joint test confirms it:** SPA p 0.55 (consistent) and StepM finds
  no strategy better than holding the equal-weighted universe.
* **Monthly momentum does not work on these 40 stocks.**
* **Data check against JKP's independent Egypt factors:** correlations of
  OMIE's long-short versions are 0.13 (3-1), 0.22 (12-1) and 0.31 (52-week
  high).
  * Low, but not a sign of a data defect: 40 small caps, equal-weighted,
    against JKP's 60–140 value-weighted stocks.
  * The proper check is the confirmatory run at ≥ 150 stocks.

### 3. Crash risk (Chen–Hong–Stein), next half-year negative skewness

* **Past 6-month gains → more crash-prone next half-year:** positive in all
  three periods (t 3.29, 0.93, 0.74). Repeated, but significant only in the
  first.
* **Rising value traded:** wrong sign; rejected.
* Directionally consistent with the market-driver finding that strength
  precedes company-specific crashes. Not yet a validated risk tool.

### 4. After a limit-sized day (|r| ≥ 9.5%; entry at the next close)

* **First limit-up day, next 5 sessions:** +0.46% / +0.56% / +0.47% above
  base in the three periods. Repeated, never significant: **mild
  continuation, not Farag's reversal.**
* **First limit-down day:** rejected; the sign flips.
* **Consecutive limit runs:** too few and too noisy (n 21–109).
* **Caveat:** this uses the proxy until EGX's limit-regime circulars are
  verified.

### 5. High-volume return premium (next 20 sessions)

High-volume days: +0.40% / −0.02% / +0.32% versus base. **Rejected** (the
sign flipped in 2016–2020).

### 6. Range-forecast calibration (share of outcomes inside the band)

| model | 5 sessions, 80% / 95% band (2021–26) | 20 sessions, 80% / 95% band (2021–26) |
|---|---|---|
| stocks, EWMA, normal | **0.805 / 0.909** | 0.764 / 0.867 |
| EGX 30, EWMA, normal | 0.796 / 0.900 | 0.696 / 0.855 |
| EGX 30, GJR-GARCH, Student t (refit yearly) | **0.806 / 0.928** | **0.768 / 0.928** |

* **80% bands at 5 sessions are already about calibrated.**
* **95% bands are too narrow** (fat tails), worst at 20 sessions.
* **GJR-GARCH with Student-t tails is the best of the three** and close to
  nominal for the EGX 30.
* **Decision input for the forecast report card (R-D):** use
  Student-t / GJR-type ranges, not normal EWMA, and widen 20-session tails.
* 1–3% of windows contain a limit-sized day (censoring), as reported in the
  JSON.

### 7. Calendar (EGX 30; the equal-weighted covered stocks agree)

| test | 2005–15 | 2016–20 | 2021–26 | verdict |
|---|---|---|---|---|
| Thursday vs other days | +0.17%/day | +0.13% | +0.21% (p 0.009) | **repeated in all three, q 0.16 after the 93-test correction** |
| turn of month | +0.14% | +0.08% | −0.05% | rejected |
| Ramadan mean | +0.02% | −0.17% | −0.15% | rejected |
| Ramadan variance (ratio) | 0.68 | 0.88 | **1.74** | rejected: calmer before 2021, more volatile since (the 2023–24 Ramadans fell in devaluation periods) |

**Thursday is the most persistent calendar pattern.** Its daily size is
small next to costs; it is a timing fact, not a strategy.

### 8. Bonus/split ex-date drift (applied actions, log CAR vs EGX 30)

| window | 2005–15 | 2016–20 | 2021–26 |
|---|---|---|---|
| −20 to −1 sessions before the ex-date | **+5.1%** (p 0.03) | +3.5% (p 0.05) | +2.7% (p 0.44) |
| 0 to +60 after (primary) | −15.3% (p 0.003) | +2.2% | −5.5% |

* **Primary test (drift after):** rejected; the sign flipped in 2016–2020.
* **Observation, not pre-registered, so it cannot count here:** prices rose
  *before* the ex-date in all three periods, a "buy the rumour" pattern.
  It goes into Batch 2 as a pre-registered hypothesis, measured from the
  **announcement** date once disclosure history exists.

### 9. CBE easing and the real rate: a regime record, not a significance test

EGX 30 log return minus T-bills, over the next 12 months:

| regime | EGP | USD |
|---|---|---|
| within 6 months after a discount-rate cut (74 months) | **−12.3%** | +1.6% |
| no recent cut (162 months) | +0.5% | +0.7% |
| real rate negative (80 months) | **+6.0%** | +0.1% |
| real rate positive (83 months) | **−8.1%** | +2.4% |

* **Cuts came in crises** (2009, 2013, 2020 COVID), so "after a cut" mostly
  measures the crisis, not easing. A confound that cannot be separated with
  about 6 cycles.
* **A negative real rate went with equities beating cash in EGP, not in
  USD:** the inflation-hedge pattern in nominal terms.
* Both are records for the regime section of the Eye, **not** signals.

## Classification changes (Atlas)

| hypothesis | before | after this pilot |
|---|---|---|
| `breakout_20d` | Promising | **Promising, not actionable after estimated spread** (needs real spreads and the live test) |
| `momentum_3_1` | Promising | **Unproven (pilot rejected long-only; IC negative)** |
| `momentum_12_1`, `high_52w` | Unproven | Unproven (pilot rejected long-only) |
| `crash_risk` | Promising | Promising (past-return part repeated, not significant) |
| `limit_hit` | Promising | Promising (mild continuation after limit-up, repeated) |
| `hv_return_premium` | Promising | **Rejected (pilot)** |
| `volatility_range` | Promising | Promising: **5-session 80% bands calibrated; use t-tails/GJR** |
| `day_of_week` (Thursday) | Unproven | **Promising (repeated in all periods, not significant)** |
| `turn_of_month`, `ramadan` (mean) | Unproven | Rejected (pilot) |
| `bonus_drift` (after ex-date) | Promising | Rejected (pilot); pre-ex run-up is a new Batch 2 hypothesis |
| `cbe_easing`, `real_rate_regime` | Unproven | Unproven (record only; crisis-confounded) |

## What this changes

1. **No price signal on these 40 stocks is actionable after realistic
   costs.**
   * It confirms the Atlas conclusion: Egypt's evidence is in fundamentals
     (R-B).
   * It confirms the plan: price research continues only for risk tools
     and forecasts.
2. **Range forecasting works well enough to build** the forecast report
   card (R-D), with t-distributed tails.
3. **Ledger:** 93 tests so far. Every future batch is corrected against all
   of them.
