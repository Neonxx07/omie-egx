# Review on the data already held (rules registered 2026-11-14, before any run)

**Written before any outcome below is computed.** The owner asked (2026-11-14) to
test ideas on the data OMIE already holds instead of waiting for purchases. These
are **pilots**: the held data is 41 stocks with long adjusted prices (chosen, not
random, and all survivors), so a pilot can kill an idea or promote it to the full
test; it can never prove it. Each run writes one row to the trial ledger.

Data held on 2026-11-14: results forms 2017-08 → 2026-11 (13,072, 296 companies);
adjusted prices for 46 stocks (41 with ≥ 1,000 sessions, earliest 2005-07);
CASE30 and CASE30USD 1998 →; IMF T-bill yield 1997-01 → 2025-08; FX, reserves
1990 →; CPI 2010 →.

## P1. Earnings drift pilot (B3-1 on the held stocks)

B3-1 (`batch3_prereg_2026-11-08.md`) unchanged except where the held data forces:

* **Universe:** the stocks with adjusted prices and `actions_checked`; an event
  needs 250 sessions of price history before it. No liquidity screen (no
  historical value-traded panel for all); stated with the result.
* **Surprise:** (YTD net profit − comparative) / |comparative|, because market
  cap before each announcement is not held historically. Comparative of 0 or
  missing: not an event. Clipped to [−5, +5].
* **Entry:** close of the first session *after* the announcement day; exit 60
  sessions later; benchmark the equal-weighted held universe over the same
  sessions; round-trip cost 1.5% (broker + spread allowance, conservative).
* **Portfolio:** within each calendar quarter, top fifth and bottom fifth of events.
* **Periods:** 2017–2020 direction, 2021–2023 validate, 2024 → untouched until the run.
* **Read:** mean net excess per event, by period; calendar-month block bootstrap
  90% interval (seed 20261114). **Promote to the full B3-1** only if the top fifth
  is positive in both later periods. Otherwise: killed on the pilot, stated.

## P2. When to hold cash: macro switches on 28 years of the EGX 30

The largest lever OMIE has is cash versus stocks (EGX 30 beat T-bills in 41% of
12-month windows since 2008). Monthly, EGX 30 (CASE30) or T-bills, decided at
month end t, held over month t+1. Each signal is one ledger row (BH over four):

| id | hold T-bills in month t+1 when … | known at t because |
|---|---|---|
| P2-trend | CASE30 at t is below its 10-month average | price at t |
| P2-reserves | FX reserves fell over the 6 months to t−2 | published with ~2-month lag |
| P2-realrate | T-bill yield at t − CPI inflation over 12 months to t−2 > 5 points | CPI lags; 2011 → only |
| P2-fx | EGP lost > 5% against USD over the 3 months to t | rate at t |

* **Measure:** switched vs always-EGX-30 vs always-T-bills, in EGP and USD
  (CASE30USD for the index in USD; T-bills converted at the month-end rate);
  annual return, worst 12-month window, max drawdown, months in cash.
  Switching cost 0.5% per change.
* **Periods:** 1998–2010 direction, 2011–2018 validate, 2019 → 2025-08 untouched.
* **Pass (B3-2's bar):** improves the worst 12-month window in both later
  periods without losing more than a third of the always-invested excess over T-bills.

## P3. Devaluations: what came before (descriptive only)

Every month since 1990 in which EGY_FX_EOP rose > 10% in one month. For each:
the 12 months before of reserves, the T-bill rate minus inflation, and CASE30
in EGP vs USD. **About six events: a description, never a tested signal.** It
names candidates for a warning that would need its own registration.

## Later, on data still arriving

Tender-offer spreads and insider/treasury buying need the disclosure archive
(nightly, from 2026-11); value + quality needs balance sheets (owner decision).
