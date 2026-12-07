# S21 v1 result: the heaviest-traded zone below as support (2026-12-06)

Pre-registration: `s21_volume_support_prereg.md` (commit 3cbea3e, before the run). Run once:
`tools/omie_s21_volume_support.py --run` (events kept privately in `egx_data/research/s21/events_v1.parquet`).

## Verdict: **FAIL**

15,815 events on 211 stocks, 2019–2026; 15,807 with an entry.

| horizon | part | events | mean net vs other stocks, after costs | 95% interval |
|---|---|---|---|---|
| 5 sessions | all | 15,765 | **−2.10%** | −2.20% to −1.99% |
| 5 | before 2023 | 6,849 | −2.15% | −2.29% to −2.00% |
| 5 | 2023 on | 8,916 | −2.05% | −2.20% to −1.89% |
| 20 sessions | all | 15,571 | **−2.21%** | −2.41% to −2.01% |
| 20 | before 2023 | 6,850 | −2.39% | −2.63% to −2.14% |
| 20 | 2023 on | 8,721 | −2.07% | −2.33% to −1.79% |

Checked after the verdict, not part of it: before costs the edge is **−0.07%** (5 sessions)
and **−0.19%** (20 sessions) against other stocks, i.e. none; the median round trip costs
**1.92%**. A dip into a heavily traded zone neither bounces nor breaks on average; it behaves
like any other day. 26% of events beat the market after costs at 5 sessions.

## What it means (fixed by the prereg)

* The volume-by-price heatmap **stays a picture**. Its bands may be drawn; cards never give
  "at a heavily traded price" as a reason to buy.
* Resistance, other bin widths, half-lives and zone rules were not tested; each would need its
  own registration. Same family as S20 and the 48 price signals of 2026-10-30: price and volume
  patterns on EGX daily data move less than they cost to trade.
