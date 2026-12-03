# Strategy validation, C5 judge and C8 groundwork (Prompt 3 of 3, 2026-11-18)

Strict reading of what OMIE has actually tested. No result here is new except the C8
description (§6); every other number is copied from the result document named, which was
written when the test ran. Nothing was re-run, re-tuned or re-selected. No real money: the
money stays in T-bills.

## 0. Why no new backtest was run today

Prompt 3 §4 makes these safeguards mandatory: point-in-time announcement timestamps,
delisted companies, total-return treatment, no survivorship. On 2026-11-18 OMIE's own price
history has none of them yet (D4 delisted, D5 dividends, D7 statement dates are open:
`docs/research/d1_c5_foundation_2026-11-18.md` §6). ADR 0054 (owner) also says: no new
signals before D1–D7. A backtest run now would break both, so the next tests wait for the
data, and the strategies already tested are judged on what was recorded.

## 1. Frozen registry

`docs/research/atlas/strategy_registry.csv`: 16 entries (S01–S16), each with its exact
definition document (the pre-registration, committed before its run), universe, data and
timestamps, entry and exit, holding and sizing, benchmark, costs, periods, registration
date, result document, ledger tests and its retirement or promotion rule. A change to any
definition is a new version and a new prospective test; the registry is append-only.

