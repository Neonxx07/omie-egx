# S22 v1 result: dividend capture over the ex-date (2026-12-06)

Pre-registration: `s22_dividend_exday_prereg.md` (commit 463d823, before the run). Run once:
`tools/omie_s22_dividend_exday.py --run` (events kept privately in `egx_data/research/s22/events_v1.parquet`).
Roadmap Phase 1 test "Dividend ex-day".

## Verdict: **FAIL**

396 cash dividends on 101 stocks, 2019–2026; 395 with an entry. Bought at the last close
before the ex-date, sold at the ex-day close, 90% of the dividend kept.

| part | events | mean net vs other stocks, after costs | 95% interval |
|---|---|---|---|
| all | 395 | **−1.04%** | −1.55% to −0.53% |
| before 2023 | 128 | −0.42% | −1.77% to +0.61% |
| 2023 on (holdout) | 267 | −1.34% | −1.77% to −0.90% |

Checked after the verdict, not part of it:

* Before costs the trade **does** earn: **+0.98%** over other stocks per event. On the ex-date
  the price fell by a median **69%** of the dividend, less than the 90% a taxed holder keeps
  (median dividend yield 4.7%). EGX underprices the dividend, as in many markets.
* The median round trip costs **1.84%** (fees plus spread), about twice the edge. 29% of
  events made money after costs.
* By dividend yield (seen after the run, so **not a finding**): under 3% −1.77% net; 3–6%
  −1.41%; 6% and over −0.17% net (+1.71% gross, 155 events). Any test of high-yield capture
  must use dividends after 2026-12-06 only, registered first.

## What it means (fixed by the prereg)

* Dividend capture **is not a trade** on EGX after costs. Dividends stay a reason to hold a
  stock (they are in every total-return result), never to trade around the date.
* The price-drop gap is real but smaller than trading costs. A holder who already owns the stock
  loses nothing by keeping it through the ex-date.
* Not tested: buying days before the ex-date, stock dividends, other holding periods.
