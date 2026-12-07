# S23 v1 pre-registration: which pre-move conditions recur before EGX out- and under-performance? (2026-12-07)

**Written before any outcome is computed.** Owner brief 2026-12-07 ("EGX outperformance gap
discovery and historical pattern learning"). No forward return of the panel below has been
calculated; the feature code (`trader.gaps`, `trader.fundamental_score`) is tested on made-up
data only. Known before writing: earlier tests on the same 2019–2026 prices (S19–S22, B2-VQ,
C3; 323 tests, none passing after costs); value + quality (B2-VQ) was "not shown" in 2023–2026.

## Question

Across all EGX stocks held, which conditions observable at a quarter's end, alone or in pairs,
were followed by the stock beating (or trailing) the equal-weighted market over the next
quarter, after costs, in a discovery period, and did that hold in a later period used for
nothing else in this test?

## Data and point in time (fixed)

* Prices: Mubasher daily from 2019-01-01, then EGX's nightly end of day where the two agree
  within 1% on their last shared session; total return (cash dividends after the 10% tax,
  `with_dividends`); dollar-quoted stocks in EGP at EGX's daily rate (D8); D2 bad prints
  excluded from returns. Grid: EGX 30 sessions.
* Fundamentals: `trader.fundamental_score` on the annual figures known on the date (D7
  `known_at`), market value from Mubasher's market cap on the date (dollar listings converted),
  sector from EGX stock-info. Survivors only (D4): companies that left EGX have no prices.

## Observations (fixed)

Each stock at each quarter's last grid session t, 2019-Q4 to 2026-Q2, with a close on t.
**Outcome:** total return from the close of the session after t over 63 sessions, minus the
equal-weighted market's over the same sessions, minus a **1.2% round trip** (realistic,
`cost_model_2026-12-07.md`, EGP 10,000 orders); also reported gross and at 2.0%. Quarters do
not overlap, so a stock gives at most one observation per quarter.

## Features (fixed, eight)

`value`, `quality`, `safety` (the engine's pillar percentiles among ranked companies on t;
missing when the company is excluded or has no filings), `rs_6m`, `rs_1m`, `vol_60`,
`turnover_trend`, `off_high` (`trader.gaps.price_features`). Each is cut into **terciles among
the stocks holding it on t** (low / mid / high). A missing feature puts the observation in no
bucket of that feature.

## Patterns (fixed: 276)

Every single feature tercile (8 x 3 = 24) and every pair of terciles of two different features
(28 x 9 = 252).

## Discovery (2019-Q4 to 2022-Q4) and test (2023-Q1 to 2026-Q2)

1. **Discovery:** for each pattern with at least 40 observations from at least 15 stocks, the
   mean net outcome and a two-sided p-value from a bootstrap of whole quarters (2,000 draws,
   seed 23; `trader.discovery.cluster_bootstrap` against 0) for seek patterns, and the same on
   the gross outcome for avoid patterns (see 3). Benjamini–Hochberg over all 276, q ≤ 0.10,
   separately for the net and the gross p-values.
2. **Seek patterns:** discovery mean net > 0 and q ≤ 0.10 → tested once in the test period:
   **PASS** if, with ≥ 30 test observations, the test mean net outcome > 0, the lower end of
   its 90% quarter-clustered interval > 0, and the median net outcome > 0.
3. **Avoid patterns:** discovery mean **gross** excess < 0 and q ≤ 0.10 (p from the gross
   outcome against 0) → **PASS** in the test if mean gross < 0, the upper end of its 90%
   interval < 0 and the median gross < 0 (an avoid pattern saves its losses, not costs).
4. Everything else: not supported. Patterns are reported with counts, distinct stocks, mean,
   median, 10/25/75/90% quantiles, share positive, the share of the total coming from the five
   best observations, and the sector mix.

## Lookalikes (descriptive, after the verdict)

For each pattern that passes, the observations in it that failed (net < 0) are compared with
those that worked on the other seven features (difference of medians), to see what separated
them. Not a test.

## Episodes and analogs (descriptive, never a verdict)

* **Episodes:** `trader.gaps.episodes` on total return relative to the equal-weighted market,
  63 sessions with a 40% threshold and 250 sessions with 80%, each with the eight features at
  its start, its benchmark returns over the same dates and what followed for 63 sessions.
  Episodes are found with hindsight; they explain, they do not select.
* **Analogs today:** each current stock's eight feature percentiles against every panel
  observation with a known outcome (Euclidean distance; similarity = 1 − distance / √8), the
  25 nearest with at most two per stock, and their outcome distribution. **A similarity is not
  a probability**; no calibrated probability is claimed.

## What a result means (fixed)

* A **PASS** pattern becomes a watch-only line in research outputs and the C5 forward journal
  from the next quarter; never a buy reason before its forward record exists (ADR 0054).
* No pass: conditions on EGX's daily data and annual filings did not predict a quarter's
  relative return after costs out of sample. The episodes and analogs remain as research.

## Ledger

Batch `s23_v1`: 276 discovery tests plus one test per survivor. Ledger total before: 323.

## Known limits, stated before the run

Survivors only; whole-market prices from 2019 only (13 discovery quarters, 14 test quarters:
few clusters, wide intervals); annual filings only (no quarterly figures); market value from
Mubasher; spreads estimated; sectors as of today.
