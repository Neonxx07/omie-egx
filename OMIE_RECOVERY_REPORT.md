# OMIE recovery report

Started 2026-12-07 from the owner's "master recovery and execution" brief. Updated as work
lands; every claim below was checked on the date given. Rules unchanged: no live trading, no
orders, ADR 0050 and 0054 stand, the paper six-month record (from 2026-11-08) is required
before any real-money review, and the owner's approval is always needed.

## 1. Initial audit (2026-12-07)

* Repository clean on `provider-and-filing-intelligence`, pushed to the private GitHub repo;
  public copy at Neonxx07/omie-egx. Database `omie_egx.duckdb` (2.4 MB, small: most data is
  Parquet under `egx_data/silver`). Paper ledgers backed up to `egx_data/backups/paper_2026-12-07/`.
* Tests: **2,174 passed** (the 2,101 figure was an earlier count). mypy clean on
  `packages/trader`. Ruff is not installed in the environment, so lint was not run.
* 323 pre-registered tests recorded in `docs/research/atlas/trial_ledger.csv`; none has shown
  an advantage over the market after costs.

## 2. Bugs fixed (commit 041e48f)

| bug | root cause | fix | test |
|---|---|---|---|
| paper reports one session behind (3 Dec while 6 Dec held) | EGX's stock-info feed always carries the previous session's closes; the frozen paper rules are defined on it, and fills are booked at the right session's close a night later | rules and ledgers unchanged; the report adds a labelled line valuing the holdings at the newest EGX end-of-day session | rehearsed on copies of the real ledgers |
| two dollar-quoted holdings (EGBE, VLMR) valued as pounds | stock-info closes for US$ listings were read as EGP | closes and dividends converted at EGX's daily rate (CASE30 ÷ CASE30USD, ≤ 5 days old); no rate → left out, never guessed; one appended `currency_correction` per dollar position re-counts shares at each trade's rate (cash was always right) | `test_paper.py` (3 new) |
| the USD line used a rate from 2026-10-08 | a Yahoo series in the database stopped updating | EGX's daily rate | — |
| a holding with no close at all would be valued at 0 | `close or 0.0` | raises | `test_paper.py` |

Takes effect in the 18:15 nightly run. Earlier marks stay as written (append-only ledgers).
Effect: EGBE in v1 goes from 20,372 recorded shares to 374.7; portfolio values move only by
the dollar's change since entry (about −0.5% on the dollar positions).

## 3. Data integrity checks added

