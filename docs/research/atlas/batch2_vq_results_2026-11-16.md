# B2-VQ result: value + quality on EGX, the single run (2026-11-16)

Pre-registration: `batch2_addendum2_value_quality_2026-11-14.md`, data rules
`batch2_addendum3_mubasher_data_rules_2026-11-16.md` (fixed before this run). Data: Mubasher
statements (FY2016–2025) and the whole-market Mubasher daily history (209 stocks, 2019-01 →
2026-11), 113 unexplained lasting steps quarantined. Run once: `tools/omie_b2vq.py`, then
`tools/omie_b2vq_verdict.py` (output kept privately in `egx_data/research/`).

## Verdict: **not shown**

| B2-VQ (primary) | months | net / month | vs equal-weighted universe | rank corr. | best − worst fifth |
|---|---|---|---|---|---|
| 2019–2021 direction | 36 | +0.50% | n/a (see note) | +0.06 | +2.93% |
| 2022–2023 validation | 24 | +6.35% | **+2.26%** (NW t 1.94) | +0.11 | +4.19% |
| 2024→ holdout | 33 | +2.13% | **−1.05%** (NW t −1.54) | +0.03 | **−0.60%** |

* **Gate fails in the holdout:** the best fifth by score did 0.60% a month *worse* than the
  worst fifth from 2024 on. Registered consequence: B2-VQ is not implementable.
* Premium p = 0.32 (validation + holdout); q bound over 283 ledger tests = 1.00; SPA p = 0.25;
  deflated Sharpe 0.008. Costs were small (0.15–0.43% a month) and are not the reason.
* Variants agree: -mom and -noband also negative in the holdout; -fin (banks) sat mostly in
  T-bills (too few eligible) and shows nothing.
* Against T-bills (estimates, after the 20% tax): validation +5.1%/month, holdout +0.4%/month
  (90% interval −1.8% to +2.3%). The stock sleeve roughly kept pace with the market, as the
  market itself beat T-bills in nominal pounds during the devaluation years.

## What it means

The value + quality tilt worked in 2022–2023 and did not in 2024–2026. With about 94 months
this is low power: **"not shown" is not "disproved"**, but nothing here supports putting money
behind the score. Registered decision (addendum 2 §6): the stock sleeve stays in T-bills; the
cards may still show situations that pass on their own (C3). The VQ feature in the cards is
unaffected as a feature; its types are tested separately.

## Notes

* Direction-period excess prints as NaN: a month whose equal-weighted universe return is
  missing (first months, before 60 sessions of history) makes the mean NaN. Direction is not
  part of any check; to be fixed in the verdict tool (skip NaN months) before any re-use.
* Price returns only (no cash dividends: biases against value); listed survivors only
  (biases for it).
* Ledger: 4 rows (B2-VQ, -mom, -noband, -fin), batch `batch2_vq`; total 283.
