# Batch 2 — fundamental factors on EGX, long-only and executable (pre-registered 2026-10-30)

**Not yet runnable:** it needs point-in-time financial statements (roadmap
R-B). Written now, before any financial data is held, so its rules cannot
be fitted to that data.

## Why these nine

They are the factors that hold in Egypt in Jensen–Kelly–Pedersen's
independent data, 1997–2025: t ≥ 3 and positive in both halves
([`batch0_jkp_egypt.md`](batch0_jkp_egypt.md)). That evidence is
**academic and long-short, gross of costs**. This batch asks the different
question: **can a long-only EGX investor capture any of it, after costs and
within liquidity limits?**

## Factors, reproduced from the academic definitions

Definitions follow JKP's documentation (Table 9 and the characteristic
appendix), cited per factor in the runner. All inputs are point-in-time.

| id | definition | statements needed |
|---|---|---|
| `ni_me` | net income (trailing 12 months, the latest **filed** quarters) / market equity | income statement, shares |
| `eq_dur` | equity duration (Dechow–Sloan–Soliman 2004): ROE and growth forecasts fade over 10 years; cash-distribution duration relative to price | income statement, balance sheet, shares |
| `niq_be` | latest filed quarter's net income / book equity at the quarter's start | quarterly income statement, balance sheet |
| `niq_be_chg1`, `niq_at_chg1` | change in `niq_be` (and in net income / assets) against the same quarter a year earlier | 5 quarters |
| `o_score` | Ohlson (1980) O-score, low is better | balance sheet, income statement |
| `dgp_dsale` | % change in gross margin minus % change in sales | income statement (gross profit) |
| `f_score` | Piotroski (2000), 9 signals | 2 years of all three statements |
| `qmj_growth` | 5-year change in profitability measures (Asness–Frazzini–Pedersen 2019 growth leg) | 5+ years |

**Banks and insurers:**
* excluded from `o_score`, `dgp_dsale` and `f_score` (no gross margin or
  current ratio);
* kept for `ni_me`, `niq_be` and the changes;
* a bank-only variant is reported separately.

## Point-in-time rule

* A statement is usable from its **first public timestamp**:
  * the EGX disclosure time when held;
  * otherwise the filing date from the source;
  * otherwise the period end + 45 days (quarterly) or + 90 days (annual),
    the regulatory deadlines (verify against FRA rules before the run).
* A restated figure is used only from its own publication date. The
  as-first-reported value is kept (`core.store` bitemporal store).
* No value is interpolated. A missing quarter makes that stock ineligible
  for that month.

## Portfolio test (identical for every factor)

* **Universe:** EGX equities with a usable statement, ≥ 250 sessions of
  history, median 60-day value traded ≥ EGP 1 million, and ≥ 80% trading
  days.
* **Formation:** monthly, at the last close; rank the universe.
* **Portfolio:** long-only, the top third, equal weight. Variant: top 10
  names.
* **Entry:** next close.
* **Liquidity cap:** a position may not exceed 10% of the stock's 20-day
  value traded at a portfolio size of EGP 1 million. Names that would
  exceed it are capped and the rest redistributed.
* **Costs:**
  * on each rebalance, `trader.costs` on the traded value;
  * plus each stock's estimated half-spread on each side (Roll on closes;
    Corwin–Schultz once OHLC history exists);
  * plus impact = 0.1 × √(order / 20-day value traded).
* **Benchmarks, each reported:**
  * EGX 30;
  * a small-cap benchmark (EGX 70 EWI if its history is obtained, otherwise
    the equal-weighted eligible universe);
  * cash (T-bill yield);
  * the equal-weighted eligible universe (the factor's real hurdle).
* **Periods:** 2005–2015 sets direction (expected positive from JKP);
  2016–2020 validates; 2021 onward is untouched until the run.
* **Statistics:**
  * monthly excess over each benchmark, net;
  * Newey–West t;
  * Benjamini–Hochberg over the trial ledger;
  * Hansen SPA and StepM across the nine;
  * deflated Sharpe ratio with the ledger count.
* **Also measured:**
  * turnover a year;
  * maximum drawdown, and drawdown against the benchmark;
  * concentration (largest weight, effective number of names);
  * hit rate of months;
  * consistency (rolling 36-month excess);
  * performance in EGX 30 up and down regimes;
  * EGP vs USD.

## Composites (secondary, reported but not counted as primary)

* Piotroski within the cheapest third by `ni_me`.
* Quantitative Value: EBIT/TEV with accrual and distress screens.
* Magic Formula against EBIT/EV alone.
* An equal-rank composite of the nine.

## Verdicts

| verdict | rule |
|---|---|
| **Promising → implementable** | net excess over the equal-weighted universe positive in both later periods, q ≤ 0.10, SPA consistent p ≤ 0.10, turnover cost ≤ half the gross excess |
| **academic only** | JKP long-short holds but long-only net fails |
| **Proven** | never from this batch alone: needs the live journal (≥ 30 scored monthly predictions per ADR 0049) |

## Also pre-registered here, from the Batch 1 observation

`bonus_runup`: log CAR vs EGX 30 from the bonus or split **announcement**
date to the session before the ex-date.
* Expected positive (Batch 1 saw +5.1% / +3.5% / +2.7% in the 20 sessions
  before the ex-date, unregistered).
* Needs announcement dates, so disclosure history (R-B).
