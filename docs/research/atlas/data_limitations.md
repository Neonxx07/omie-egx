# Data limitations that remain after D1–D8 (closed 2026-12-05)

ADR 0054 §2: no new strategy before the data fixes; what they could not fix is listed here and
must be stated with every result that touches it. Details in each D document.

| fix | state | what remains, and what it biases |
|---|---|---|
| D1 whole-market prices | nightly from EGX market-watch since 2026-11-17 (`d1_prices_2026-11-17.md`) | before that date the history is Mubasher's; a missed night is a gap until backfilled |
| D2 bad prints | 166 checked: 113 real, 36 bad, 17 unresolved (`d2_prints_2026-11-22.md`) | 17 unresolved prints are quarantined, not corrected |
| D3 missing tickers | 9 of 55 loaded (`d3_tickers_2026-11-22.md`) | **14 provider gaps** need a signed-in Mubasher session (owner); the rest are dormant or gone |
| D4 companies that left | 74 gone, none priced; 31 leavers labelled from EGX notices (`d4_delisted_2026-11-24.md`, `..._28_reasons.md`) | **survivors only**: every long-only result is flattered. Of the leavers with a clear reason, 70% paid holders (buyouts/mergers), so the bias is smaller than "gone = zero" |
| D5 dividends | EGX Corporate Actions notices 2010–2026: 864 cash dividends on 193 stocks; total-return series beside price | a dividend without a price that day is not used; one archive page of 2010 and of 2014 still to fetch (page-size bug fixed 2026-12-05); Mubasher closes are price return |
| D6 benchmarks | EGX30 nightly from EGX, EGX30 total return from 2009 (`d6_d8_2026-11-21.md`) | T-bills are monthly (IMF yield / 12, then auctions), not a daily accrual |
| D7 statement dates | `known_at` rule, addendum 2 (`d7_statement_dates_2026-11-25.md`) | 415 company-years still dated by rule, not by an announcement |
| D8 dollar listings | converted to pounds | — |

## Stated with every result

1. Survivors only (D4).
2. Prices before 2019 cover about 40 stocks; the whole market from 2019 (Mubasher).
3. Under 8 years of whole-market history: low power; "not shown" is not "disproved".

## Notes added 2026-12-06

* EGX's firewall rejected a news-search request carrying `searchText` ("Request Rejected",
  first request of the day, 2026-12-06). Keyword search is not used; section 3 (tender offers)
  is downloaded whole by the archive (~16 pages a year).
* The nightly disclosures step checked the 40-request budget, not EGX's 22; fixed 2026-12-06
  (one request over on 2026-12-05).
* Cost check (2026-12-07, after S19–S22; changes no verdict): every test prices an
  EGP 1,000 order, where fixed fees are 0.47% a side; at EGP 10,000 they are 0.20%, at
  100,000 0.18%. Corwin–Schultz full spread over the last 20 sessions, mid-2025 on: median
  0.89% for the 30 most traded stocks, 1.08% for the next 70, 1.15% for the rest (COMI
  0.41%). The Abdi–Ranaldo estimator gives a median of 0 (truncated), so the true spread is
  likely lower than Corwin–Schultz says for liquid stocks. Gross edges near 1% (S22) may
  therefore survive at larger orders in liquid stocks; that can only be tested forward
  (events after 2026-12-07), registered first, never by re-scoring past runs.
