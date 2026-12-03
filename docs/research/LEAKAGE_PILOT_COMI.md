# Pilot: is there information leakage before CIB's results? (No.)

**2026-10-09.** First test of OMIE's central question: does anything move
*before* an announcement that the market has not yet been told?

## Method

* **Events:** 33 distinct COMI results-filing dates, 2016-11 → 2026-07, from
  EGX's own disclosures (enumerated via ESTHMR). 31 usable (two lack 140
  prior sessions of data).
* **Prices:** EGX `price-volume-points`, raw, adjusted for the four bonus
  issues per [ADR 0045](../adr/0045-corporate-actions-dates-are-primary-ratios-are-corroborated.md).
  Volume adjusted by the same factors.
* **Model:** market model vs CASE30, estimated on sessions −130..−31.
* **Measures:** abnormal volume (z of log volume) and abnormal return, over
  sessions −10..−1 and −5..−1. Reaction = abnormal return over 0..+1.
* **Control:** 987 sessions at least 20 sessions from any announcement;
  5,000 placebo draws of 31 dates each. **A "signal" that also appears on
  random days is not a signal.**

## Result

| measure | announcements | placebo median | placebo ≥ event |
|---|---|---|---|
| abnormal volume −10..−1 (z) | −0.065 | −0.042 | 59.4% |
| abnormal volume −5..−1 (z) | +0.019 | −0.052 | 26.8% |
| abnormal return −10..−1 | +0.50% | +0.20% | 29.8% |

Direction: the pre-announcement drift matched the sign of the market's
reaction in **15 of 31** events — **48%, a coin flip** (one-sided binomial
p = 0.64; correlation −0.07).

**No detectable leakage before COMI results.** Neither volume nor price
behaves differently before an announcement than on an ordinary day, and the
drift does not point towards what the announcement will say.

## Why this null is expected, and where to look instead

COMI is the most liquid, most analysed stock on EGX, and results dates are
scheduled. Analysts forecast the content; the announcement-day reaction is
small (mostly within ±2.4%). That is the *least* likely place to find
leakage, which makes it the right place to check the method — the placebo
behaves, the test can say no.

Leakage, where it exists, is documented elsewhere:

1. **Unscheduled events** — acquisitions, stake sales, capital changes,
   tender offers, regulator actions, trading halts. Nobody can forecast the
   date, so pre-event movement is harder to explain innocently.
2. **Smaller, less-covered companies**, where fewer outsiders produce
   information and insiders are a larger share of what is known.
3. **Insider filings** — disclosed trades by board members and executives
   ahead of events (public after the fact, legal to study).
4. **Flows** — foreign/institutional net selling ahead of market-wide falls.
   The flows archive is only ~26 sessions deep today, which is why the daily
   capture matters: that history cannot be back-filled.

All four need the 223-security universe and ten years of prices, not one
stock.

## Discipline for what comes next

* The signal is defined **before** it is tested, not found by looking at a
  crash afterwards.
* Every result carries its placebo distribution and its trial count, and the
  project's multiple-testing corrections apply (Harvey–Liu–Zhu t > 3.0).
* Output is research evidence, never a trade signal.
