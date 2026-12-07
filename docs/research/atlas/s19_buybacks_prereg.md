# S19 v1 pre-registration: do EGX stocks beat the market after a buyback program starts? (2026-12-05)

**Written before any outcome is seen.** Only notice counts have been looked at (below); no
price, return or market comparison for any event has been computed.

## Question

When a listed company starts buying back its own shares (treasury-stock purchases, disclosed
on EGX), does its stock beat the rest of the market over the next 20 or 60 sessions, after
trading costs? Worldwide, open-market buyback announcements are followed by excess returns
(the buyback anomaly); this asks whether that holds on EGX and is large enough to trade.

## Data (fixed)

* Notices: EGX news-search section 7 ("insiders and treasury stocks"), held raw on this laptop:
  `raw/bff/egx/news-search-history/sec7` (quarterly, 2016Q1–2026Q3) and
  `raw/bff/egx/listing-archive/sec7` (2025–2026). Deduplicated by notice code.
* Classification: `trader.buybacks.kind` (tests in `packages/trader/tests/test_buybacks.py`):
  the heading decides; a heading that only says "treasury stocks" is decided by the English
  text after "Content", then the Arabic text after "مضمون"; both or neither → `unclear`, never
  an event. Counts on 2026-12-05: 2,500 buy, 161 sale, 32 unclear, 2,292 insider bulletins,
  366 other.
* Excluded: buy notices about purchases on another exchange (text mentions Kuwait; 27).
* Prices: Mubasher daily from 2019-01-01, with cash dividends after the 10% tax
  (`trader.value_quality.with_dividends`, addendum 4). Sessions with a D2 verdict of
  `corrected` or `unresolved` are bad prints.

## Event, entry, outcome (fixed)

1. **Program start:** a buy notice for an ISIN with no buy notice for that ISIN in the 90
   calendar days before (`trader.buybacks.program_starts`; history from 2016 is used to find
   starts, so a 2019 start is not just the first in the data). Publication day = the notice's
   date stamp. 138 starts from 2019; 122 on stocks with prices (2020: 24, 2021: 18, 2022: 22,
   2023: 12, 2024: 17, 2025: 12, 2026: 17).
2. **Entry:** the stock's close on its first session strictly **after** the publication day
   (notices appear during the session; nothing uses the same day).
3. **Outcome at h = 20 and h = 60 sessions** of the stock's own trading: its return from entry
   to entry + h, minus the equal-weighted mean return of every other stock with a close on both
   of those two dates (same dividend treatment), minus the round-trip cost
   (`trader.case_count.round_trip_cost`: Law-153 fees on EGP 1,000 plus both halves of the
   Corwin–Schultz spread over the 20 sessions up to entry).
4. Skipped, and counted by reason: no prices; fewer than 20 sessions before entry; exit beyond
   the data; a bad print at entry or exit.

## Pass rule (fixed)

* Parts: all events; first half (published before 2023-01-01); second half (2023 on).
* For a horizon h: the mean net outcome is above zero **and** the lower end of its 95%
  month-clustered bootstrap interval (2,000 draws, seed 17; the S17 procedure) is above zero,
  **in all three parts**.
* **PASS** if at least one horizon passes with at least 40 events in all and 15 in each half.
  Too few events → **INCONCLUSIVE**. Otherwise **FAIL**.

## What a result means (fixed)

* **PASS:** buyback starts go into a watch-only forward journal (C5 style) from the next
  session; a card line may name a running buyback. No money: the roadmap's gate still applies.
* **FAIL:** buybacks are not a trading signal on EGX; they may still be shown as a fact
  ("the company is buying its own shares"), never as a reason to buy.

## Ledger

Batch `s19_v1`: 1 hypothesis, 2 tests (h = 20, 60). Ledger total before this run: 316.

## Known limits, stated before the run

* Survivors only (D4); prices from 2019 only.
* Daily execution notices are what EGX publishes; the board decision may come a few days
  earlier, so the entry can be late (a bias against passing).
* Programs overlap with the 2020 COVID crash and the 2022–2024 devaluations; the comparison
  with other stocks on the same dates removes the market move, not company-specific news.
