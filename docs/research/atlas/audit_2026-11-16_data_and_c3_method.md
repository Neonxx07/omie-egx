# Audit 2026-11-16: data quality and the C3 method

Written after the cards v1 run (`cards_v1_results_2026-11-16.md`) at the owner's request
(ADR 0054). It looks for anything that could make a counted chance wrong. **No result is
changed by this file.** Every fix below that touches a registered rule becomes a new
registered version; the v1 results stay as they are.

Measured on `egx_data/silver` as of the 2026-11-16 load. Script:
`tools/omie_data_audit.py` (task 020) will repeat these counts nightly.

## Part A: data

| # | Area | Finding | Effect on results | Severity |
|---|---|---|---|---|
| A1 | Universe | Mubasher lists 264 tickers; **209 have daily history, 55 do not**: 41 are not in the securities table (incl. bad names `KORA_r1`, `NDRL.`, `LUTS_r1`), 4 return HTTP 500 (CIEB, EGREF, FAIT, ORHD), 10 are listed but were never loaded (RAYA, TAQA, OBRI, JUFO, RREI, AXPH, UEFM, PHAR, IFAP, OCPH). | Missing stocks shrink the pool; the 10 never-loaded are current, liquid names. | High |
| A2 | Survivorship | The securities table was first observed 2026-10-07 and **no stock in `mubasher_daily` ends before 2026-10**. Every company delisted, merged or suspended 2019–2026 is absent. | Survivors make rises look likelier and falls rarer. Types that pick weak or distressed stocks (R2, F2, F4) are the most exposed. The "usual chance" is built from the same survivors, so edges are partly, not fully, protected. Size unknown until A1's 41 unmapped tickers are resolved (some are likely delisted names). | High |
| A3 | Bad prints | **166 one-day moves of more than 10% that reverse the next session** (105 stocks; 31 of them on 2022-01-11 alone). Examples: INFI 160.7 → 35.0 → 150.8 (2026-08-13), COSG 3.68 → 0.61 → 3.68 (2022-01-11). | C3 counts a hit when **any** close in the window crosses ±10%, so one bad print makes a hit. This inflates both rise and fall chances for volatile, thin stocks. **F5 (the only type that passed, by 0.01 points) is exactly that kind of stock.** | High |
| A4 | Sticky close | On 35,261 rows (10.3%) the close lies outside that day's high–low. In 99.7% of them close = VWAP = previous close: on thin days EGX's official close does not move with the trades. | Close-to-close returns understate moves on thin days and can then jump. Spread estimates (Corwin–Schultz, high/low only) are unaffected. | Medium |
| A5 | Gaps | 45 stocks miss more than 10% of market sessions inside their own history; 16 miss more than 25%. 33 stocks start after March 2019. | The pool's "traded share" counts only the stock's own rows, so a stock with missing sessions looks more liquid than it is (see B6). | Medium |
| A6 | Dividends | Mubasher closes are **price-only**: on 0 of 88 known 2019+ cash-dividend ex-dates of pool stocks does the series show an adjustment. The corporate-actions table holds only 324 cash dividends since 2001 (88 since 2019 for 209 stocks), which is far too few for EGX. | All outcomes ignore dividends (stated in rule 8). This penalises value and high-yield stocks against T-bills, whose yield is fully counted. | High for value research |
| A7 | Splits/bonus | 117 split/bonus rows; 333 of 450 corporate actions are date-only (no factor), 11 inconsistent. 113 unexplained Mubasher adjustment days are quarantined. COMI's 2025-12-17 bonus is missing. | Quarantine keeps unexplained steps out; missing factors limit matching. | Medium |
| A8 | Fundamentals timing | 1,866 company-years, 205 ISINs. **613 (33%) have no announcement date** and use fiscal year end + 120 days (all of 2016). Of the 1,253 with a real date, the median lag is 63 days, p90 111, but **89 (7.1%) came later than 120 days.** | About 7% of the fallback rows are probably used before they were public: a small look-ahead in R1, R2, R3, R5, F1, F2, F4 and B2-VQ. | Medium |
| A9 | Fundamentals accuracy | Net income checked against EGX's own figure: 866 match, **331 (18%) do not**, 669 unchecked. | Wrong profits move E/P and the profit levels. | Medium |
| A10 | Benchmarks | EGX30 (`CASE30`) is a **price index only, last loaded 2026-09-20**. No total-return EGX30. T-bills monthly to 2026-11. The EGX BFF daily prices cover only 46 stocks to 2026-10-28. | A fair benchmark table cannot be built yet. | High |
| A11 | Freshness | **Nothing refreshes whole-market prices nightly.** `mubasher_daily` is loaded by hand (`tools/omie_mubasher_load_daily.py`). | C5 (forward journal) cannot record or score anything without it. | Blocker for C5 |

## Part B: the C3 method

