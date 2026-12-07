# S21 v1 pre-registration: does the heaviest-traded zone below hold as support? (2026-12-06)

**Written before any outcome is seen.** Only event counts have been looked at (below); no
return, market comparison or cost for any event has been computed. Owner request 2026-12-06:
the volume-by-price heatmap (`tools/omie_volume_heatmap.py`), "tested as support/resistance
before it is ever used as a signal".

## Question

Traders read a bright band on a volume-by-price heatmap as a level where buyers wait. When a
stock dips into the heaviest-traded zone below its price, does it then beat the rest of the
market over the next 5 or 20 sessions, after trading costs?

## Data (fixed)

S20's prices (`tools/omie_s20_fvg.prices`): Mubasher daily candles from 2019-01-01, high, low
and close scaled for cash dividends after the 10% tax; D2 verdicts `corrected` and
`unresolved` are bad prints. Volume is Mubasher's shares traded.

## Event, entry, outcome (fixed)

1. **Profile** (`trader.volume_profile.support_touches`, tests in
   `packages/trader/tests/test_volume_profile.py`): each session's volume is spread over its
   [low, high] in log price on fixed 2%-wide bins and fades with a 20-session half-life (the
   heatmap's rule). Bad-print sessions add nothing.
2. **Zone on day t:** the bin lying wholly below day t−1's low with the most faded volume up to
   and including t−1 (day t's own volume is not used).
3. **Event:** low(t) ≤ the zone's top and close(t) ≥ the zone's bottom (dipped in, did not
   close through); turnover on t ≥ EGP 100,000; no bad print on t−1 or t; at least 80 sessions
   of the stock's history before t; at most one event per stock per 10 sessions (the first).
   Counts on 2026-12-06: 15,815 events on 211 stocks (2019: 1,061; 2020: 1,617; 2021: 2,144;
   2022: 2,028; 2023: 2,080; 2024: 2,317; 2025: 2,376; 2026: 2,192).
4. **Entry:** the close of the first session after day t.
5. **Outcome at h = 5 and h = 20 sessions:** exactly S19's (`tools/omie_s19_buybacks.outcomes`):
   the stock's return minus the equal-weighted return of every other stock with a close on
   both dates, minus the round-trip cost (Law-153 fees on EGP 1,000 plus both halves of the
   Corwin–Schultz spread over the 20 sessions up to entry). Skips counted by reason.

## Pass rule (fixed; S19's `judge`)

All events, before 2023, 2023 on: for a horizon, the mean net outcome above zero and the lower
end of its 95% month-clustered bootstrap interval (2,000 draws, seed 17) above zero, in all
three parts. **PASS** if one horizon passes with ≥ 40 events overall and ≥ 15 per half;
too few → INCONCLUSIVE; else **FAIL**.

## What a result means (fixed)

* **PASS:** support touches go into the watch-only forward journal (C5) from the next session;
  a card may show "at a heavily traded price" as a reason. No money: the roadmap's gate applies.
* **FAIL:** the heatmap stays a picture. Its bands may be drawn, never shown as a reason to buy.
* Resistance (rallies into a heavy zone above), other bin widths, half-lives or zone rules are
  not part of this test; each would need its own registration.

## Ledger

Batch `s21_v1`: 1 hypothesis, 2 tests (h = 5, 20). Ledger total before this run: 320.

## Known limits, stated before the run

* Survivors only (D4); prices from 2019 only; daily candles only. Spreading a day's volume
  evenly over its range is an assumption: EGX publishes no trades by price.
* Real liquidity heatmaps show resting orders; this shows only past trades.
* Events overlap in time (market-wide dips); the comparison with other stocks on the same dates
  removes the market move, and the month-clustered bootstrap allows for shared months.
