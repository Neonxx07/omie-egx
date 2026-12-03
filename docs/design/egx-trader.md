# EGX Trader — the platform's trading module, benchmarked against Jake Schincariol's Day Trader

**2026-10-27, proposed.** Source reviewed read-only:
[`Jakeschincariol/day-trader-skill`](https://github.com/Jakeschincariol/day-trader-skill)
(MIT, commit `3d0f4ef`, 2026-10-20): 11 Claude skills, each a `SKILL.md` plus
a stdlib Python tool, over free US data (Yahoo charts, Nasdaq symbol lists,
SEC EDGAR, the House Clerk). Paper trading by default; nothing executes
without the user's yes. Plan: [`ROADMAP.md`](../../ROADMAP.md) §Direction
change. Evidence on prediction:
[`RESULTS_WARNING_SIGNALS_2026.md`](../research/RESULTS_WARNING_SIGNALS_2026.md).

## The data reality on EGX (measured 2026-10-27)

| need | US (Jake) | EGX, permitted to OMIE |
|---|---|---|
| daily stock bars | Yahoo | EGX BFF close + volume back to 2005 (43 of 222 securities so far); full daily OHLC only from 2026-10-08 (market-watch); Yahoo `.CA` daily OHLC (terms not satisfied — private only) |
| **intraday stock bars (1/5-min)** | Yahoo | **none.** Yahoo returns no intraday data for `.CA` (`KeyError: tradingPeriods` at 5m and 1h, checked 2026-10-27); Mubasher's intraday file is disallowed; EGX.news is unverified |
| intraday index | — | EGX 30 every 5 minutes, captured by OMIE since 2026-10-08 (14 sessions × 61 points) |
| symbol list | Nasdaq Trader | EGX `stock-info` (263 securities) and `stock-categories` (tiers, short-selling list), daily |
| company filings / news | SEC 8-K, Yahoo headlines | EGX disclosure feed (`news-search`), bilingual reader with authoritative section types |
| insider trades | House Clerk PTRs (Congress) | EGX "Insider Trading Executions / Treasury Stocks" disclosures |
| broker | Alpaca, Interactive Brokers (official APIs) | none identified with a public retail API |

**Consequence:** every skill that runs on daily data can be matched on EGX;
the minute-bar skills (opening-range entry, intraday Time Machine) cannot,
for stocks, with free permitted data. EGX 30 intraday becomes testable once
about 60 sessions are captured (around January 2027).

## Skill by skill

| Jake's skill | EGX version | data | build state | same result as Jake? |
|---|---|---|---|---|
| **trader-news** | EGX disclosures + permitted news per followed company, with the day's move beside each | `news` package | tested; schedule pending (D5) | **yes**, and better typed (EGX's own sections, Arabic) |
| **trader-pelosi** | **EGX insider tracker**: insider and treasury-stock disclosures, alert once per filing, per company history | `news` reader (`insider_trade`) | reader done; tracker ⚪ | **yes, EGX-equivalent** (insiders instead of Congress) |
| **trader-analyst** | results from EGX filings, period over period | `filings.statements` | digital path tested | partly — needs text-native filings (D7) |
| **trader-scanner** | daily scans: 20-day closing-high breakout, oversold, unusual volume vs own 20-day median, drawdown from peak — **filtered by T+0 tier** | warehouse daily prices | ⚪ | **yes for daily scans**; no intraday ORB |
| **trader-alerts** | levels the user sets, new disclosures for followed companies | daily capture | ⚪ | yes, end-of-day (not live) |
| **trader-exit** | stop and target from the user's own plan, on daily bars | — | ⚪ | partly (no intraday opening range) |
| **trader-risk** | user limits: max loss, position cap, T+0 eligibility, short-sale list, price-limit awareness | `stock-categories` | ⚪ | **yes**, plus EGX rules Jake has no need for |
| **trader-budget** | whole-share sizing inside the user's limits, EGP | — | ⚪ | yes |
| **trader-timemachine** | **daily Time Machine:** block-bootstrap replays of the user's plan over the next N sessions from the stock's own daily history, plus every past date the same setup fired — corporate-action quarantine applied | warehouse + quarantine | ⚪ | **yes in kind, at daily resolution** |
| **trader-entry** | — | intraday bars | ⛔ no data | **no** |
| **trader-broker** | paper journal only | — | ⛔ no EGX broker API | **no** (paper trades recorded, no execution) |

## Where OMIE can do better than the US pack