| # | Check | Finding | Verdict |
|---|---|---|---|
| B1 | Look-ahead, features | Features use rows with `known_at` ≤ session, prices to its close; market value uses a trailing 10-session median (addendum 3); VQ ranks use `eligible_snapshot` at the month end; the pool uses trailing 20-session turnover. | Clean, except A8 (fallback dates) and B5. |
| B2 | Look-ahead, entry | Signal on session t, entry at the close of t+1, cost from the 20 sessions ending at t. | Clean. |
| B3 | Period separation | A build episode in late 2022 is scored with up to 60 sessions of 2023 prices, which are check-period data. | **Leak** between build and check (not a trading look-ahead). Fix: a 60-session embargo at each period boundary. |
| B4 | Survivorship | See A2. Rule 8 states it but does not size it. | **Open.** Needs A1/A2 work before any version can claim an edge. |
| B5 | Quarantine timing | A step day is confirmed only by the 10 sessions after it (addendum 3), yet the pool drops the stock from the step day on. | Minor look-ahead in the pool, not in outcomes. Fix: drop from the confirmation day. |
| B6 | Pool liquidity | The "traded share" divides by the stock's own rows, not by market sessions. | Overstates liquidity for gappy stocks (A5). Fix: divide by market sessions. |
| B7 | Multiple testing | 26 tests in cards v1; 309 in the trial ledger. The pass rule has **no family-wise correction**: the check needs only a 90% bound above the usual chance, and the shrink (rule 12) adjusts the shown number, not the pass. With 26 tries, **one bare pass (F5, edge 10.01 against 10) is about what chance alone produces.** | **Weak.** Future versions: the check bound at a Holm-corrected level across the version's tests, and the number of tests printed on every result. |
| B8 | Costs | Law-153 fees plus 2 × Corwin–Schultz half-spread on EGP 1,000. A negative spread estimate is set to 0, so the cost falls back to fees only on exactly the thin stocks where it is highest. No slippage at the sticky close (A4). | **Understated for thin stocks.** Fix: a spread floor (e.g. the 25th percentile of positive estimates for the stock's liquidity band). |
| B9 | Hit definition | "Any close crosses ±10%" rewards volatility and is broken by bad prints (A3). F5's median 12-week end return is +5–6%, yet it "passes" as a fall type. | **Measures volatility, not direction.** Fix: also require the window-end return to agree in sign, and confirm a crossing on the next session. |
| B10 | Benchmark fairness | The usual chance uses the same months and rule but enters at the first session of each month, while cases enter on any day. A hit rate is **not a money result**: a rise type with a 60% hit rate can still lose to 20%+ T-bill yields. Nothing compares the cards with T-bills, EGX30 or buy-and-hold. | **Incomplete.** Fix: a same-day usual cohort, plus a net-return table per type against T-bills, EGX30 and equal-weight buy-and-hold over the same days (ADR 0054 §5). |
| B11 | Dividends | See A6. | **Open.** Total-return series needed before any value result is final. |

## What this means for today's results

* **Cards v1:** F5's pass is not credible. It passed by 0.01 points, is the kind of
  stock bad prints affect most (A3), measures volatility (B9), and is about the one pass 26
  tries would produce by luck (B7). It stays in the record as v1's result. It is tracked
  forward (C5) but cannot become a card under v1.
* **R3:** too few cases in v1; tracked forward. A forward record cannot be bent by any of
  the data problems above, which is why it is the most valuable evidence we can collect.
* **B2-VQ ("not shown"):** dividends (A6) and survivorship (A2) push in opposite
  directions; the verdict stands until a registered rerun with total returns.

## Fix list (data tasks, in order; each a task file; none changes a registered rule by itself)

1. **D1 nightly price refresh** (A11): the existing Mubasher overnight capture of chartData
   for all pool stocks within the Mubasher rules (≤ 25 per run, ≥ 30 s apart), then load.
   Needed before C5 can run.
2. **D2 bad-print flag** (A3): a registered rule (cards addendum 2) marks a session whose
   close moves ≥ 10% and is reversed to within 3% the next session; flagged closes are
   replaced by the previous close for all counting and scoring.
3. **D3 tickers** (A1): resolve the 41 unmapped tickers through their Mubasher profile
   ISIN; retry the 4 failures; load the 10 never loaded.
4. **D4 delisted companies** (A2): from D3 and EGX delisting disclosures, add every company
   delisted 2019–2026 with its full history and last price.
5. **D5 dividends** (A6): a cash-dividend table from EGX disclosures checked against the
   ex-date price drop, then a total-return series beside the price series.
6. **D6 benchmarks** (A10): nightly EGX30 refresh; an EGX30 total-return series (EGX's own if
   published, else built from D5); daily T-bill accrual from `tbill_91d.csv`.
7. **D7 statement dates** (A8, A9): fallback = the stock's own longest past lag, or the
   market's p97 when it has none; re-check the 331 mismatches. Registered as an addendum.

Each fix reports what it could not fix in `docs/research/atlas/data_limitations.md`, which
is kept current and quoted on every result page.
