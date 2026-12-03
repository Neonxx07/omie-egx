# D5: dividends and total returns (2026-11-24)

Plan (`d1_c5_foundation_2026-11-18.md` §6): cash dividends from EGX disclosures, checked
against `last_cash_dividend` on EGX's stock pages; price-return and total-return series built
separately; C5 marks stay price-only until a v2 says otherwise.

Run: `.venv/bin/python tools/omie_d5_dividends.py` (no network; also in the nightly run).
Rules: `warehouse.dividends` (tests `packages/warehouse/tests/test_dividends.py`).

## Found first

* **Mubasher's closes are split-adjusted, not dividend-adjusted.** At 88 dividend dates on
  54 stocks the ratio of Mubasher's close to EGX's raw close does not move (largest change
  0.45%), while it does step at splits. So every result so far is a **price return**, and a
  dividend paid before a later split must be divided by that split's factor.
* **The only amount source on file was thin:** Yahoo dividends are dates only (27 stocks);
  EGX's stock pages show only each stock's latest dividend (192 stocks).
* **EGX's "Corporate Actions" disclosure section prints every dividend in a fixed form**
  (ISIN, amount per share, currency, dividend date, ex-date, payment date, coupon). The
  archive held only 2026 Q3 of it. It is now in the year archive (`omie_d4_listing_archive.py`,
  section 4, before the T-bill-heavy section 11), downloading back to 2010 in the nightly EGX
  budget, about 15 requests in all.

## How a dividend becomes a total return

1. `parse_notice` reads a notice; a missing field stays missing (no guessed ex-date).
2. A corrected notice repeats the event: the latest per (ISIN, dividend date, coupon) is kept.
3. Ex-session: EGX's ex-date, or the first session after the dividend date (`ex_inferred`).
4. Currency: a US$ dividend on an EGP-quoted stock is converted at the EGX-implied rate (D8)
   on the ex-session, and the reverse for US$-quoted stocks.
5. Scale: divided by every checked split or bonus factor after the ex-date
   (`corporate_actions` and `eodhd_actions` with `apply`, the documented ledger, and stock
   dividends from the same notices where no other event is within 5 days).
6. `use` only when a previous close exists and the yield is between 0 and 30%; the rest are
   listed for a person to check.
7. `total_return`: on the ex-session r = (close + dividend) / previous close. The price index
   and the total-return index sit side by side in `silver/total_returns/total_return_daily.parquet`.

## Result today (2026 Q3 notices only)

24 notices: 11 cash dividends on 11 stocks, 13 stock dividends; all 11 cash used (yields 0.3% to
7.4%), 4 ex-dates inferred, 1 converted from US$.

* Check 1, against EGX's stock pages: 9 dividends on both, the same amount on 8. The ninth
  is B Investments: US$ 0.0305 declared, the page shows 1.50 EGP (49.2 EGP/US$); the
  EGX-implied index rate that day gives 1.56 (51.1). A 4% rate gap on US$ dividends is a
  known limit.
* Check 2, split scale against EGX raw closes: 1 dividend, within 2%.

The checks are small because the history is not downloaded yet; they rerun every night and
grow as section 4 fills.

## Not done (on purpose)

* Nothing reads the total return. C3, the paper portfolio and the forward journal stay on
  price return; switching any of them is a new registered version.
* Dividends before Mubasher's history or on stocks with no price (D4's 74 gone companies) are
  parsed but not used.
* Withholding tax on dividends is not deducted; a total return here is gross. The rate to use
  (not checked here) is for the registered rule that uses it to decide.