1. **Point-in-time honesty:** every alert and scan carries when OMIE first saw
   the information; a backtest cannot use a disclosure before it was public.
2. **Corporate-action quarantine:** splits, rights issues and data breaks are
   excluded from replays instead of looking like crashes (86 sessions found).
3. **EGX market rules built in:** only categories A and B are eligible for
   T+0 and margin; 32 stocks for securities lending; the tool says so before
   suggesting a same-day plan is even possible.
4. **Bilingual, authoritative news typing:** EGX's own disclosure section
   outranks keyword guesses (fixed two classifier errors on real data).
5. **Base rates first:** every "odds" output is shown beside the unconditional
   base rate — on EGX a 10% fall within 60 sessions happens from roughly one
   day in three to one in four, so odds that do not beat it are not an edge.
6. **Investor flows by nationality** (daily since 2026-10-08) beside each move.

## What does not change

* **No prediction is claimed.** The 2026 check found that four standard
  signals gave no warning before the fall; simulated odds are a description
  of history, said once and plainly, as Jake's pack also does.
* **Nothing executes.** No order leaves OMIE; paper trading is the only mode
  until a broker with a public API exists and the owner approves.
* **Personal use first.** Tools answer the user's own plan with the user's
  own levels. Publishing buy/sell calls to others is investment advice —
  in Egypt a regulated activity — and needs legal advice and probably a
  licence before it happens (D14).

## How it connects

**OMIE is a financial platform, not a set of AI skills.** Jake's pack is the
feature benchmark; its delivery format (Claude `SKILL.md` files) is not
copied. Each capability is a module of the platform
([`ARCHITECTURE.md`](../../ARCHITECTURE.md)):

```
packages/trader (engine: setups, evidence, plans, replays, risk, sizing, journal)
      │  called by
worker jobs (nightly scan, alerts, journal scoring)  +  application services
      │  stored in
application database (signals, plans, paper trades, alerts, track records)
      │  served by
API (/api/v1) and the website: scanner page, signal page with its record,
plan builder, Time Machine page, insider and news pages, alerts, journal
```

Command-line tools (`tools/egx_trader.py`) exist only for development and
verification. Research pages (news, insiders, scans described as facts) pass
the display-rights gate; signals and plans are shown to the owner only until
D14 is settled.

## Build order

1. **Data:** finish the price backfill (179 securities, polite batches); daily
   OHLC from market-watch going forward; tier and short-sale flags from
   `stock-categories`.
2. **egx-news** and **egx-insiders** (the reader exists; mostly plumbing).
3. **egx-scanner** (daily scans) with tier filtering.
4. **egx-exit**, **egx-risk**, **egx-budget** (calculators over the user's plan).
5. **egx-timemachine** (daily bootstrap + historical analogs), pre-registered
   validation on past setups before it shows any odds.
6. **egx-alerts** (end of day).
7. **egx-journal** (paper trades, for honest track records).
8. Revisit intraday (EGX 30 only) after ~60 captured sessions.

Each step: tests on synthetic fixtures, one genuine-data check, strict mypy,
licence gate. Jake's code may be reused with attribution under its MIT
licence; most of it is US-specific and is better re-implemented on OMIE's data
layer.

## Built — 2026-10-27 (X3, first increment)

`packages/trader` (15 tests) + `tools/egx_trader.py scan`:

* four daily setups (20-day breakout / breakdown, RSI oversold / overbought),
  computed point-in-time;
* evidence per signal: independent past occurrences (one per outcome window),
  hit rate with a 90% Wilson interval, the base rate, a binomial p-value, and a
  **Benjamini–Hochberg q-value over every security × setup the scan tested**;
  `actionable` needs ≥ 30 occurrences, a hit rate above the base rate and
  q ≤ 0.10;
* corporate-action quarantine excludes windows (a found-and-fixed bias:
  excluding a window must not let a later entry in it be scored instead);
* plans: entry, a two-sigma-week volatility stop, 2R target; refused above
  10% risk or for an impossible price;
* EGX rules stated per signal: T+0 tier, short-selling eligibility;
* ESTHMR inputs refused by construction.

**First real scan (session 2026-10-26, 31 securities, 124 pairs):** before the
false-discovery correction, 5 SELL breakdowns looked "actionable"; after it,
**none** — the best has q = 0.40. With 124 pairs, about six would pass an
uncorrected 90% bound by luck alone. Current volatility makes every stop
wider than 10%, so no plans were produced. Output:
`egx_data/trader/scan_2026-10-26.json` (private).
