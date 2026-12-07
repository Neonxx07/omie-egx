# Batch 2 addendum 4: B2-VQ again, with cash dividends in the returns (registered 2026-12-05)

**Written before any outcome is seen.** No B2-VQ return with dividends has been computed.
Addenda 2 and 3 stay in force; the score, the eligibility, the variants, the periods, the
costs, the T-bill series and the gate are unchanged. One input changes: month returns include
cash dividends.

## Why

The 2026-11-16 result (`batch2_vq_results_2026-11-16.md`, verdict **not shown**) used price
returns only and said so: "no cash dividends: biases against value". Value stocks pay most
of the dividends, so that run understated exactly the portfolio it tested. D5 now holds the
dividends: the EGX Corporate Actions archive was downloaded for 2013–2026 on 2026-12-05
(16 requests), and `tools/omie_d5_dividends.py` parsed 777 notices, 598 cash dividends on
144 stocks, **407 used** (2019–2026: 24, 19, 31, 57, 59, 79, 76, 58 a year); 177 not used
for lack of a price, 13 dropped as yields over 30%. Checks: amount equal to EGX's stock pages
on 109 of 117; split scale within 2% on 99 of 103.

Data fixed since 2026-11-16 also reaches this run, unchanged in rule: D7 statement dates
(`known_at`, cards_forward addendum 2) and D8 dollar listings in pounds.

## The change

`trader.value_quality.with_dividends`: close, high and low are multiplied by each stock's
reinvested-dividend factor: (close + 0.9 × dividend) / close compounded over the ex-sessions,
carried forward (0.9 = what the holder keeps after the 10% dividend tax, as the paper
portfolio counts it). Applied **after**
`clean_market_cap`, so rankings use the same market values and only returns change.
Run: `tools/omie_b2vq.py --total-return --tbills egx_data/reference/tbill_monthly.csv`,
then `tools/omie_b2vq_verdict.py` on its output. Once.

## What a result can and cannot mean (fixed now)

* The 2024→ holdout was **already seen** on 2026-11-16. A pass here is therefore not a
  clean holdout pass and **cannot by itself make B2-VQ implementable**.
* **Pass** (the addendum 2 gate, unchanged): B2-VQ becomes the candidate for Phase 1. It runs
  forward as a watch-only paper portfolio from the next month-end, and real money still needs
  the roadmap's gate (six months of forward excess over T-bills, or Phase 1 plus a consistent
  live record) and the owner's written yes.
* **Fail:** value + quality on survivors 2019–2026 stays **not shown** with dividends
  included, the stock sleeve stays in T-bills, and the next value work waits for the delisted
  companies (D4) or a longer history.
* Either way the 2026-11-16 result stays on record; this run is reported beside it, not
  instead of it.

## Ledger

Batch `batch2_vq_tr`, 4 tests (the four variants). Ledger total before this run: 312.

## Known limits, stated before the run

* Survivors only: companies that left EGX are not priced (D4), which flatters any long-only
  portfolio.
* Stock dividends are not in the cash factor; the split-adjusted closes already carry them.
* Addendum 2 had no dividend rule (it treated returns as price returns); the 10% tax is
  deducted here to match the paper portfolio, the stricter choice.
