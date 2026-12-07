# S20 v1 pre-registration: do bullish fair value gaps (FVG) keep rising on EGX? (2026-12-06)

**Written before any outcome is seen.** Only event counts have been looked at (below); no
return, market comparison or cost for any event has been computed. Owner request 2026-12-06
("use ... FVG").

## Question

A bullish fair value gap is three daily candles where the third candle's low is above the
first candle's high: price jumped so fast that nothing traded in between. Traders read it as
buying pressure that continues. After a bullish FVG completes, does the stock beat the rest of
the market over the next 5 or 20 sessions, after trading costs?

## Data (fixed)

* Mubasher daily candles from 2019-01-01, with cash dividends after the 10% tax
  (`trader.value_quality.with_dividends`); D2 verdicts `corrected` and `unresolved` are bad
  prints (as S19).

## Event, entry, outcome (fixed)

1. **Event** (`trader.fvg.bullish_fvgs`, tests in `packages/trader/tests/test_fvg.py`): on day t,
   low(t) > high(t−2), and the gap (low(t) − high(t−2)) ÷ close(t−1) ≥ 1%; turnover on day t
   ≥ EGP 100,000; no bad print on days t−2, t−1, t; at most one event per stock per 10
   sessions (the first). Counts on 2026-12-06: 11,921 events on 213 stocks (2019: 1,019;
   2020: 1,525; 2021: 1,451; 2022: 1,376; 2023: 1,527; 2024: 1,621; 2025: 1,739; 2026: 1,663).
2. **Entry:** the close of the first session after day t (the gap is only known at t's close).
3. **Outcome at h = 5 and h = 20 sessions:** exactly S19's (`tools/omie_s19_buybacks.outcomes`):
   the stock's return, minus the equal-weighted return of every other stock with a close on
   both dates, minus the round-trip cost (Law-153 fees on EGP 1,000 plus both halves of the
   Corwin–Schultz spread over the 20 sessions up to entry). Skips counted by reason.

## Pass rule (fixed; S19's `judge`)

All events, before 2023, 2023 on: for a horizon, the mean net outcome above zero and the lower
end of its 95% month-clustered bootstrap interval (2,000 draws, seed 17) above zero, in all
three parts. **PASS** if one horizon passes with ≥ 40 events overall and ≥ 15 per half;
too few → INCONCLUSIVE; else **FAIL**.

## What a result means (fixed)

* **PASS:** bullish FVGs go into the watch-only forward journal (C5) from the next session; a
  card may show "fair value gap" as a reason. No money: the roadmap's gate still applies.
* **FAIL:** an FVG is not a buy signal on EGX daily candles. It may be drawn on a chart, never
  shown as a reason to buy.
* Bearish gaps, gap "fills" and intraday FVGs are not part of this test; each would need its
  own registration (and intraday needs data OMIE does not have).

## Ledger

Batch `s20_v1`: 1 hypothesis, 2 tests (h = 5, 20). Ledger total before this run: 318.

## Known limits, stated before the run

* Survivors only (D4); prices from 2019 only; daily candles only.
* EGX daily price limits can make gaps in thin stocks; the turnover floor and the spread cost
  are the only guards.
* Events overlap in time (many stocks gap on strong market days); the comparison with other
  stocks on the same dates removes the market move, and the month-clustered bootstrap allows
  for events sharing a month.
