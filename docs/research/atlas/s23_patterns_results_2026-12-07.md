# S23 v1 result: which pre-move conditions recur before EGX out- and under-performance? (2026-12-07)

Pre-registration: `s23_patterns_prereg.md` (commit b5edd7d, before any outcome). Run once:
`tools/omie_gaps.py` (panel, discovery, test, episodes, analogs kept privately in
`egx_data/research/s23/`). Method and limits: `s23_gap_discovery_method.md`.

## Verdict

* **Seek patterns: none.** 276 patterns tested in discovery (2019-Q4 to 2022-Q4, 13 quarters);
  no condition, alone or in a pair, beat the equal-weighted market after a 1.2% round trip at
  q ≤ 0.10. **Nothing in EGX's daily data and annual filings picked winners out of sample.**
* **Avoid patterns: 19 found in discovery, 4 PASS in the 2023–2026 test** (14 quarters, gross
  excess return over the next 63 sessions; all three conditions of the prereg met).

| pattern | discovery n | discovery mean | q | test n | test mean | 90% interval | test median | verdict |
|---|---|---|---|---|---|---|---|---|
| value low & quality mid | 40 | −10.77% | 0.031 | 100 | −6.48% | [−12.06%, −0.72%] | −11.15% | **PASS** |
| value mid & rs_1m low | 79 | −7.97% | 0.086 | 121 | −4.23% | [−7.21%, −1.07%] | −9.81% | **PASS** |
| quality high & rs_1m low | 56 | −6.61% | 0.014 | 127 | −4.03% | [−7.40%, −0.88%] | −8.78% | **PASS** |
| quality high & off_high low | 57 | −10.71% | 0.014 | 98 | −3.89% | [−7.05%, −0.82%] | −6.18% | **PASS** |
| value mid & quality low | 69 | −7.51% | 0.043 | 112 | +2.53% | [−1.31%, +6.53%] | −4.48% | FAIL |
| value low & safety high | 52 | −14.81% | 0.014 | 102 | −2.08% | [−7.26%, +2.94%] | −11.23% | FAIL |
| value low & rs_6m mid | 40 | −15.95% | 0.014 | 117 | +1.32% | [−6.39%, +11.10%] | −9.86% | FAIL |
| value low & rs_1m low | 71 | −13.93% | 0.014 | 134 | +0.76% | [−4.79%, +6.40%] | −9.29% | FAIL |
| value low & vol_60 low | 52 | −12.15% | 0.025 | 86 | −2.86% | [−7.07%, +3.04%] | −7.83% | FAIL |
| value mid & turnover_trend mid | 88 | −8.11% | 0.076 | 120 | −0.76% | [−4.45%, +3.16%] | −8.26% | FAIL |
| value low & off_high low | 83 | −11.06% | 0.095 | 150 | −2.81% | [−6.26%, +0.74%] | −10.47% | FAIL |
| value mid & off_high low | 91 | −6.72% | 0.043 | 121 | −3.19% | [−7.86%, +1.31%] | −9.99% | FAIL |
| quality low & rs_6m mid | 64 | −10.04% | 0.014 | 122 | +2.80% | [−4.68%, +12.74%] | −6.24% | FAIL |
| quality low & rs_1m low | 88 | −9.57% | 0.014 | 140 | +5.23% | [+0.36%, +10.45%] | −6.98% | FAIL (reversed) |
| quality low & vol_60 low | 46 | −9.92% | 0.043 | 102 | −3.09% | [−7.37%, +1.94%] | −8.75% | FAIL |
| quality low & turnover_trend low | 60 | −9.31% | 0.014 | 128 | −1.67% | [−4.46%, +1.04%] | −8.63% | FAIL |
| safety mid & rs_1m low | 81 | −9.57% | 0.014 | 133 | −2.81% | [−5.84%, +0.82%] | −7.45% | FAIL |
| safety high & rs_1m low | 62 | −7.72% | 0.064 | 133 | +0.83% | [−3.51%, +5.24%] | −9.19% | FAIL |
| safety mid & off_high low | 77 | −10.65% | 0.014 | 133 | −2.78% | [−5.76%, +0.62%] | −7.17% | FAIL |

"value low" = most expensive third; "rs_1m low" = worst month against the market; "off_high
low" = furthest below the one-year high. Discovery means are net of 1.2%; test figures gross.

## How much to believe the four passes

* **Base rates.** In the test period the average stock-quarter was −0.23% gross against the
  equal-weighted market, but the **median was −6.80%** (−7.73% for companies the engine ranks):
  most EGX stocks trail the equal-weighted market in a quarter, a few big winners pull the mean
  up. So a negative *median* in a pattern says little; the pass rests on the mean and its interval.
