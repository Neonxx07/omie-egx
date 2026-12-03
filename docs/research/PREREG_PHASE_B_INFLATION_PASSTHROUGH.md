# Pre-registration: oil, wheat and the exchange rate → Egypt's inflation

**Written 2026-10-09, after the data was loaded and before any regression was
run.** Registry edges **E6** (Brent → CPI), **E7** (wheat → food CPI) and
**E8** (EGP/USD → CPI). Any change after results are seen is reported as a
change.

## Data (all in the bitemporal store)

| variable | series | source | span |
|---|---|---|---|
| Egypt CPI, all items | `EGY_CPI_ALL_IX` | IMF CPI | 2010-01 → 2026-08 |
| Egypt CPI, food | `EGY_CPI_FOOD_IX` | IMF CPI, COICOP 01 | 2010-01 → 2025-10 |
| EGP per USD, official, end of month | `EGY_FX_EOP` | IMF ER | 1990 → 2026-07 |
| Brent, USD/bbl, monthly average | `WB_BRENT_USD_BBL` | World Bank | 1960 → 2026-09 |
| Wheat, US HRW, USD/mt | `WB_WHEAT_US_HRW_USD_MT` | World Bank | 1960 → 2026-09 |

## Model

Monthly **log changes** throughout (no levels). For each edge, a
distributed-lag regression

```
Δlog(CPI)_t = a + Σ_{k=0..K} b_k · Δlog(X)_{t−k} + controls + month dummies + e_t
```

with Newey–West (HAC) standard errors, `maxlags = K`.

| edge | dependent | X | K | controls |
|---|---|---|---|---|
| **E6** | CPI all items | Brent (USD) | 6 | Δlog FX, lags 0..6 |
| **E7** | CPI food | wheat (USD) | 6 | Δlog FX, lags 0..6 |
| **E8** | CPI all items | EGP per USD | 12 | Δlog Brent and Δlog wheat, lags 0..6 |

**The statistic is the cumulative pass-through** `Σ b_k`, tested one-sided
in the expected direction (**positive** for all three).

## Decision rule

Three primary tests → Bonferroni **α = 0.05 / 3 = 0.0167**. An edge is
**supported** only if both hold:

1. full sample: cumulative pass-through > 0 with one-sided p < 0.0167;
2. **it repeats**: the cumulative estimate is positive in both halves
   (2010–2017 and 2018–end), estimated separately.

Otherwise it stays **unverified**, with the numbers reported anyway.

## Known limitations, stated in advance

* Egypt's fuel and bread prices are **administered** — oil and wheat reach
  CPI in policy steps, not smoothly; lags and sizes may not fit a smooth
  distributed lag.
* **Ramadan** moves ~11 days a year; month dummies do not capture it.
* Pass-through is regime-dependent (floats in 2016, 2022–2024); one number
  across regimes is an average, and the halves are a crude check.
* Food CPI ends 2025-10 in the IMF data, so E7 uses a shorter sample.
* Monthly data with ~200 observations and up to 13 lag terms: estimates are
  imprecise by construction. A null here is weak evidence of no effect.

---

## Results — 2026-10-09, run as registered (`tools/phase_b_passthrough.py`)

| edge | full-sample cumulative pass-through | t | one-sided p | 2010–2017 | 2018–end | verdict |
|---|---|---|---|---|---|---|
| **E6** Brent → CPI | **+0.008** (se 0.020) | +0.40 | 0.346 | +0.012 | +0.002 | **not supported** |
| **E7** wheat → food CPI | **−0.033** (se 0.061) | −0.55 | 0.707 | +0.002 | −0.042 | **not supported** |
| **E8** EGP/USD → CPI | **+0.280** (se 0.063) | **+4.49** | **< 0.0001** | not estimable* | not estimable* | **not supported under the registered rule** |

\* With 13 FX lags, 14 control lags and 11 month dummies, each half has
95–103 months for 39 parameters, below the code's guard of three months per
parameter. **The registered "repeats in both halves" condition therefore
could not be evaluated**, and by the rule written above E8 is not supported.

**Deviation, reported as such:** re-estimating the halves with the guard
relaxed to two months per parameter — a choice made after the failure, so not
registered — gives **+0.285** (2010–2017, t = 17.4) and **+0.296**
(2018–2026, t = 1.98, p = 0.024). The estimate is strikingly stable across
very different regimes, but this sensitivity cannot promote the edge.

### What the numbers say

* **The exchange rate is the inflation channel.** Roughly **28%** of a
  depreciation reaches consumer prices within 13 months, front-loaded:
  about 5% in the month of the move and 5% the next, then a long tail.
* **Oil and wheat do not reach CPI smoothly.** Point estimates of 0.8% (oil)
  and below zero (wheat) with intervals that exclude large effects for oil.
  This fits administered fuel prices and subsidised bread — the stated
  limitation — and means world commodity prices reach Egyptian inflation
  mostly **through the exchange rate and policy decisions**, not directly.
* The nulls are **not refutations**: a smooth distributed lag is the wrong
  shape for step-wise administered price changes. The edges stay
  `unverified`, with this evidence attached.

### Next registered test this suggests

Administered-price events (dated fuel-price committee decisions) as an
**event study** on monthly CPI, rather than a smooth lag on world prices.
