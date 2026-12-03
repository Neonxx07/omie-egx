# Batch 2 addendum 2: value + quality on Mubasher statements (registered 2026-11-14)

**Written before any outcome is seen.** No value or quality portfolio return has been
computed on EGX data. The statements (Mubasher, 2016–2025, 205 companies) and the combine
table (task 012) exist; the whole-market price history (Mubasher overview capture, task
009) has been captured for **one** company only, and no return has been computed from it.
[`batch2_fundamentals_prereg.md`](batch2_fundamentals_prereg.md) and
[`batch2_addendum_2026-11-08.md`](batch2_addendum_2026-11-08.md) stay in force unchanged;
this file adds one rule family and fixes what the new data forces. It removes nothing.

Owner direction (2026-11-14, roadmap §11): the core is cheap, profitable companies,
traded rarely, against T-bills. Research the same day (US, Egypt, crypto) found value and
profitability the best-supported long-only tilts, momentum weak after costs in Egypt, and
most published effects roughly halved after publication.

## 1. The rule: B2-VQ

At each month's last close **T**, for every stock in the universe:

**Inputs (point-in-time).** The latest `fundamentals_annual` row with `known_at ≤ T`.
Rows with `known_at_source = "fallback_100d"` are treated as known at fiscal year end
**+ 120 days** (protocol §2: year end + 4 months when the date is unknown). A row older
than 18 months at T is stale: the stock is ineligible. Market value `M` = Mubasher
`market_cap` on T (the last session ≤ T).

**Eligibility.**
* Net income > 0, total equity > 0, total assets > 0, CFO not null.
* Not in sector `Banks` or `Non-bank financial services` (cash flow and leverage mean
  something else there; reported separately, §4).
* Liquidity as Batch 2: 60-session median value traded ≥ EGP 1 million and ≥ 80% of
  sessions traded, from Mubasher daily turnover.
* No quarantined session (protocol §3) in the 60 sessions before T or in the holding month.

**Scores** (percentile ranks within the eligible universe at T, 0–1, ties averaged):
* Value = mean of rank(E/P) and rank(CFO/P), with E/P = net income / M, CFO/P = CFO / M.
* Quality = mean of rank(ROA) and rank(CFO / total assets) and rank(equity / total
  assets), with ROA = net income / total assets.
* **Composite = mean of Value and Quality.**

**Portfolio.** Ten stocks, equal weight, long only. Entry and exit at the **next** close
after T. **Band (low turnover):** a stock held stays while its composite rank is in the
top 20; it is replaced only when it falls out of the top 20, by the best-ranked stock not
held. At most 3 stocks from one sector at entry (the next eligible fills the slot).
Fewer than 15 eligible stocks at T: the whole portfolio sits in T-bills that month.

**Costs, benchmarks, statistics, verdict:** exactly as the 2026-10-30 file and addendum 1
§2 (broker schedule in `trader.costs`, half-spread Corwin–Schultz from OHLC, impact
0.1 × √(order / 20-day value traded) at a EGP 1 million portfolio; premium measured
against the equal-weighted eligible universe; T-bills, EGX 30 and EGP/USD reported as
estimates with the stationary bootstrap of addendum 1).

## 2. Gate before the portfolio: does the score sort returns?

Each month, split the eligible universe into **five groups** by composite. Report each
group's mean next-month return and the monthly Spearman rank correlation (composite vs
next-month return). **Required in the validation period and in the holdout:** mean rank
correlation > 0 and group 5 (best) mean return > group 1 (worst). If this gate fails in
validation, B2-VQ is recorded as failed whatever the portfolio returns.

## 3. Periods (fixed by the data)

Prices start 2019-01 (Mubasher daily history); statements from FY2016.
* **2019-01 → 2021-12:** direction only (expected: positive premium).
* **2022-01 → 2023-12:** validation.
* **2024-01 → last full month:** holdout, untouched until the single run.

About 94 months in all: **low power is expected and stated**. A true 0.5%/month premium
may well fail; a failure here means "not shown", not "disproved".

## 4. Variants (each a ledger row when run; primary is B2-VQ)

| id | change from B2-VQ |
|---|---|
| B2-VQ | as above (primary) |
| B2-VQ-mom | also ineligible: bottom 20% of 12-1 month return at T |
| B2-VQ-noband | replace every month to the top 10 (diagnostic: the band's cost saving) |
| B2-VQ-fin | banks and non-bank financials only: Value = rank(E/P), Quality = rank(ROE); top 5 (reported, not used for the verdict) |

Benjamini–Hochberg over the ledger total, Hansen SPA across the four, deflated Sharpe
with the ledger count, as the 2026-10-30 file.

## 5. Data rules specific to this source

* **Prices are Mubasher's back-adjusted series.** Before the run, the task-009 check
  must show, per stock, that every step in our-close ÷ their-close lines up with an EGX
  corporate action (silver/corporate_actions) within 3 sessions; a stock with an
  unexplained step has its months around the step quarantined. The run reports how many.
* Whether Mubasher's adjustment includes cash dividends is unknown. Returns are treated as
  **price returns**; dividends missing biases against value and is stated with the result.
* **Survivorship:** only companies listed today. Value is among the most flattered rules.
* Mubasher vs EGX profit mismatches (combine table `egx_match = false`): kept; the result
  is also reported with those company-years excluded.

## 6. What the result may decide

* Gate (§2) and premium pass → B2-VQ is **Promising → implementable**, and becomes the
  stock rule behind the cards (roadmap §11). Never **Proven** without the live journal.
* For any expectation shown to the owner, the measured holdout excess is **halved**
  (post-publication decay, McLean–Pontiff), and costs are already inside it.
* Fail → the stock sleeve stays in T-bills; the cards may still show situations that pass
  on their own (roadmap §11 step 5).
