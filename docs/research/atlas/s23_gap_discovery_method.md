# EGX outperformance gaps and pattern learning: method, coverage and limits (S23, 2026-12-07)

Answers the owner's brief "EGX outperformance gap discovery & historical pattern learning".
Result: `s23_patterns_results_2026-12-07.md`. Rules fixed beforehand: `s23_patterns_prereg.md`.
Research only: nothing here places, suggests or sizes a trade (ADR 0050, 0054).

## 1. What was reused, what is new

Reused: `trader.discovery` (`find_moves`, `Aligned`, `cluster_bootstrap`), `trader.fundamental_score`
(point-in-time pillars), `with_dividends` (total return after the 10% tax), D2 bad-print list, D7
`known_at` publication dates, D8 EGP-per-USD rate, EGX30 TR index, T-bill file
(`egx_data/reference/tbill_monthly`), cost model (`cost_model_2026-12-07.md`).

New: `packages/trader/src/trader/gaps.py` (pure maths, 7 tests in `test_gaps.py`) and
`tools/omie_gaps.py` (data loading and the five commands `scan`, `episodes`, `panel`,
`test --run`, `analogs`). Outputs are private under `egx_data/research/s23/`.

## 2. Gap scanner (`scan`)

For every stock with prices on the latest session (223 on 2026-12-06): total return and price
return over 1w, 1m, 3m, 6m, 1y and year to date, and the gap against **EGX30 TR**, the
**equal-weighted market**, its **sector** (equal-weighted, sectors with ≥ 4 stocks) and
**T-bills after tax**; plus one-year maximum drawdown, 60-session volatility, median value traded
and an order-size capacity. Every return, stock or benchmark, runs between the same two sessions;
a window counts only if the stock traded on at least half its sessions. Dollar-quoted stocks are
converted to EGP at EGX's daily rate.

**EGX70 / EGX100 (added 2026-12-07):** EGX70 EWI from 2017 and EGX100 EWI from 2020-05 (TradingView's EGX
bars, checked against EGX's own closes; price indices, no dividends) give `gap_*_egx70` and
`gap_*_egx100`. Sectors are today's, not as of each date.

## 3. Episode definitions (`episodes`)

A stock's total-return index divided by the equal-weighted market's; `find_moves` takes the
largest non-overlapping windows whose relative move clears the threshold and twice the stock's
own trailing volatility. Two horizons: 63 sessions / ±40% and 250 sessions / ±80%. Each episode is
**one case** however many days it spans (no pseudo-replication). Recorded per episode: dates,
relative move, stock / market / EGX30 TR returns over the same dates, the 63 sessions after,
value traded during vs before, sector, and the eight features at the **month-end before the
start**. Episodes are found with hindsight: they explain, they never select.

## 4. Data coverage and cleaning

| item | coverage | limit |
|---|---|---|
| prices | Mubasher daily 2019-01 → 2026-11, then EGX end of day where the two agree within 1% | whole market from 2019 only; survivors only (74 leavers unpriced) |
| corporate actions | back-adjusted from EGX's own adjusted previous close (gap > 8%, not a dividend, close fits the reference) | an action with no adjusted reference is missed; POUL merger factor still pending |
| bad prints | D2 list + one-session glitches (> 50% jump undone next day) dropped | — |
| fundamentals | annual filings as known on each date (D7) | 28–30% of episode starts have a score; no quarterly figures |
| market value | Mubasher market cap to 2026-11-15, EGX stock-info after | — |
| events | EGX statement announcements, D5 cash-dividend notices, corporate actions | some company-years undated; no news text, no insider data in this run |
| T-bills | 91-day, after 20% tax, monthly, spread per session | needs regular refresh |

## 5. Forensic method and evidence labels

For each episode: conditions before the start (features, prior trend, turnover), what moved during
(turnover ratio), what followed (63 sessions), and events within −10..+20 calendar days of the
start, compared with the **same window around every quarter-end** (the base rate). Labels:

* **verified**: a dated, documented cause (e.g. a split with EGX's adjusted reference). Used only
  for data cleaning here.
* **plausible**: a real dated event close to the move, more often than the base rate (earnings
  releases near winners: 39% vs 11%). Not shown to cause the move.
* **correlation**: a feature pattern that recurs (e.g. losers are expensive and had risen).
* **unknown**: everything else; most episodes have no dated event at all.

## 6. Statistics

* Quarterly panel: each stock at each quarter's last session, 2019-Q4 to 2026-Q2 (5,208
  observations); outcome = next 63 sessions' total return minus the equal-weighted market's,
  entry the session after, net of a 1.2% round trip (also gross and at 2.0%).
* Features cut into terciles per date; 276 patterns (24 single + 252 pairs).
* p-values from a **bootstrap of whole quarters** (2,000 draws, seed 23), so stocks moving
  together in one quarter count as one cluster; **Benjamini–Hochberg q ≤ 0.10** over all 276.
* Discovery 2019-Q4 to 2022-Q4; test 2023-Q1 to 2026-Q2, used once. A pass needs the mean, the
  90% interval's far end and the median all on the right side.
* Reported for every tested pattern: count, distinct stocks, mean, median, 10/25/75/90%
  quantiles, share positive, top-five share, sector mix.

## 7. Anti-bias controls

Pre-registration committed before outcomes (b5edd7d); one run; ledger row `s23_v1` (295 tests,
total 618); features use sessions ≤ t and filings known on t; entry the session after t;
non-overlapping quarters and episodes; costs in the seek test; multiple-testing control; data
fixes made after the prereg are disclosed in the result. **Not controlled:** survivorship (no
leaver prices: long results flattered, avoid results possibly understated), today's sectors,
restated figures in Mubasher statements, the owner and Claude having seen 2023–2026 prices in
earlier tests (S19–S22, B2-VQ).

## 8. Candidates, analogs, regimes, audits

* **Watch-only flags:** stocks matching the four passing avoid patterns are listed in the result;
  they enter the C5 forward journal from 2027-Q1. No seek pattern exists, so there are **no buy
  candidates** from this work.
* **Analogs** (`analogs`): Euclidean distance on the eight feature percentiles, 25 nearest past
  stock-quarters with known outcomes, ≤ 2 per stock, ≥ 5 features; similarity = 1 − d/√8.
  Reported: median, 10–90% range, share positive, adverse excursion. **Not a probability.**
* **Regimes:** the passing patterns by test year are in the result. A market-direction split
  (up vs down quarters) and the 2024-03 devaluation were not separately tested: too few quarters.
* **Missed-winner audit:** done on the episodes (winners were spread evenly across value; 72%
  had no fundamental score). An audit of the paper portfolios' own missed winners needs at least
  63 sessions of paper history (from about 2027-02).
* **Portfolio attribution:** per holding in the nightly paper report; per-factor attribution
  waits for a longer paper record.

## 9. Blockers and owner actions

1. Reconnect ESTHMR (`/mcp`): leaver buyout prices (survivorship), insider and filing events.
2. ~~EGX70 / EGX100 histories~~: done 2026-12-07 (price indices only; total-return versions not found).
3. Quarterly financial statements (point in time) to test earnings surprises properly.
4. ~~Push the S23 commits~~: pushed 2026-12-07.
