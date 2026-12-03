# Pilots on held data — results (run 2026-11-14)

Rules: [`old_data_review_2026-11-14.md`](old_data_review_2026-11-14.md), committed
(8392004) before this run; engines `trader.event_drift`, `trader.cash_switch`
(9347d08); runner `tools/omie_pilots.py`; private output
`egx_data/research/pilots_2026-11-14.json`. Nothing was tuned after the run.

## P1. Earnings drift (B3-1 pilot): **KILLED on the pilot**

45 stocks, 1,411 events, 1,294 usable (60-session hold, after 1.5% round trip,
vs the equal-weighted held universe; 90% interval: calendar-month block bootstrap).

| period | top fifth: n, mean net excess (90% CI), share > 0 | bottom fifth |
|---|---|---|
| 2017–2020 direction | 89, **+5.0%** (−1.6% … +11.9%), 46% | −3.2% (−7.2% … +0.5%) |
| 2021–2023 validate | 81, **+13.7%** (−5.5% … +42.1%), 52% | −3.2% (−8.5% … +2.5%) |
| 2024– holdout | 75, **−6.7%** (−12.7% … −0.7%), 31% | +0.1% (−6.6% … +7.4%) |

The rule needed the top fifth positive in both later periods; the holdout is
negative with an interval below zero. The 2021–2023 mean rests on a few large
winners (only 52% of events positive). The bottom fifth leans negative in the
first two periods, not in the holdout: no avoid signal either. **Earnings drift
as registered does not pay on these stocks.** The full B3-1 (whole market) is
not promoted.

## P2. Cash or EGX 30 by a macro switch: **all four FAIL**

Annual return; worst 12 months in brackets. T-bills: 9.3% (1998–2010),
15.0% (2011–2018), 20.7% (2019–2025).

| rule | 1998–2010 | 2011–2018 | 2019–2025 | verdict |
|---|---|---|---|---|
| always EGX 30 | 17.2% (−68%) | 8.4% (−39%) | 16.0% (−35%) | — |
| P2-trend (below 10-month average → cash) | 26.1% (−32%) | 6.7% (−40%) | 17.6% (−14%) | FAIL: 2011–2018 worse |
| P2-reserves | 17.1% (−69%) | 9.2% (−20%) | 10.6% (−31%) | FAIL: 2019–2025 loses |
| P2-realrate | 17.2% (no CPI) | 9.6% (−39%, equal) | 26.7% (−11%) | FAIL: 2011–2018 worst year not improved |
| P2-fx | 19.0% (−64%) | 13.3% (−30%) | 14.2% (−35%, equal) | FAIL: 2019–2025 worst year not improved |

Strictly by the registered bar, none passes. Facts worth carrying, not verdicts:

* **T-bills beat the EGX 30 in both later periods**, in EGP (15.0% vs 8.4%;
  20.7% vs 16.0%) and in USD (−0.2% vs −5.9%; +3.9% vs −0.1%). Stocks have to
  earn their place against cash; they did not, as an index, since 2011.
* The trend switch cut the worst year from −68% to −32% (1998–2010) and from −35% to
  −14% (2019–2025), but not in 2011–2018: a drawdown tool, not proven.
* P2-realrate's 2019–2025 (26.7%, worst −11%) is the best line in the table and
  fails only by a tie in 2011–2018. Read after the fact, it cannot be promoted;
  it may be registered for **forward** testing only (live months from now on).

## P3. Devaluations since 1990 (description only)

11 months with a one-month jump of more than 10% in EGP per USD: 1990-07, 1991-03, 2003-01,
2016-03, 2016-11, 2017-03, 2022-03, 2022-10, 2023-01, 2024-03, 2026-03. Reserves
fell in the 12 months before only in 2022 (three events); real rates were
negative before 2016-11, 2017-03, 2023-01 and 2024-03; the EGX 30 had risen before
most of them (stocks partly price the coming fall). Too few events for a test.

## What this means for money

1. The default holding is **T-bills**, and every stock strategy is measured against
   them (ROADMAP_2027 §0); these pilots confirm why.
2. Two ideas killed cheaply, before any money: earnings drift and four macro
   switches as registered.
3. Still alive and untested: value on filed earnings (B2-V, needs whole-market
   prices), quality, tender offers, insider buying (disclosure archive).
4. Forward candidates (no money, journal only): trend as a drawdown guard,
   real-rate switch.
