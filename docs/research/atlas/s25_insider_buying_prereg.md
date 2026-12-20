# S25 v1 pre-registration: do EGX stocks beat the market after insiders start buying? (2026-12-16)

**Written before any outcome is seen, and before most of the data exists.** Only trade and event
counts have been looked at (below). No price, return or market comparison has been computed for
any event. The 2020–2026 bulletins are mostly not yet downloaded: they arrive nightly, newest
first (`tools/omie_insiders.py`, roadmap C9).

Research only. A pass creates a watch-only forward journal, never a trade (ADR 0050, 0054).

## Question

When a company's board members, managers or their related parties start buying its shares, does
the stock beat the rest of the market over the next 20 or 60 sessions, after trading costs?
Worldwide, insider purchases are followed by excess returns. Sales are not, because insiders sell
for many reasons. This asks whether the purchase effect holds on EGX and is large enough to trade.

## Data (fixed)

* Trades: `egx_data/silver/insider_trades/insider_trades.parquet`, built by `tools/omie_insiders.py`
  from EGX section-7 daily bulletins. The parser is `trader.insiders`, with tests in
  `packages/trader/tests/test_insiders.py` and `tests/test_insider_trades_table.py`.
  * 2017-04 to 2020-04: the bulletins' own text.
  * 2020 on: the English PDFs.
  * The ISIN comes only from a name EGX printed beside exactly one ISIN. Unmatched rows are never
    events.
* Roles: `insider` (board, management) and `related` (their related parties) count. Major
  shareholders, employee schemes and `other` are **excluded**; they are a separate question.
* Counts on 2026-12-16 (all years held):
  * insider buy 1,750 rows, sell 1,184;
  * related buy 1,064, sell 1,170;
  * major holder buy 316, sell 37.
* Prices: Mubasher daily from 2019-01-01 plus EGX end of day, with cash dividends after the 10% tax
  (`trader.value_quality.with_dividends`). Sessions with a D2 verdict of `corrected` or `unresolved`
  are bad prints.

## Event, entry, outcome (fixed)

1. **Buying start:** a bulletin in which an ISIN has an insider or related buy, where:
   * insider + related shares bought on that bulletin ≥ shares sold on it;
   * the ISIN had no insider or related buy in the 90 calendar days before. Trade history from 2017
     is used to find starts, so a 2019 start is not just the first in the data.

   Publication day = the bulletin's date stamp, which is the morning after the trading session it
   reports.

   Starts so far: 2017: 64, 2018: 100, 2019: 86, 2020: 36 (to April), 2026: 14 (from the first
   3 PDFs). The ones with prices are 2019 on.
2. **Entry:** the stock's close on its first session strictly **after** the publication day.
3. **Outcome at h = 20 and h = 60 sessions** of the stock's own trading. Take the stock's return from
   entry to entry + h. Subtract the equal-weighted mean return of every other stock with a close on
   both of those dates, with the same dividend treatment. Subtract the round-trip cost
   (`trader.case_count.round_trip_cost`). This is the S19 procedure unchanged.
4. Skipped, and counted by reason:
   * no prices;
   * fewer than 20 sessions before entry;
   * exit beyond the data;
   * a bad print at entry or exit.

## Pass rule (fixed, as S19)

* Parts: all events; first half (published before 2023-01-01); second half (2023 on).
* For a horizon h, both must hold **in all three parts**:
  * the mean net outcome is above zero;
  * the lower end of its 95% month-clustered bootstrap interval is above zero (2,000 draws,
    seed 17).
* **PASS** if at least one horizon passes with at least 40 events in all and 15 in each half.
  Too few events → **INCONCLUSIVE**. Otherwise **FAIL**.

## When it runs (fixed)

Once, on the first of these:
* the nightly PDF backfill has no bulletin left;
* 2027-09-30, with whatever is held then.

The held date range is reported. Until then no outcome is computed, not even for the 2019–2020
events already held.

## What a result means (fixed)

* **PASS:** buying starts go into a watch-only forward journal (C5 style) from the next session. A
  card line may say "insiders bought". No money: the roadmap's gate still applies.
* **FAIL:** insider buying is not a trading signal on EGX. It may still be shown as a fact, never as
  a reason to buy.

## Ledger

Batch `s25_v1`: 1 hypothesis, 2 tests (h = 20, 60). Ledger total before this run: 618.

## Known limits, stated before the run

* Survivors only (D4); prices from 2019 only.
* EGX bulletins carry no trader name and no price. Size is in shares, so a large buy in a cheap
  stock and a small one in a dear stock count the same.
* The bulletin appears the morning after the session, and entry is one session after that.
  Anyone who saw the trade on the screen had a head start (a bias against passing).
* About 3% of rows are unmatched (dual listings, rights issues, unusual names); they cannot
  become events.
* Starts overlap with the 2020 COVID crash and the 2022–2024 devaluations. The same-date market
  comparison removes the market move, not company-specific news.

## Addendum 1 (2026-12-20, still before any outcome)

A data fix, not a change of rule. The PDF parser (`trader.insiders.pdf_trades`) missed wordings EGX
also prints:
* "related parties **of**";
* "main sh(a)reholder";
* "ESOP";
* "sold" and "bought".

A row in one of those wordings was swallowed into the next row's company name, so its trade was lost
and that company stayed unmatched. The fix reads every wording found in the first 25 bulletins, and
a test covers them. ESOP counts as an employee scheme and stays excluded, like the other schemes.

From now on each bulletin's extracted text is kept, so a later parser fix reaches every bulletin
already read. The 25 bulletins read before the fix are queued to be read again. A 404 is retried
once, after every untried bulletin, and only then becomes final. Event definition, entry,
outcomes, pass rule and trigger are unchanged.
