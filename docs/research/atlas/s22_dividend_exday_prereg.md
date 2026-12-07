# S22 v1 pre-registration: dividend capture over the ex-date (2026-12-06)

**Written before any outcome is seen.** Only event counts have been looked at (below); no
return, market comparison or cost for any event has been computed. This is the roadmap's
Phase 1 test "Dividend ex-day" (`docs/ROADMAP_2027.md` §4), possible since D5 closed.

## Question

On the ex-date a stock's price should fall by about the dividend. If on EGX it falls by less
than the 90% a holder keeps after the 10% tax, buying at the last close before the ex-date and
selling at the ex-day close earns money. Does it, against the rest of the market, after costs?

## Data (fixed)

S19's prices (`tools/omie_s19_buybacks.prices`): Mubasher daily closes from 2019-01-01 with
cash dividends after the 10% tax added on the ex-session (`trader.value_quality.with_dividends`),
so the one-session return from the cum close to the ex close is (ex close + 0.9 × dividend) ÷
cum close − 1. D2 verdicts `corrected` and `unresolved` are bad prints. Dividends: the latest
D5 table (`egx_data/silver/dividends/`), cash, `use` true, ex-session from 2019.

## Event, entry, outcome (fixed)

1. **Event:** each used cash dividend whose EGX notice day is before the cum session (the
   stock's last session before the ex-session); otherwise skipped and counted. Counts on
   2026-12-06: 396 events on 101 stocks, 7 skipped for a late notice (2019: 24; 2020: 19;
   2021: 29; 2022: 57; 2023: 57; 2024: 78; 2025: 76; 2026: 56).
   (`tools/omie_s22_dividend_exday.events`, test in `tests/test_s22.py`.)
2. **Entry:** the cum close. **Exit:** one session later (the ex-session's close, or the next
   session the stock traded).
3. **Outcome:** exactly S19's (`outcomes`, h = 1): the stock's return with the kept dividend,
   minus the equal-weighted return of every other stock with a close on both dates, minus the
   round-trip cost (Law-153 fees on EGP 1,000 plus both halves of the Corwin–Schultz spread over
   the 20 sessions up to entry). Skips counted by reason.

## Pass rule (fixed; S19's `judge`)

All events, before 2023, 2023 on (the later half is the holdout the roadmap asks for): mean net
outcome above zero and the lower end of its 95% month-clustered bootstrap interval (2,000
draws, seed 17) above zero, in all three parts, with ≥ 40 events overall and ≥ 15 per half.
Too few → INCONCLUSIVE; else **FAIL**.

## What a result means (fixed)

* **PASS:** dividend capture goes into the watch-only forward journal (C5) from the next
  ex-date; no money (the roadmap gate applies). Reported with the share of the dividend the
  price kept.
* **FAIL:** the ex-date drop eats the dividend on EGX after costs; dividends stay a reason to
  hold, never to trade around the date.
* Not part of this test: buying days before the ex-date (a run-up), stock dividends, other
  holding periods, other tax treatments; each would need its own registration.

## Ledger

Batch `s22_v1`: 1 hypothesis, 1 test (h = 1). Ledger total before this run: 322.

## Known limits, stated before the run

* Survivors only (D4); prices from 2019 only; Mubasher closes; dividends only where D5 holds a
  price on the ex-session (a dividend without a price that day is not used).
* Inferred ex-dates (D5 rule 3) are included; if EGX's real ex-date differed, that event is
  mis-timed.
* The 10% tax is the individual resident's rate; other holders keep a different share.
