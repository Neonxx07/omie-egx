# First look at repeating patterns in EGX30 (CASE30), 1998–2026

**2026-10-09.** OMIE's focus is patterns that **repeat**. A pattern is a
trigger and an outcome, measured as a **hit rate** over many occurrences and
compared with the **base rate** — how often the outcome happens anyway. This
is the "law of averages" in its sales sense (a conversion rate that settles
over enough attempts), without the gambler's-fallacy sense ("it's due").

**Method fixed before looking:** daily CASE30 closes, 6,996 returns. Patterns
are found on 1998–2011 and must **repeat** on 2012–2026. Outcome = the next
session closes up. ± is a 95% interval. 15 patterns were examined, so a
couple of rows would look striking by chance alone.

## Base rate

| | 1998–2011 | 2012–2026 |
|---|---|---|
| share of up sessions | 51.4% (n = 3,417) | 54.1% (n = 3,579) |

## 1. "It's due to bounce" — false on EGX

After *k* down sessions in a row, the next session is up:

| k | 1998–2011 | 2012–2026 |
|---|---|---|
| 1 | 43.2% ±2.4 (1,659) | 49.0% ±2.4 (1,640) |
| 3 | 41.8% ±4.2 (529) | 49.3% ±4.8 (418) |
| 5 | 39.0% ±7.1 (182) | 50.5% ±9.7 (103) |

After falls, a rise is **less** likely than on an ordinary day, not more —
the opposite of "due". The effect was strong in the first half and has
weakened to a few points below base in the second.

## 2. Up sessions follow up sessions — repeats

After *k* up sessions in a row, the next is up:

| k | 1998–2011 | 2012–2026 |
|---|---|---|
| 1 | 59.2% ±2.3 (1,756) | 58.4% ±2.2 (1,937) |
| 3 | 59.8% ±3.9 (614) | 58.8% ±3.8 (658) |
| 5 | 55.2% ±6.7 (210) | 55.6% ±6.6 (216) |

About 5–8 points above base in **both** halves. **Caution on the cause:**
index-level persistence is classically produced by thin trading — constituents
that did not trade leave the index lagging, so tomorrow's index catches up
with today's news. That makes the pattern real in the data and largely
mechanical, and it cannot be traded at the stale index level. Testing it on
individual stocks with the thin-trading corrections OMIE already has is what
separates the two explanations.

## 3. Day of the week — Thursday repeats, Tuesday does not

| | 1998–2011 | 2012–2026 |
|---|---|---|
| Sun | 52.2% ±3.8 | 50.1% ±3.7 |
| Mon | 50.1% ±3.8 | 48.1% ±3.7 |
| Tue | 48.5% ±3.7 | **58.1%** ±3.6 |
| Wed | 49.9% ±3.7 | 53.9% ±3.6 |
| **Thu** | **56.5%** ±3.7 | **60.5%** ±3.7 |

**Thursday**, the last session before the Friday–Saturday weekend, was the
standout in the first half (+5.1 points over base) and **repeated** in the
second (+6.4). **Tuesday** shows why the split matters: unremarkable in the
first half, striking in the second. Seen in one period alone it would have
looked like a discovery; across two it is noise.

## What this is not

Up-or-down only, not size of move; price index, not total return; no costs.
These are descriptions of what repeated, not predictions and not trading
rules. The next step is a pattern ledger that records **every** pattern
tested — including the ones that fail — so the trial count is always known.
