# Batch 2 addendum: value v2 and an answerable pass rule (registered 2026-11-08)

**Written before any Batch 2 outcome is seen.** No value-factor return has
been computed on EGX data: Batch 1 tested price signals; Batch 0 used JKP's
external factors; the paper portfolio's first month has not closed.
[`batch2_fundamentals_prereg.md`](batch2_fundamentals_prereg.md)
(2026-10-30) **stays in force unchanged**. This file adds tests and fixes
what data and statistics forced; it removes nothing.

## 1. Added primary test: B2-V, value on filed earnings

The rules of paper portfolio v2 (`trader.value_v2.RULES_V2`, SHA-256
`8d30a07d79cbf92690f64ecafd693a5b206b15108922386b29ed17298ea8c658`,
[`../paper_portfolio_v2_rules.md`](../paper_portfolio_v2_rules.md)) applied
monthly to history, through the same engine (`trader.paper`), with the
2026-10-30 cost model (broker + half-spread + impact), dividends net of the
10% tax, entry at the close after the formation date. It is the `ni_me`
top-10 variant of the 2026-10-30 file with v1's trap flags.

## 2. The question each benchmark answers

* **Is there a premium?** Monthly net excess over the **equal-weighted
  eligible universe**. Verdict as the 2026-10-30 file: positive in both
  later periods, BH q ≤ 0.10 over the ledger, SPA p ≤ 0.10, turnover cost
  ≤ half the gross excess.
* **Does it beat cash?** Monthly excess over **T-bills**, in EGP and in USD,
  reported as an **estimate**: the mean, its 90% interval (stationary
  bootstrap, `arch`, mean block 3 months, 10,000 resamples, seed 20261108),
  and the probability that a 12-month excess is positive. Also against EGX 30
  and EGX 70.

**Why not a significance bar against T-bills** (as ROADMAP_2027 Phase 1
first proposed): the EGX 30's monthly excess over T-bills, 2008–2026, has a
standard deviation of 8.4%. Over a 48-month sub-period a 90% interval above
zero needs about 2.0% a month (27% a year); a strategy truly earning 6% a
year over cash passes one sub-period 11% of the time and two of three about
3%. Against the equal-weighted universe market risk cancels: at ~3.5%
tracking error a true 0.8% a month is detected 86% of the time over 142
months. A pass rule that a good strategy almost always fails would tell
the owner nothing.

## 3. Periods, fixed by the data held

Point-in-time filed earnings begin with the 2010 results archive and need a
year of forms for twelve months, so the 2026-10-30 direction period
(2005–2015) starts in 2011: **2011–2015 sets direction, 2016–2020
validates, 2021 onward is untouched until the run.** If prices for the
whole market (EODHD) do not reach back to 2011, the start moves to the first
month with prices for at least 80% of the eligible universe, and the run says so.

## 4. Variants, each a ledger row when run

| id | change from B2-V |
|---|---|
| B2-V | as registered |
| B2-V-div | also excludes a stock with no cash dividend paid in the 2 years before T |
| B2-V-cap | at most 3 stocks from one sector; the next eligible stock fills the slot |
| B2-V-regime | in cash while the owner's EGX 30 switch rule is off (Phase 1 regime overlay) |

## 5. What the result may decide

* A premium (section 2, first bullet) makes value v2 **Promising →
  implementable** on EGX; never **Proven** without the live journal.
* The real-money gate (ROADMAP_2027 §4) reads three things together: the
  premium verdict, the estimated excess over T-bills after costs (positive,
  in EGP and USD), and v2's live record being consistent with both.
* Survivorship: OMIE's universe lacks delisted companies; value is among
  the most flattered rules. Stated with every result, with JKP's Egypt
  `ni_me` (delisted firms included) as the cross-check.
