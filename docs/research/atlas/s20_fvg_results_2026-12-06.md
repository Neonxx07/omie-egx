# S20 v1 result: bullish fair value gaps on EGX daily candles (2026-12-06)

Pre-registration: `s20_fvg_prereg.md` (commit fac23a2, before the run). Run once:
`tools/omie_s20_fvg.py --run` (events kept privately in `egx_data/research/s20/events_v1.parquet`).

## Verdict: **FAIL**

11,921 events on 213 stocks, 2019–2026; 11,774 with an entry.

| horizon | part | events | mean net vs other stocks, after costs | 95% interval |
|---|---|---|---|---|
| 5 sessions | all | 11,728 | **−1.69%** | −1.85% to −1.53% |
| 5 | before 2023 | 5,239 | −1.58% | −1.81% to −1.35% |
| 5 | 2023 on | 6,489 | −1.78% | −1.99% to −1.58% |
| 20 sessions | all | 11,556 | **−1.60%** | −1.98% to −1.21% |
| 20 | before 2023 | 5,239 | −1.51% | −2.00% to −1.00% |
| 20 | 2023 on | 6,317 | −1.68% | −2.20% to −1.13% |

Checked after the verdict, not part of it: before costs the edge is **+0.26%** (5 sessions)
and **+0.35%** (20 sessions) over other stocks; the median round trip costs **1.86%** (fees
plus spread). The gap's momentum is real but about a seventh of what trading it costs. 29% of
events beat the market after costs at 5 sessions.

## What it means (fixed by the prereg)

* A bullish FVG is **not a buy signal** on EGX daily candles. Charts may draw it; cards never
  give it as a reason to buy.
* Bearish gaps, gap fills and intraday FVGs were not tested; intraday needs data OMIE does not
  hold. Same result family as the 48 price signals of 2026-10-30: price patterns on EGX move
  less than they cost to trade.