Experiment log: `trial_ledger.csv`, 15 batches, **309 tests of 222 hypotheses** since
2026-10-09, failures included (plus today's descriptive C8 row with 0 tests). Every
significance claim must survive Benjamini–Hochberg over that whole count.

## 2. Methodology and reproducible commands

| what | command (outputs private in `egx_data/research/`) |
|---|---|
| B2-VQ (S01–S02) | `tools/omie_b2vq.py`, then `tools/omie_b2vq_verdict.py` |
| cards (S04–S08) | `tools/omie_cards_count.py` |
| pilots (S09, S12–S13) | `tools/omie_pilots.py` |
| momentum, breakout (S10–S11) | `tools/batch1.py` at `eb3b8eb` |
| JKP Egypt (S16) | `tools/jkp_egypt.py` |
| C5 forward journal | nightly; `tools/omie_cards_forward_replay.py` for the look-ahead proof |
| C8 description | `tools/omie_c8_compare.py` |

Common method: three time blocks fixed before the run (direction, validation, untouched
holdout); one run; Newey-West t or calendar-month block bootstrap for intervals; costs
from their broker fees, EGX/MCDR/FRA fees, stamp duty and an estimated spread; BH, Hansen SPA and
Romano–Wolf StepM where several strategies compete; deflated Sharpe for B2-VQ.

## 3. Results

Monthly unless stated; "n/r" = not recorded by that run (not recomputed today).

| id | net return | vs benchmark | Sharpe / Sortino | drawdown | turnover / costs | sample | interval / test | class |
|---|---|---|---|---|---|---|---|---|
| S01 B2-VQ | holdout +2.13%/mo | −1.05%/mo vs EW (NW t −1.54); best−worst fifth −0.60% | deflated Sharpe 0.008 | n/r | costs 0.15–0.43%/mo | 93 months | vs T-bills holdout +0.4%/mo (90% −1.8..+2.3); SPA p 0.25; q 1.00 | **Rejected** |
| S02 variants | holdout negative | — | n/r | n/r | as S01 | as S01 | — | **Rejected** |
| S03 paper v1 | +4.4% (2026-11-08 → 11-15) | EGX30 +2.7%, T-bills +0.4% | — | — | EGP 175 on 10 orders | 1 week | none possible | **Inconclusive** (paper continues) |
| S04 R3 | — | check: 30 cases, 8 months | — | — | rule 13 | below minimums | — | **Research candidate** (C5 only) |
| S05 F5 | 12 wk: 55% fall vs 36% usual | median return +6% (wrong way) | — | — | rule 13 | passes by 0.01 pt | shown chance 45% < 55% needed | **Inconclusive** (C5 only) |
| S06 R1 R5 | +3 to +6 points over usual | both periods | — | — | rule 13 | — | below the 10-point bar | **Inconclusive** |
| S07–S08 | no edge or too few | — | — | — | — | — | — | **Rejected** |
| S09 PEAD | holdout −6.7% net excess (60 sessions) | vs EW held | — | — | 1.5% round trip | 75 events | 90% −12.7%..−0.7% | **Rejected** |
| S10 momentum | 12-1 −1.29%/mo long-only (2021–26) | IC +0.024/+0.017/−0.021 | — | — | 0.308% + spread | 40 stocks | SPA p 0.55 | **Rejected** (long-only, 40 stocks) |
| S11 breakout | −0.61% per 5-session trade after spread (2021–26) | +0.98% before spread | — | — | median spread 1.19% | 40 stocks | — | **Rejected** |
| S12 trend 200d | 2005–26: 20.2%/yr vs 14.2% B&H, 14.4% cash | registered P2-trend: 2011–18 6.7% vs 8.4% B&H | n/r | ≈ −26..−29% vs −70% | 0.3%/switch | 3 periods | fails the registered bar | **Inconclusive** (forward only) |
| S13 macro | realrate 2019–25 26.7%/yr | 2011–18 tie | n/r | worst 12m −11% | 0.3%/switch | 3 periods | fails as registered | **Rejected** (realrate forward only) |
| S14–S15 | null | — | — | — | — | 31 / 11 securities | — | **Rejected** |
| S16 JKP | 9 factors +0.95..+1.67%/mo long-short, gross | t 3.0–4.6, both halves | — | — | none (cannot short) | 1997–2025 | BH over 144 | **Research candidate** (evidence, not a strategy) |

**Formulas Prompt 3 lists, where they apply.** EV = pW − (1−p)L − C needs a strategy with
recorded wins and losses after costs: S11 is the only per-trade one, and its EV after
spread is negative. Kelly f* = (bp − q)/b is not applicable to any strategy (no positive
EV); none would be sized. IC is recorded for S10. CAR is the method of S09 and S15.
Mean–variance weights are not computed: with no strategy above T-bills, any μ estimate
would be noise. OBI: EGX depth data is not held (only Mubasher's total bid/ask quantity per
day), so no order-book test.

## 4. Bias and robustness audit (applies to every row above)

| bias | state | effect |
|---|---|---|
| survivorship | today's listed stocks only (Mubasher 209; batch 1 40) | flatters every long strategy |
| dividends | price returns only; EGX30 is a price index | understates value and the index; overstates T-bills' lead |
| announcement dates | filing-lag rule, not publication times (D7) | possible look-ahead in S01, S09 |
| corporate actions | 113 unexplained steps quarantined; EGX ex-date factors from 2026-10 | residual |
| currency | 10 USD-quoted listings mixed with EGP (D8) | unknown, small share |
| multiple testing | 309 tests | single p-values meaningless without BH |
| sample | 2019–2026 for the stock tests: one devaluation cycle | low power: "not shown" ≠ disproved |
| execution | next-session close; costs from their broker; spread estimated | capacity not modelled |

Robustness across sectors and liquidity buckets was run only for the breakout (it leans
illiquid, exactly where spreads are highest). PBO was not run; deflated Sharpe only for S01.

## 5. C5 forward report (the independent judge)

| | R3 | F5 |
|---|---|---|
| live since | 2026-11-17 session | 2026-11-17 session |
| signals | 0 | 0 |
| entries / matured marks | 0 / 0 | 0 / 0 |
| missing data | none (2026-11-17 complete) | none |
| verdict | **inconclusive: no sample** | **inconclusive: no sample** |

First review: ≥ 30 matured on-time entries over ≥ 12 months, not before 2027-11-16
(pre-registered). Predictive results (per-signal marks against T-bills, EGX30, the
equal-weight pool and the same-day usual) are kept apart from portfolio results (paper
ledgers). EGX30 is price-only and T-bills gross until D5/D6; each mark says so. Real and
USD views will be added to the review, from the same marks, when it is due.

Paper reconciliation: ledger intact; marks to 2026-11-15 were written at the time from the
prices then held; 2026-11-16/17 wait for `stock_info_history`. Nothing backdated.

## 6. C8: T-bills, EGX30 and gold, described (no allocation)

> **Correction 2026-11-21 (D6):** the table below compares gross T-bills with a price
> index. With EGX's EGX30 total-return index and T-bills after their 20% tax, EGX30 roughly
> tied T-bills in 2011–2018 (11.0% vs 11.8%) and beat them in 2019–2025 (19.7% vs 16.3%).
> See `docs/research/d6_d8_2026-11-21.md`. The table is kept as first published.

`tools/omie_c8_compare.py`, monthly, annual rates. T-bills gross of the 20% tax; EGX30
price only; gold = World Bank monthly average USD/oz × IMF month-end EGP/USD, no dealer
spread, storage or VAT.

| period | asset | EGP/yr | USD/yr | real EGP/yr | vol | max DD | worst 12m | Sharpe vs T-bills | corr. EGX30 |
|---|---|---|---|---|---|---|---|---|---|
| 1998–2010 | T-bills | 9.3% | 4.9% | n/a | 0.4% | 0 | +6.8% | — | −0.03 |
| | EGX30 | 17.2% | 12.4% | n/a | 34.5% | −69.5% | −68.3% | 0.37 | 1 |
| | gold | 17.7% | 12.9% | n/a | 16.4% | −20.4% | −12.4% | 0.53 | 0.07 |
| 2011–2018 | T-bills | 15.0% | −0.2% | 1.8% | 1.0% | 0 | +11.3% | — | 0.05 |
| | EGX30 | 8.4% | −5.9% | −4.0% | 31.4% | −47.6% | −39.1% | −0.04 | 1 |
| | gold | 13.0% | −1.9% | 0.0% | 37.5% | −25.1% | −22.8% | 0.08 | 0.47 |
| 2019–2025-08 | T-bills | 20.7% | 3.9% | 4.6% | 1.8% | 0 | +13.0% | — | 0.17 |
| | EGX30 | 16.0% | −0.1% | 0.6% | 22.8% | −38.2% | −34.9% | −0.06 | 1 |
| | gold | 34.8% | 16.0% | 16.9% | 30.2% | −13.6% | −10.3% | 0.49 | 0.07 |

What this does and does not say:

* T-bills beat the EGX30 price index in both later periods; gold beat both in 1998–2010
  and 2019–2025 and lost to T-bills in 2011–2018. Each period has one or two devaluations
  (gold in EGP gains from them; EGX30 partly; T-bills not), so the ranking follows the FX
  path more than any asset's skill.
* Gold's 2019–2025 line includes the 2024–2025 gold rally; choosing gold from this table
  would be choosing the last winner.
* Gold's correlation with EGX30 is low (0.07 in two periods), so it diversifies; its
  volatility is 16–38%, far above T-bills.
* Liquidity and costs: T-bills via the bank (20% tax on yield); EGX stocks via broker (fees,
  stamp duty, spread); physical gold carries a dealer spread and making charges not in
  these numbers; gold funds on EGX exist but were not checked here.

**No allocation is proposed.** A gold slice remains the owner's decision (ADR 0054 §7).

## 7. Decisions

| class | strategies |
|---|---|
| Rejected | S01, S02, S07, S08, S09, S10 (long-only, 40 stocks), S11, S13 (as registered), S14, S15 |
| Inconclusive | S03 (paper continues), S05, S06, S12 |
| Research candidate | S04 (C5 forward), S16 (evidence for a future long-only test) |
| Forward validated | none |
| Approved for paper portfolio | none newly; S03 runs as the owner set it up on 2026-11-06 |

No strategy is proven or approved for money. Money stays in T-bills.

## 8. Next highest-value research tasks

1. **D6 + D8** (EGX30 gap and total return; currency of the 10 USD listings): every
   benchmark and every value test depends on them.
2. **D5 dividends and D4 delisted universe**: removes the two biggest biases above.
3. **D7 publication dates**: required before any fundamentals or event test (S01, S09, S16).
4. **One long-only test of the JKP survivors** (earnings yield + profitability, S16), on
   point-in-time data, net of costs, against T-bills, registered before it runs: the only
   lead with independent evidence. Not before 1–3.
5. **Keep C5 running untouched**; R3/F5 are judged at the first review, not before.
