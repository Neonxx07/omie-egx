# B2-VQ with cash dividends: the single run (2026-12-05)

Pre-registration: `batch2_addendum4_total_return_2026-12-05.md` (commit 2cf3fdb, before the run).
Same rules, data and gate as the 2026-11-16 run (`batch2_vq_results_2026-11-16.md`); month
returns now include cash dividends after the 10% tax (407 dividends, 2019–2026). Run once:
`tools/omie_b2vq.py --total-return`, then `tools/omie_b2vq_verdict.py` (output kept privately
in `egx_data/research/b2vq_tr_2026-12-05.parquet` and `b2vq_verdict_2026-12-05.md`).

## Verdict: **not shown** (again)

| B2-VQ (primary) | months | net / month | vs equal-weighted universe | NW t | best − worst fifth |
|---|---|---|---|---|---|
| 2019–2021 direction | 36 | +1.11% | n/a | n/a | +3.76% |
| 2022–2023 validation | 24 | +5.62% | **+1.72%** | 2.17 | +4.92% |
| 2024→ holdout | 33 | +3.20% | **−0.18%** | −0.25 | **−0.17%** |

* **Gate fails in the holdout** (best fifth by score not above the worst). p = 0.14; Bonferroni
  bound over 316 ledger tests 1.00; SPA p = 0.15; deflated Sharpe 0.03.
* Dividends moved the holdout from −1.05% to −0.18% a month against the universe: the
  2026-11-16 price-only run did understate value, but not enough to change the verdict.
* Variants agree (holdout vs universe: -mom −0.35%, -noband −0.44%; -fin mostly in T-bills).

## Against T-bills (after the 20% tax on T-bill interest), estimates

* validation +4.35%/month (90% interval +1.28% to +7.33%); holdout +1.45%/month (−0.52% to
  +3.20%), P(12-month excess > 0) = 79%.
* The equal-weighted universe earned about the same: in 2019–2026, **owning the market beat
  T-bills in pounds; picking cheap, profitable stocks inside it did not add more.** In
  dollars the picture is weaker (devaluation years); not tested here.

## What it means (fixed by addendum 4)

* B2-VQ is not a candidate for Phase 1; the stock sleeve stays in T-bills.
* The evidence points to the **market decision** (stocks vs T-bills, C8) as where money was
  made in 2019–2026, not stock selection. Any market rule is still to be pre-registered and
  run once (C8); nothing here tests timing.
* The next value test waits for the delisted companies (D4) or a longer history.

## Notes

* The verdict tool's caveat line still says "price returns"; for this run returns include
  dividends (to be fixed in the tool before re-use).
* Survivors only; flatters any long-only portfolio.
