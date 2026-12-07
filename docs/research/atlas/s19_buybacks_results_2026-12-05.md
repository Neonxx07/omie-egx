# S19 v1 result: buyback program starts on EGX (2026-12-05)

Pre-registration: `s19_buybacks_prereg.md` (commit 78f8975, before the run). Run once:
`tools/omie_s19_buybacks.py --run` (events kept privately in `egx_data/research/s19/events_v1.parquet`).

## Verdict: **FAIL**

138 program starts from 2019; 119 with an entry (16 no prices, 3 after the last session).

| horizon | part | events | mean net vs other stocks, after costs | 95% interval |
|---|---|---|---|---|
| 20 sessions | all | 115 | **−3.19%** | −5.88% to −0.08% |
| 20 | before 2023 | 64 | −3.52% | −7.03% to +1.39% |
| 20 | 2023 on | 51 | −2.78% | −6.53% to +0.92% |
| 60 sessions | all | 112 | −2.44% | −7.00% to +1.19% |
| 60 | before 2023 | 64 | −3.96% | −12.34% to +0.81% |
| 60 | 2023 on | 48 | −0.40% | −5.35% to +4.84% |

Checked after the verdict, not part of it: the median event at 20 sessions is −4.6%; 37% beat
the market; dropping the 5 best and 5 worst leaves −3.5%, so no single stock drives it. The
median round-trip cost is 2.0% (thin stocks); before costs the stocks still did not beat the
market.

## What it means (fixed by the prereg)

* A company buying its own shares is **not a reason to buy** on EGX. Cards may state it as a
  fact, never as a signal.
* The negative sign is not a new signal either: it was not the registered question, and EGX
  offers retail investors no practical way to sell short. Any "avoid" use would need its own
  registration.
* Likely reading (not tested): EGX companies buy back while their price is falling, and the
  fall continues.
