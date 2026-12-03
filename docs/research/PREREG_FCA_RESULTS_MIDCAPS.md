# Pre-registration: FCA market-cleanliness test, EGX mid-cap results

**Written 2026-10-09, before any event date was fetched or any result seen.**
The point of writing this first is that nothing below can be tuned to the
answer. Any change after results are seen must be reported as a change.

## Question

Do actively traded EGX mid-caps show abnormal price movements in the sessions
**before** their results announcements more often than on ordinary days,
under the FCA's market-comparison test (`eventstudy.cleanliness`)?

## Sample

* **Securities:** the 10 most liquid (median daily traded value since
  2025-10-01) of the 31 with corporate actions checked against EGX's raw
  prices (`gold/adjusted_prices`, `actions_checked = True`).
* **Peers** for the market comparison: all 31.
* **Events:** results filings (`kind = results`) published on EGX since
  2016-10-01, enumerated via ESTHMR from EGX's own disclosures. Filings on
  the same day are one event; filings within 5 sessions of an earlier one are
  collapsed into it.
* **Exclusion fixed in advance:** an event whose event window contains an
  ex-dividend session (dividends are not adjusted; a dividend drop is not a
  leak).

## Method

| | primary | secondary |
|---|---|---|
| estimation window | sessions −70..−11 | −70..−11 |
| event window | **−2..−1** (FCA) | −10..−1 (OMIE pilot) |
| side | **both** — results can be good or bad, direction unknown in advance | both |
| threshold | 90th percentile | 90th percentile |
| market | CASE30 daily log returns | same |
| prices | split/bonus-adjusted, close only | same |
| placebo | 2,000 draws, seed 7, ≥20 sessions from any event | same |

## Decision rule

Two tests, so each is judged at **α = 0.025** (Bonferroni). Leakage is
indicated only if the **market-comparison** rate exceeds its placebo rate
with one-sided binomial p < 0.025. The own-history rate is reported but is
not the decision statistic: the FCA revised its method in 2024 precisely
because the own-history test mistakes market volatility for leakage.

## Known limitations, stated before the result

* Results dates are often anticipated; pre-event movement can be informed
  analysis rather than leaked information. The test cannot tell them apart.
* `side = both` is weaker than a directional test.
* The universe is today's listing — survivor-biased (ADR 0041).
* Dividends are not adjusted; ex-dividend sessions outside the event window
  remain in the estimation window.
* Thin trading excludes windows rather than scoring them; exclusions are
  reported by reason.

---

## Results — 2026-10-09, run exactly as registered above

No deviations from the plan. Two things the plan's wording covered but a
reader should know: ESTHMR's `results` kind includes JUFO's notices *delaying*
its statements (kept, as registered); and one ISMQ event (2026-09-23) falls
after the CASE30 series ends and is excluded as `history`.

**Sample:** 10 companies, 267 filings → **251 events** after collapsing 16
same-window duplicates; 31 peers; 2,000 placebo draws.

| | primary (−2..−1) | secondary (−10..−1) |
|---|---|---|
| usable events | 242 | 224 |
| excluded | jump 4, missing 2, history 1, thin 1, dividend 1 | + contaminated 12, dividend 7 |
| **market-comparison rate** | **7.0%** | **12.5%** |
| placebo market rate | 7.7% | 9.3% |
| one-sided binomial p | **0.68** | **0.067** |
| own-history rate (not the decision statistic) | 13.2% | 25.9% |
| placebo own rate | 12.2% | 21.1% |

**Decision under the registered rule (α = 0.025 per test): no evidence of
leakage before results announcements, in either window.**

### What this does and does not say

* **Primary window: a clean null.** In the two sessions before results,
  these stocks move unusually *less* often than on ordinary days (7.0% vs
  7.7%).
* **Secondary window: not significant, and not to be promoted.** 12.5% vs
  9.3% (p = 0.067) is above the placebo but fails the registered threshold.
  Reporting it as a finding would be exactly the after-the-fact selection this
  project exists to avoid. If anything, a ten-session drift ahead of a
  *scheduled* announcement is what anticipation looks like.
* **The placebo did real work.** The market-comparison test's baseline is
  **7.7%, not the nominal 10%**, because it requires two percentiles to clear
  the threshold. Compared with the nominal 10%, the primary result would have
  looked "cleaner than chance". Compared with the measured baseline, it is
  simply chance.
* Per-company counts are in the run output; with 5–40 events each they are
  not tested, and no company is singled out.

### Where this leaves the research question

Two nulls now — COMI (31 events) and ten mid-caps (242 events) — both on
**scheduled results**, which are the least likely place for leakage. The
method can say no, and does. The next registered test should target
**unscheduled events** (acquisitions, stake sales, capital changes, trading
halts), where pre-announcement movement is much harder to explain innocently.