The fundamental engine excludes, with the reason shown, any company whose earnings yield is
more than 3× away from the one implied by EGX's own P/E, or whose figures cannot be real
(earnings yield > 100%, book/price > 10×, gross margin > 100%, operating margin > 150%,
ROE > 200%). On 2026-12-03 this caught 16 companies, among them SEIG (statements labelled USD,
EGX's P/E implies EGP) and BONY (operating margin 324%).

## 4. Data coverage (2026-12-07)

| data | coverage | limit |
|---|---|---|
| daily prices | whole market from 2019 (197–215 stocks a year); about 40 stocks before | 2015–2018 for the whole market is missing; EODHD failed its trial (9 of 18 checks) |
| companies that left EGX | 74 known, none priced | survivors only: long-only results are flattered |
| annual fundamentals | 144–167 companies a year, FY2016–FY2025, 188 in all; equity, liabilities, cash, CFO, capex | about 15 companies' latest year is missing (figures 23 months old); June fiscal years such as EAST missing from the annual table |
| statement lines | EBIT, EBITDA, debt, current assets/liabilities, finance cost, gross profit for about 186 companies | from Mubasher's pages; restatements may differ from what was first filed |
| publication dates | 1,451 of 1,572 company-years dated by an EGX announcement; the rest by rule (D7) | — |
| dividends | 864 cash dividends 2010–2026 (D5) | a dividend without a price that day is unused |
| quotes / order book | none | spreads are estimated, not measured |

## 5. Integration status

| source | state | what it unblocks | cost |
|---|---|---|---|
| ESTHMR | disconnected; needs `/mcp` in an interactive session | buyout prices for leavers, tender offers, filings | free (owner's account) |
| Mubasher login | not signed in | 14 missing tickers (D3) | free |
| EGX news archive | downloading nightly (22 requests/day limit) | tender offers (section 3), weeks to complete | free |
| EODHD | trial failed 9/18 | — | not recommended |
| EGID order-book feed | not requested | real spreads | paid; ask for terms only |
| delisted-price vendor | none chosen | survivorship fix | paid; coverage unverified |
| gold (C8) | owner decision | market rule with gold | — |
| POUL factor | waits for an EGX notice | one merger adjustment | — |

## 6. Remaining owner decisions

1. Reconnect ESTHMR (`/mcp`) — cheapest, most useful.
2. Sign Mubasher in for D3.
3. Gold in the market rule (C8).
4. Whether to start a paper ledger for the fundamental engine (a v3, like v2: rules frozen and
   hashed first, approved by the owner).
5. Whether to ask EGID for depth-feed terms.

## 7. Fundamental engine (commit 91a1527)

`trader.fundamental_score` + `tools/omie_fundamentals.py`: value (earnings yield, book/price,
free-cash-flow yield, EBITDA/EV), quality (ROE, ROIC, gross and operating margin, cash
conversion, profitable years), safety (interest cover, net debt/EBITDA, current ratio;
equity/assets for financials), growth (revenue, profit), liquidity and data confidence. Banks,
other financials and companies ranked apart; a missing figure scores 0; every ranked company
carries its strongest and weakest figures, every excluded one its reasons. Share-count change
is shown but not scored (the estimate is too noisy). 2026-12-03: 102 ranked, 86 excluded
(35 weak interest cover, 29 losses, 16 data checks, 15 stale figures, 14 illiquid).
**A research view, not a buy signal.** Dividend yield is shown, not scored.

## 8. Costs (commit f04fb85, `docs/research/atlas/cost_model_2026-12-07.md`)

Round trip, fees only: 0.94% at EGP 1,000, 0.40% at 10,000, 0.35% at 100,000. Realistic (fees +
half the estimated spread + impact) for EGP 10,000 in the 100 most traded stocks: 1.1–1.3%.
The spread estimator barely varies with liquidity, so it likely overstates spreads for liquid
stocks; it needs measuring. New tests report optimistic, realistic and conservative costs.

## 9. Benchmarks

Equity: EGX's EGX30 total-return index (dividends in, from 2009). Cash: 91-day T-bills after the
20% tax, monthly from IMF yields to 2025-08 then CBE auctions (`egx_data/reference/tbill_*.csv`,
latest auction held 2026-11-03, 25.0%). 2019-01 → 2026-11: EGX30 TR +22.6% a year, T-bills after
tax +17.1%; the market beat T-bills in 52% of 12-month windows, worst gap −47 points. Gaps: no
equal-weight total-return benchmark for the investable universe yet; the T-bill file needs a
regular refresh.

## 10. Primary experiment: does value + quality beat EGX30 TR and T-bills after costs?

**Not run yet.** What exists: B2-VQ (registered 2026-11-14) was run twice (price-only and with
dividends): not shown against the equal-weighted market in the 2023–2026 holdout, ahead of
T-bills by about what the market was. That holdout has been seen, so any new historical test of
a richer composite is exploratory by definition. The defensible design is:
1. pre-register the engine's rule (overall score, top 10, sector cap, liquidity floor, monthly,
   realistic costs at the stated order size) before any backtest;
2. run it once on 2019–2026 with point-in-time inputs (needs historical market values in EGP:
   Mubasher's, converted for dollar listings) and label it exploratory;
3. the only clean out-of-sample is forward: a paper ledger from approval on (decision 4).

## 10a. Gap discovery and pattern learning (S23, 2026-12-07)

Owner brief "EGX outperformance gap discovery". Gap scanner, move episodes, a quarterly panel of
eight conditions, 276 patterns, discovery 2019–22 and one test on 2023–26
(`s23_patterns_results_2026-12-07.md`, method in `s23_gap_discovery_method.md`).

* **No condition picked winners** after costs. Ledger now 618 tests, still none passing as a buy rule.
* **Four avoid patterns held out of sample**, the strongest "expensive & middling quality"
  (−6.5% a quarter against the market, gross). About one of the four may be luck. Watch-only.
* Episodes: big winners usually give back about a fifth next quarter; big losers were mostly
  expensive stocks that had already run up. The value screen avoids losers but does not find
  winners. Earnings releases sit near the start of winners 3.5× as often as chance (plausible,
  not causal).
* Data fixes: unadjusted splits/bonus issues and one-day bad prints in both price sources are
  now cleaned (`trader.gaps.action_factors`, `glitches`).

## 11. Outstanding risks

Survivorship (no leaver prices); seven years of whole-market prices (low power); estimated,
not measured, spreads; Mubasher statements may hold restated figures; currency labels wrong in
places (the data check catches large errors, not small ones); one-person review of code.

## 12. Next priorities

1. Pre-register and run the exploratory value + quality test (§10), with the S23 avoid patterns shown beside it.
2. Put the fundamental ranking in the nightly brief and the demo page (research mode).
3. Measure spreads (EGX market-watch bid/ask if published, or the owner's real fills).
4. Equal-weight total-return benchmark for the investable universe; T-bill auto-refresh.
5. Fill the June-fiscal-year and stale-figure gaps in the annual table.