* **False passes.** 19 avoid patterns tested at a one-sided 5% level: about **one** false pass is
  expected by chance. Four passed; the patterns overlap (several share "rs_1m low" or "quality
  high"), so they are not four independent findings.
* **By year (test period, mean gross; all stocks shown for reference):**

| pattern | 2023 | 2024 | 2025 | 2026 H1 |
|---|---|---|---|---|
| value low & quality mid | −7.2% | −5.0% | −10.9% | −0.9% |
| value mid & rs_1m low | −3.9% | −4.8% | −0.8% | −10.5% |
| quality high & rs_1m low | −9.3% | −1.1% | +1.6% | −7.6% |
| quality high & off_high low | −7.1% | −1.5% | −3.8% | −1.8% |
| all stocks | −1.0% | −0.1% | −0.3% | +1.0% |

  Only "value low & quality mid" and "quality high & off_high low" were negative every year.
  "quality high & rs_1m low" was flat in 2024–2025.

## What separated losers from survivors in the passing patterns (descriptive)

In both "quality high" patterns the stocks that kept falling were **more expensive**: their value
percentile was 0.29–0.35 lower than those that recovered. A good business that is falling *and*
expensive kept falling; a good business that is falling *and* cheap often did not. That
matches the episode evidence below.

## Episodes (hindsight; explain, never select)

63-session moves of a stock against the equal-weighted market, ≥ 40% and twice its own
volatility, non-overlapping:

| | winners | losers |
|---|---|---|
| episodes / stocks | 553 / 192 | 206 / 123 |
| median move vs market | +75% | −48% |
| median stock total return (market, EGX30 TR) | +104% (+17%, +6%) | −45% (+13%, +5%) |
| next 63 sessions vs market, median | **−19.8%** (17% kept going) | +0.6% (49% kept falling) |
| value traded during / before | 2.4× | 1.1× |
| had a fundamental score at the start | 28% | 30% |
| value percentile, median (scored) | 0.54 | **0.21** |
| in the cheapest third / dearest third | 30% / 25% | **5% / 65%** |
| 6-month and 1-month return vs market before | −14.6%, −5.4% | **+40.7%, +18.2%** |
| an earnings release within −10..+20 days of the start | **39%** | 30% |
| (same window around any quarter-end) | 11% | 11% |
| dividend notice / split-bonus-rights nearby | 2% / 1% | 2% / 1% |
| top sectors | real estate, food, non-bank financials, health care | real estate, non-bank financials, food, construction |

Read with care:

* **Winners mostly give it back.** The median winner lost about a fifth against the market in the
  next quarter; only 17% kept outperforming. Buying after a big move was a losing habit.
* **Losers were expensive and had already run up.** Two-thirds of scored losers were in the
  dearest third, and the median loser had beaten the market by 41% over the six months before.
  A big fall usually follows a big rise in a richly priced stock.
* **Winners were not cheap.** Scored winners were spread evenly across value (30% cheapest third,
  25% dearest). **A value screen avoids losers; it does not find winners** (missed-winner audit).
  72% of winners had no score at all: no filings, excluded, or too illiquid.
* **Earnings releases are near the start of winners 3.5× as often as chance** (39% vs 11%). That is
  an *association*, labelled **plausible**: the release date is real, but nothing here shows the
  figures caused the move, and the release dates come from EGX's announcement archive (D7), which
  misses some company-years.
* 250-session episodes (≥ 80%): 145 winners, 12 losers; too few losers to say anything.

## Today's matches to the four passing patterns (watch-only, 2026-12-06)

* value low & quality mid (11): AXPH, DAPH, GPIM, INFI, ISMA, MEPA, MOED, NINH, RMDA, TWSA, TYCN
* value mid & rs_1m low: 16 stocks; quality high & rs_1m low: 14, including ACTF and POUL
* quality high & off_high low (7): ACTF, DTPP, GGRN, KWIN, MCQE, POUL, VALU

ACTF tops the fundamental ranking yet sits in two avoid patterns: exactly the case where a
research note should show both. **None of this is a sell or buy reason** (ADR 0054); the lines go
to the C5 forward journal from 2027-Q1 and earn trust only from that forward record.

## Analogs (descriptive)

212 stocks matched to their 25 nearest past stock-quarters (≤ 2 per stock, ≥ 5 features known).
The median of analog medians was −7.1% net, i.e. the base rate: most analog sets look like the
typical EGX quarter. 20 stocks had analogs that beat the market more than half the time.
**A similarity is not a probability**; these are not calibrated and are not ranked for action.

## Data changes made after the prereg and before any outcome

Disclosed because the prereg fixed the data:

1. **Corporate actions and glitches.** EGX's end-of-day file and Mubasher's history hold unadjusted
   splits and bonus issues (GTWL, KORA; 87 raw jumps on 70 stocks), 43 wrong previous-close
   references and one-day bad prints (UBEE, DGTZ on 2025-08-28). Prices are back-adjusted from
   EGX's own adjusted previous close (only where the gap is > 8%, no dividend explains it, and the
   session's close fits the reference better than the last close) and one-day glitches dropped
   (`trader.gaps.action_factors`, `glitches`; tests in `test_gaps.py`).
2. **Market value after 2026-11-15.** Mubasher's market caps end there; for the analogs only, the
   engine uses EGX stock-info's market value after that date, and an analog needs ≥ 5 of the 8
   features (was 6). The panel and the verdict are unaffected.

## Ledger

Batch `s23_v1`: 276 discovery tests + 19 test-period tests = **295**. Ledger total 323 → 618.
