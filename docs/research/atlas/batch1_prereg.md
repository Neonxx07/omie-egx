# Batch 1 — pre-registered 2026-10-30, not yet run

**Scope:** hypotheses testable now on OMIE's own data (daily close and
volume, 2005 →), chosen for Egypt-specific relevance or for what they say
about the one provisional result. The rules are those of
[`protocol.md`](protocol.md).

**Common settings:**
* periods 2005–2015 (direction), 2016–2020 (validation), 2021–2026
  (untouched);
* entry at the next close, net of `trader.costs` plus an estimated
  half-spread;
* month-clustered inference; BH across this batch plus the 48 tests of
  `RESULTS_MARKET_DRIVERS_2026.md` (ledger total 48 + this batch).

**Two runs, decided now:**
* **Pilot** on the stocks held when it runs (~40–60, mostly small caps). A
  pilot result can only move a class to **Promising**, never to Proven.
* **Confirmatory** run, same rules, unchanged, once ≥ 150 stocks including
  the EGX 30 have history.

| # | hypothesis (catalogue id) | exact test | expected sign (source) |
|---|---|---|---|
| 1 | `breakout_20d` filters | the provisional 20-day breakout (5-session hold), split three ways: by MAX(5) tercile; by volume confirmation (≥ 1.5× 50-day mean vs not); by Amihud tercile | edge concentrated in low-MAX names and volume-confirmed breakouts; **if it lives only in high-MAX or illiquid names, it is a lottery or illiquidity premium, not an edge** |
| 2 | `momentum_3_1`, `momentum_12_1`, `high_52w` | monthly Spearman IC against next-month market-adjusted return; top third minus the equal-weighted universe, long-only; **plus** the correlation of OMIE's long-short versions with JKP `egy` `ret_3_1` / `ret_12_1`, 2005–2025 (data validation) | positive (Bassiouny–Ragab; JKP `ret_3_1` positive in both halves) |
| 3 | `crash_risk` | Chen–Hong–Stein: detrended 6-month value traded + 36-month return → the next 6 months' negative skewness of daily returns (cross-sectional regression) | higher turnover and past gains → more negative skew |
| 4 | `limit_hit` | after a close within 0.5% of the day's limit (regime table verified from EGX circulars first; if not verifiable, |return| ≥ 9.5% as a labelled proxy): next 1, 3, 5, 10 sessions; first hit vs ≥ 2nd consecutive; limit-up and limit-down separately | contested: Tooma (continuation) vs Farag (reversal); two-sided |
| 5 | `hv_return_premium` | volume in the top decile of the stock's own prior 49 days → next 20 sessions, vs bottom decile | positive (Kaniel et al.) |
| 6 | `volatility_range` | EWMA (λ 0.94) and HAR on daily returns, rolling, out of sample: 80% and 95% bands at 5 and 20 sessions. Measured: coverage, interval score, limit-censored days flagged | coverage within ±3 points of nominal = calibrated |
| 7 | calendar family: `ramadan`, `turn_of_month`, `day_of_week` | EGX 30 and the equal-weighted covered stocks: Ramadan mean **and** variance; turn of month; Thursday vs other sessions. Exactly these four tests | Ramadan lower volatility (BEW); returns doubtful |
| 8 | `bonus_drift` | cumulative abnormal return vs EGX 30 from the bonus/split ex-date, −20 to +60 sessions, applied actions only | positive drift (Ikenberry et al.); EGX studies conflict |
| 9 | `cbe_easing`, `real_rate_regime` | EGX 30 vs T-bills over 3/6/12 months after a CBE cut, and while the real rate is negative; in EGP and USD. **A regime record, not a significance claim** (too few cycles) | positive in EGP; small or none in USD |

**Ledger entries:** 9 hypotheses. Variants (horizons, splits) are each one
row of `trial_ledger.csv` when run.

**What would change the roadmap:**
* item 1 failing (the breakout is lottery/illiquidity) removes the only
  provisional price signal;
* item 6 calibrating opens the forecast report card (R-D);
* item 2 disagreeing with JKP points to a data defect before any further
  price research.
