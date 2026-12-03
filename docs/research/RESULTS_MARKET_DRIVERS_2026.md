# What moves EGX stocks, and was there a warning? (2026 market-driver study)

**Run 2026-10-29/30** on OMIE's private warehouse. Reproduce with
`.venv/bin/python tools/market_drivers.py`; per-security results stay private
in `egx_data/research/` (`market_drivers.json`, `move_catalogue.parquet|csv`,
ADR 0046). No price levels are reproduced here, only returns and statistics.

**Read this first: the coverage limit.** OMIE holds checked daily history for
**40 of 225 listed equities**: 24 food and beverage, 6 construction, 6 real
estate, 4 others, and **only 2 of the 31 EGX 30 members**. These are mostly small
and mid caps. Every result below describes *these 40 stocks*, not "the EGX".
The nightly backfill adds up to ~22 a night, so this gap is closing.

## How it was done (fixed before the results were seen)

* **Grid:** EGX 30 sessions 2005-01-02 → 2026-10-29, 5,279 sessions. The
  index has no closes 2026-09-21 → 10-07, so windows spanning that gap are
  longer in calendar time.
* **Prices:** split- and bonus-adjusted EGX closes. Every quarantined session
  (75 among these stocks: unexplained jumps and unadjusted actions) makes any
  window containing it ineligible.
* **Three periods:** *discovery* 2005–2015 only sets the direction a signal
  is expected to work in; *validation* 2016–2020 and *test* 2021–2026 judge
  it. The test period was used to choose nothing.
* **Outcome of a signal:** the stock's log return minus the EGX 30's, from
  the **next** session's close (the one-day lag a person acting on an
  end-of-day signal faces), over 5, 20 and 60 sessions, **net of a 0.31%
  round trip** (broker + EGX/MCDR/FRA + stamp duty at EGP 50,000 per order).
* **Independence:** one firing per stock per outcome window. **Inference:**
  bootstrap resampling of whole calendar months, because stocks firing in the
  same month share one market. **Multiple testing:** Benjamini–Hochberg across
  all 48 signal × horizon tests, separately for validation and test.
* **Verdicts:** *supported* = same direction in both later periods and q ≤ 0.10
  in both; *provisional* = same direction in both but significant in at most
  one; *rejected* = direction flipped; *insufficient* = under 30 firings in
  some period.
* **Moves:** the largest non-overlapping windows with |return| ≥ 15% in 5
  sessions, 25% in 20 or 40% in 60, **and** ≥ 2× the stock's own trailing
  volatility over the horizon. Each move is attributed to the **market**
  (beta × EGX 30 carries ≥ half), **broad** (the other covered stocks,
  equal-weighted, carry ≥ half), **sector**, **company** (abnormal return
  ≥ two thirds) or **mixed**.
  * *Post-hoc revision, labelled as such:* the "broad" class was added after
    seeing that the October 2021 small-cap sell-off was labelled "company".
    It changes descriptive labels only, not any signal test.

## A. Executive findings

1. **Most big moves in these stocks are not the market's.** Of 20-session
   moves, the EGX 30 carried **7% of rises and 19% of falls**. In 2021–2026
   it carried **1%**. The EGX 30 is thirty large caps and has decoupled from
   these smaller stocks.
2. **What these stocks share is a broad small-cap factor, not their
   sector.** Of weekly return variance (median stock), the EGX 30 explains
   **0.07–0.37**, depending on era:
   * equal-weight of the other covered stocks: adds **0.11–0.17**;
   * the stock's own sector after that: adds **0.00–0.03**;
   * USD/EGP: adds **0.00–0.01**.
   About **two thirds of weekly variance is company-specific**, and OMIE has
   no dated news history to explain it.
3. **Rises and falls are different animals.**
   * Rises come on heavy volume: median **2.9× normal** for 5-session moves,
     2.1× for 20-session moves. 78% of 5-session rises are company-driven.
   * Falls come on normal or thin volume (1.1×, 0.8×) and are more often
     market or broad (40% of 20-session falls).
4. **One signal held up out of sample: the 20-day closing-high breakout,
   over 5 sessions.** **+0.98% net excess per trade** vs the period's base in
   2021–2026 (90% interval +0.53% to +1.40%, q = 0.024).
   * It holds in **85% of stocks** and in up and down markets.
   * It survives dropping entries on limit-sized days, and entering a
     session later.
   * It **did not repeat significantly in 2016–2020** (+0.30%, p = 0.41), so
     it is **provisional**: paper-trade it, don't trust it.
   * It is **a lottery ticket, not a high hit rate.** The median trade
     *loses* 0.82% and the hit rate is 44.5%. A few large winners carry the
     mean, and the worst tenth of trades lose ≥ 7.7%.
5. **The "warning signs" before falls are strength, not weakness.**
   * In the 5 sessions before a stock's own 20-session fall it was far more
     often in the top fifth for 60-day relative strength (**lift 1.78**),
     RSI > 70 (1.69) or within 5% of its 52-week high (1.68).
   * The same states have a slightly **positive** average outcome going
     forward. **They mark a volatile state, not a direction:** bigger moves
     both ways, a fat left tail. This is what a run-up-then-collapse
     ("pump") pattern looks like, and why stops matter in it.
6. **33 of 48 signal tests were rejected:** they flipped direction between
   periods. 13 more repeated without significance. The textbook ideas that
   **failed on these stocks:**
   * 12-month momentum;
   * 5-day losers bouncing;
   * volume surges as a buy signal;
   * volatility compression before a breakout;
   * illiquidity premium;
   * deep-drawdown "value".
7. **Nothing timed the market month to month.** On the EGX 30, none of these
   predicted next month's return in more than one period: the 200-day
   regime, a USD/EGP jump ≥ 3%, a T-bill rise or cut ≥ 1 point, inflation
   ≥ 20%, 12-month momentum, or last month's direction.
   * The trend rule's advantage (`RESULTS_TREND_RULE.md`) comes from
     **avoiding deep falls**, not from a better average month.
   * USD/EGP moves **with** the index in the same month (correlation +0.37):
     explanatory (EGP repricing), not predictive.

**Not yet supported:** any claim about the EGX 30 constituents, banks, or
sectors OMIE does not yet cover; any causal claim about company news (no
disclosure history before 2026-10-18); anything intraday.

## B. Historical movement catalogue

3,410 moves across 40 stocks: 2,079 at 5 sessions, 957 at 20, 374 at 60.
Full table (start, detection date, end, return, EGX 30 and broad returns,
beta, abnormal return, volume ratio, class, episode tags, documented actions
in the window): `egx_data/research/move_catalogue.csv`.

**Who carried 20-session moves**

| period | moves | market | broad | company | share that were rises |
|---|---|---|---|---|---|
| 2005–2015 | 315 | 21% | 29% | 37% | 55% |
| 2016–2020 | 252 | 14% | 17% | 60% | 74% |
| 2021–2026 | 390 | 1% | 17% | 74% | 71% |

**Documented events inside the window:** only 1–12% of moves have a dated
dividend, applied split or documented action in the window. **OMIE cannot yet
explain most moves from its own records.** This is the largest research gap
(§G).

**Largest moves, with the evidence status of each explanation**

The labels are the five evidence levels of the brief:
*confirmed* · *supported* · *possible* · *association* · *unknown*.

| stock | window | move | carried by | evidence |
|---|---|---|---|---|
| ZMID, EPCO, ISMA, NCCW, SNFC, IDRE, ADPC, MPCO, WKOL | Sep–Nov 2021 | −51% to −77% | broad / company | **supported (market-wide, small caps):** limit-down runs (−20% days) across nine covered small caps at once while the EGX 30 held. Press at the time named speculative small-cap positioning, the new 20% daily limits, and capital-gains-tax news ([Al Arabiya, 7 Sep 2021](https://www.alarabiya.net/aswaq/special-stories/2021/09/07/%D9%87%D8%B0%D9%87-%D8%A3%D8%B3%D8%A8%D8%A7%D8%A8-%D8%B9%D9%85%D9%84%D9%8A%D8%A7%D8%AA-%D8%A7%D9%84%D8%AA%D8%B5%D8%AD%D9%8A%D8%AD-%D8%A7%D9%84%D8%AD%D8%A7%D9%84%D9%8A%D8%A9-%D9%81%D9%8A-%D8%A7%D9%84%D8%A8%D9%88%D8%B1%D8%B5%D8%A9-%D8%A7%D9%84%D9%85%D8%B5%D8%B1%D9%8A%D8%A9); [Al Borsa News, 26 Oct 2021](https://www.alborsaanews.com/?p=1476955)). Not confirmed by any filing |
| ZMID (within the row above) | Oct–Nov 2021 | −77% | company | **possible contributing factor, beyond the broad sell-off:** EGX asked about its H1-2021 statements and the auditor's reservations (company reply, [21 Sep 2021](https://www.egx.com.eg/en/NewsDetails.aspx?NewsID=214979)); a state audit report followed on [16 Nov](https://www.egx.com.eg/en/NewsDetails.aspx?NewsID=217486). The two +14–18% days at the window's end coincide with a new EGP 3.29 bn contract ([22 Nov 2021](https://www.egx.com.eg/en/NewsDetails.aspx?NewsID=217678)) |
| GPIM (then EIUD) | Nov–Dec 2021 | −69% | company | **confirmed event:** the FRA **suspended trading** on [10 Nov 2021](https://www.egx.com.eg/en/NewsDetails.aspx?NewsID=216762) until the board sent a report. Trading resumed [21 Nov](https://www.egx.com.eg/en/NewsDetails.aspx?NewsID=217630), followed by five −20% days. The company later [denied undisclosed material events](https://www.egx.com.eg/en/NewsDetails.aspx?NewsID=218336) (12 Dec). This explains the near-zero volume: the stock was halted, not idle |
| SCFM, ASCM, NCCW, INFI, IFAP, GPIM, AFMC, MPCO | Feb–Mar 2020 | −45% to −65% | market | **confirmed episode:** the COVID crash. EGX 30 −26% to −36% over the same windows |
| SCFM, UEGC | Sep 2008 – Feb 2009 | −59% to −65% | market / mixed | **confirmed episode:** global financial crisis |
| SNFC, NCCW | May–Jun 2008 | +170% to +252% | company | **unknown:** runs of +20% days on modest volume (1.4–1.7×) during the 2008 small-cap boom |
| AFMC | Jul–Aug 2026 | +239% | company | **association only (company denies a reason):** repeated +20% limit days on 9.5× volume ([Amwal Al Ghad, 27 Jul 2026](https://en.amwalalghad.com/egx-closes-in-green-area-on-27-july/); [ManSa Markets](https://www.mansamarkets.com/egypt/afmc)). **The company itself stated it "has no information to justify this move in the stock price"** ([EGX, 12 Aug 2026](https://www.egx.com.eg/en/NewsDetails.aspx?NewsID=292885)), and it filed nothing else in the window except a board-decisions notice on 26 Jul; a peer mill reported FY profit down 5.65% ([Zawya](https://www.zawya.com/en/capital-markets/equities/middle-egypt-flour-mills-records-5.6-yoy-decline-in-fy202526-profits-402139)). Other mills (SCFM 2025, MILS 2026) show the same pattern: **an unexplained, repeating flour-mill rally** |
| AALR, LUTS, SCFM, INFI, IDRE, WKOL | 2020–2026 | +169% to +218% | company | **unknown:** heavy-volume (2.7–5.5×) limit-up runs, none with a dated record in OMIE |
| POUL | 2026-09-27 | −75% in one day | — | **confirmed corporate action, not a move:** a [stock-dividend release](https://www.egx.com.eg/en/NewsDetails.aspx?NewsID=294936) and a [trading suspension](https://www.egx.com.eg/en/NewsDetails.aspx?NewsID=294922) on 21 Sep 2026, then a merger-linked [capital increase](https://www.egx.com.eg/en/NewsDetails.aspx?NewsID=295042) on 23 Sep. The first session back (27 Sep) stepped −75.05%: a factor of 4.0, i.e. 3 bonus shares per share. **That ratio is implied by the price step only;** the release PDF states it. Correctly **quarantined** by the warehouse. Not yet recorded as an action, deliberately: a date-only entry would block the EODHD calendar from applying the factor later |

**Unresolved questions:**
* what drove the 2025–26 flour-mill run-ups (AFMC's company says it doesn't know);
* whether the 2008 and 2020 small-cap rallies had disclosures behind them;
* POUL's bonus ratio as filed.

**What the filings add.** For the three company-level falls checked, a dated
EGX filing sat inside or right before each move (an audit query, an FRA
suspension, a bonus issue). For the largest rally, the company denied any
reason. **Disclosure history is the single most valuable missing dataset**
(§G): with it, "unknown" becomes testable.

## C. Ranked drivers

The ranking is by **share of weekly return variance explained**, median
across the covered stocks (§A.2), and by **share of large moves carried**
(§B). It is explanatory, not predictive.

| rank | driver | evidence | kind | where weak |
|---|---|---|---|---|
| 1 | **Company-specific news and flows** (residual) | ~2/3 of weekly variance; 45–78% of large moves | unexplained residual. Cause unidentified | no dated disclosure history: cannot be split into earnings, actions, ownership, speculation |
| 2 | **Broad small-cap factor** (other covered stocks, equal-weight) | +0.11 to +0.17 R² beyond the EGX 30; 17–29% of 20-session moves | association, contemporaneous | the factor is built from these 40 stocks. An official EGX 70/100 equal-weight series would be the proper benchmark (§G) |
| 3 | **EGX 30 (large-cap market)** | R² 0.07–0.37: highest 2011–2015 (political crises), lowest 2021–2026; carried the 2008 and 2020 crashes | association; explains crashes | large-cap index, poor benchmark for small caps since 2021 |
| 4 | **Market-wide shocks** (2008, 2011, 2020, Oct 2021) | carried most of the deepest falls | confirmed episodes | each is one episode: rare and not predictable from this data |
| 5 | **USD/EGP** | +0.00 to +0.01 R² for stocks weekly; +0.37 same-month correlation with the EGX 30; devaluations → EGX 30 up in EGP over [0,+5] in 5 of 5 (earlier study) | explanatory (EGP repricing), **not predictive** monthly | daily FX from 2016 only |
| 6 | **Sector** (beyond the broad factor) | +0.00 to +0.03 R² | weak | only food (24) and real estate/construction (6 each) have enough peers |
| 7 | **Rates, inflation** (T-bill, CPI) | no predictive power for next month in any period | not supported | IMF monthly, publication dates not held (lagged 1–2 months) |

## D. Pre-movement signals, ranked

All 48 tests are in `market_drivers.json` with firings, months, stocks, hit
rate vs base, median, worst decile, and up- and down-market splits.

| rank | signal (trigger, data to that day's close) | horizon | 2021–2026 test: net excess vs base, 90% CI | 2016–2020 | breadth | verdict |
|---|---|---|---|---|---|---|
| 1 | **20-day breakout:** close above every close of the previous 20 sessions | 5 | **+0.98%** [+0.53, +1.40], q 0.024, n 2,275 | +0.30% (p 0.41) | 85% | **provisional, significant in test**: robust to limit days and late entry |
| 2 | RSI(14) > 70 | 5 | +0.80% [+0.32, +1.25], q 0.13 | +0.05% | 72% | provisional |
| 3 | within 5% of 250-session high | 5 | +0.52% [+0.08, +0.94], q 0.70 | +0.43% | 65% | provisional |
| 4 | ≥ 80% of sector peers above their 50-day average | 5 | +0.42% [−0.03, +0.86] | +0.43% | 72% | provisional |
| 5 | 20-day breakout | 20 | +0.92% [−0.57, +2.32] | +0.86% | 57% | provisional |
| 6 | 20-day breakdown (new 20-day low) | 5 | −0.55% [−1.25, +0.10] | −0.21% | 70% | provisional (weakness follows weakness) |
| — | RSI < 30, 12-1 momentum, 5-day reversal, 60-day relative strength bottom, volume surge ×3, volatility compression, illiquidity, deep drawdown, sector breadth ≤ 20%, and every 60-session version except breakout and RS-top | | | | | **rejected** (direction flipped) |

**Lead times.**
* The breakout is a same-day trigger with entry at the next close.
* The pre-move lifts (§A.5) look back 5 sessions.
* Across 20-session own moves, no signal fired before more than **47%** of
  them. The best "warnings" fired before 31–47% of falls, against 19–30% of
  random windows.
* **Missed moves are the majority for every signal.**

**Pattern in what fails:** every signal that bets on *reversal* (oversold,
losers, deep drawdown) was rejected. Signals that bet on *continuation*
(breakout, overbought, near-high, sector breadth) all kept their direction.
**On these EGX small caps, short-horizon strength persists and weakness does
not reliably bounce.** This matches the index-level finding in
`PATTERNS_FIRST_LOOK.md` ("it's due to bounce" is false).

## E. Strategy validation

| decision | signals | why |
|---|---|---|
| **Paper-trade now** | 20-day breakout, 5-session hold, market-excess scoring | the only result significant in the untouched period after correction for 48 tests; robust to execution checks. Its 2016–2020 null means the live record must confirm it before any money follows |
| **Needs more observations** | RSI > 70 (5), near 52-week high (5), sector breadth ≥ 80% (5), breakout (20) | right direction in both later periods, not significant. More stocks (backfill) and more live sessions will settle them |
| **Use as a risk flag, not an entry** | top-fifth 60-day strength, RSI > 70, near-high | precede company-specific *falls* 1.7× more often than chance, while averaging slightly positive: a reason for a stop, not for a trade |
| **Reject** | the 33 rejected tests | flipped direction between periods |

**No profitability is claimed.** Even the breakout's test-period mean is a
historical average of a right-skewed distribution. A month or two of losing
trades is the expected experience of holding it.

## F. Feature parity with Jake's pack

Audited 2026-10-29 from the code, not the README.

**Which pack this is.**
* Upstream [`Jakeschincariol/day-trader-skill`](https://github.com/Jakeschincariol/day-trader-skill)
  is MIT, one commit `3d0f4ef`, 11 skills.
* The copy installed in `~/.claude/skills` is **v1**, a different repo
  (`trader-skill`, `5189e79`): copycat, screener, rebalance and tax, with no
  scanner, entry, exit or Time Machine.
* `docs/design/egx-trader.md` benchmarked v2, and its ⚪ build states are
  out of date (the scanner is built).

| Jake capability (verified in code) | OMIE today | state |
|---|---|---|
| daily scanner: breakout, bull flag, MA20 reclaim, RSI < 30, bounce; price and volume floors; no record | `trader.signals`/`scan`: breakout/breakdown, RSI 30/70, each with hit rate, base rate, BH q | **exists, stronger**; missing bull flag, MA20 reclaim, a liquidity floor |
| opening-range breakout, entry timer | none | **blocked**: no intraday stock bars |
| exit planner: %, ATR, R targets, flat-by time | `engine.plan_for` (two-sigma-week stop, 2R) + owner's own stop/target in `omie_check` | partial; ATR needs highs and lows (held only since 2026-10-08) |
| **Time Machine:** 10,000 i.i.d. resamples of 5-minute bars, stop-first, no costs, not conditioned on the setup | none | **missing.** Jake's version ignores volatility clustering and costs and should not be copied as is (see §J item 3) |
| history replay of the plan, R per trade | `engine.evaluate` scores the close at H, **not the plan's stop/target** | **missing**: OMIE's evidence does not test its own plans |
| risk: stop required, max loss, daily loss limit, trades/day, min R:R, entry window, duplicates, stale price | `check.check_trade`: stop, 1% risk, 20% cap, cash incl. fees, cost vs gain, regime, T+0 tier, evidence | partial; missing daily loss limit, trades/day, min R:R, duplicates, stale-price guard, owner-set limits, **EGX price-limit/tick checks** (promised in the design doc, absent) |
| budget: whole shares under max loss, cap, cash buffer | `sizing.size_position` | exists; fees not inside the sizing |
| broker tickets (never calls a broker) | paper plans/journal in `apps/web`; `omie_check` | broker **blocked** (no EGX retail API); paper exists |
| alerts: above/below/stop/% rules, ring once | Eye's unusual-volume section only | **missing** (end-of-day version possible) |
| news: Yahoo RSS + SEC 8-K | `packages/news` (EGX disclosure feed, bilingual) + Eye action watch | exists, EGX-native |
| analyst: XBRL quarters, YoY, TTM, margins | `filings.statements` (PDF tables) | partial; no period-over-period layer; no XBRL on EGX |
| Pelosi (Congress trades) | `news.reader` `insider_trade` type | reader exists; **tracker missing** |
| copycat 13F, US tax lots/wash sale, rebalance (v1) | — | 13F and tax **not applicable** on EGX (no 13F; stamp duty replaces capital-gains tax); rebalance low value |

**OMIE has, Jake does not:**
* BH-corrected evidence and base rates;
* the hash-chained prediction journal that overrules the backtest;
* the EGX 30 trend-regime record;
* EGX's full fee schedule;
* corporate-action quarantine;
* T+0 tier rules;
* breadth and investor flows;
* the ESTHMR input ban;
* this study's month-clustered tests.

**Where an LLM would help:** Arabic disclosure reading and event typing,
linking disclosures to moves in the catalogue, the "why it matters" line.
**None of the core calculations needs one.**

## G. Data and research gaps

| gap | effect on these conclusions | solvable with existing sources? | priority |
|---|---|---|---|
| **185 of 225 equities without history; 29 of 31 EGX 30 members missing** | nothing here generalises to large caps, banks, or most sectors | yes: the nightly backfill (~22/night, EGX tolerance), roughly 2–3 weeks | **1** |
| **No dated disclosure history before 2026-10-18** | most moves stay "unknown"; no event-driven signal (earnings, buybacks, insider buying) can be tested | partly: the EGX disclosure feed (`news-search`) may page backwards. Test with one request, inside ADR 0046's budget | **2** |
| **No small-cap benchmark** (EGX 70 / EGX 100 EWI history) | the "broad" factor is built from OMIE's own 40 stocks | yes, if EGX's index-history endpoint serves those indices as it serves CASE30 (one request each) | **3** |
| **EGX 30 closes missing 2026-09-21 → 10-07** | windows across it are longer than they look | yes: the same index-history endpoint | 4 |
| **Unrecorded corporate actions** (POUL 2026-09-27 and older POUL steps; ZMID's factor 3.79; GPIM's 10×) | quarantined, so excluded rather than wrong, but each costs history | partly: EODHD calendar (needs the owner's key in Keychain), EGX bulletins for new ones | 4 |
| **Macro publication dates not held** (IMF/World Bank knowledge date = ingestion) | rate and CPI tests had to assume 1–2 months of lag | partly: CBE MPC dates are public and few; record them by hand once | 5 |
| **No OHLC before 2026-10-08, no intraday stock bars** | no ATR stops, gap or opening-range tests; stops can only be judged on closes | no free permitted source; OHLC accrues daily from market-watch | wait |
| **Investor flows by nationality only since 2026-10-08** | flows untested as a driver | accrues daily; testable in ~6–12 months | wait |
| **Fundamentals:** extracted facts 0, Mubasher aggregates for 3 companies | no earnings-surprise or valuation tests | text-native filings (D7) | later |

## H. Platform and engineering

* **Engine.** Deterministic and well tested:
  * 1,688 tests passing and mypy strict clean on 164 files (2026-10-30);
  * daily capture verified unattended;
  * corporate-action pipeline with quarantine;
  * prediction journal hash-chained;
  * licence gate.
* **Technical debt.**
  * `trader.engine.evaluate` and this study use two different evidence
    definitions: per-stock raw hit rate vs pooled market-excess mean. The
    scanner's per-stock rule needs ≥ 30 firings on one stock, which almost no
    small cap reaches. **Pooled evidence (§J item 2) is how the breakout
    result could ever reach the scanner.**
  * ~75 probe scripts and `egx.cookies` still sit in the repository root
    (ignored by git, not moved).
  * `docs/design/egx-trader.md` build states are stale.
* **Missing functionality.** Plan-level replay, a daily Time Machine,
  end-of-day alerts, the insider tracker, the analyst layer, and the risk-check
  items in §F.
* **API, website, deployment.** Local owner-only web app; no public mode, no
  cloud. Public display is blocked on EGX permission (ROADMAP D1/D2) and on
  legal advice for signals (D14).
* **Reproducibility.** Every result here is reproduced by one command from
  the private warehouse. The warehouse itself is not versioned: a backfill
  changes the inputs, so the JSON records its run date and coverage.

## I. Blockers and decisions

| kind | blocker | consequence | next action |
|---|---|---|---|
| 1. data | 185 equities without history | conclusions limited to 40 small and mid caps | none needed: the nightly Eye fills it; rerun this study when coverage passes ~150 |
| 1. data | no disclosure history | causes of moves unknown | one honest request to see whether `news-search` pages back in time (owner OK under ADR 0046's daily budget) |
| 2. access/licence | EGX daily tolerance ~25 requests | backfill takes weeks, not hours | accept. **No bypass**, as decided |
| 2. access/licence | EGX data may not be redistributed (ADR 0026/0046) | this report stays private; no public page | D1/D2 permission from EGX |
| 3. technical | journal scores raw direction at 20 sessions only | the breakout finding (5-session, market-excess) is not being forward-tested yet | §J item 1 |
| 4. research | breakout null in 2016–2020 | may be a 2021–2026 regime effect | let the journal decide: ≥ 30 live scored trades |
| 5. legal | publishing buy/sell signals in Egypt is regulated | owner-only use | D14: legal advice before any public signal |
| 6. credentials | EODHD key not in the Keychain | EODHD split calendar does not run unattended | **owner:** one Keychain command (given earlier) |
| 7. owner decision | whether to paper-trade the breakout rule (no money) | — | default: yes, paper only; the journal records it |

## J. Prioritised roadmap

**Do now**
1. **Forward-test the breakout as found.** Add a journal family
   `signal:breakout_20d|h5|excess`: 5-session hold, entry at the next close,
   scored against the EGX 30, net of the 0.31% cost. Small change, no new
   data. It turns the one surviving result into a live record that governs
   it (ADR 0049).
2. **Pooled evidence for setups.** Score a setup across all covered stocks,
   with month-clustered intervals, beside the per-stock record. Without it,
   no small-cap setup can ever reach 30 firings on one stock.
3. **Plan-level replay** (Jake's history replay, done honestly). Score each
   past firing by its own stop, target and horizon on closes, net of fees,
   beside the base rate. This is the prerequisite for any Time Machine.

**Do in parallel**
4. Let the backfill finish, then **rerun this study** (one command). The EGX 30
   members are the missing half of the market.
5. One request each:
   * the EGX 70/100 index history (proper small-cap benchmark);
   * the 2026-09-21 → 10-07 EGX 30 gap;
   * whether the disclosure feed pages backward.
6. Record POUL's 2026-09-27 action once its ratio is confirmed (or let the
   EODHD calendar find it when the key is in the Keychain).
7. Risk-check additions: EGX price-limit/tick checks, daily loss limit,
   minimum R:R, duplicate guard, stale-price guard.

**Wait for evidence or data**
8. **Daily Time Machine:** a stationary block bootstrap of daily returns
   (keeps volatility clustering, which Jake's i.i.d. draw loses), quarantine
   respected, fees in. Only after plan-level replay exists, and only shown
   once its odds are calibrated against the replay.
9. Flow-based and event-driven signals: once flows and disclosures have
   history.
10. LLM layer for Arabic disclosure typing and move-to-disclosure linking:
    once disclosure history exists to benchmark it against.

**Do not build yet**
* Intraday entry and opening-range tools (no data).
* Any public signal page (legal, EGX permission).
* 13F, tax-lot or rebalance clones (not applicable or low value).
* More indicator setups before pooled evidence exists. Each one enlarges the
  multiple-testing family and makes real effects harder to see.

## K. Reproducibility

```bash
.venv/bin/python tools/market_drivers.py                   # ~2 min; writes egx_data/research/
.venv/bin/python -m pytest -q packages/trader/tests/test_discovery.py
.venv/bin/python -m pytest -q && .venv/bin/mypy            # full gate
```

* **Inputs (private):**
  * `egx_data/gold/adjusted_prices`;
  * `gold/corporate_action_quarantine`;
  * `silver/index_daily` + `raw/daily/*/index-data.json` (EGX 30);
  * `silver/securities`, `silver/corporate_actions`,
    `reference/documented_corporate_actions.csv`;
  * `omie_egx.duckdb` `macro_observations` (EGP_PER_USD, EGY_TBILL_YIELD,
    EGY_CPI_ALL_IX).
* **Fixed parameters:**
  * `tools/market_drivers.py`: `PERIODS`, `HORIZONS`, `TRADE_VALUE`,
    `MIN_FIRINGS`, `LEAD`, the signal definitions in `_signals`;
  * `trader.discovery`: `HORIZON_THRESHOLDS`, `SIGMA_MULTIPLE`, the
    attribution shares;
  * bootstrap seed 20261029, 2,000 draws.
* **New files:**
  * `packages/trader/src/trader/discovery.py`;
  * `packages/trader/tests/test_discovery.py` (17 tests);
  * `tools/market_drivers.py`;
  * this report.
* **Defects found and fixed during the run:**
  * a stock with zero trailing volatility (a frozen price) divided by zero;
  * RSI never fired, because NaNs before a stock's first trade poisoned
    Wilder smoothing;
  * a quarantined session on a day the index has no close was dropped with
    it, making POUL's 2026 split look like a −77% crash. It now blocks the
    next grid session (regression test added).
* **Unverified:**
  * the cause of every move labelled unknown or association;
  * POUL's 2026 action ratio (implied 4.0, not read from the filing);
  * whether the breakout effect predates 2021 in stocks not yet backfilled.
* **Filing lookups (2026-10-30):** ESTHMR's filing index (read-only, for the
  owner's research; never an input to a signal, ADR 0048 §5) was used for
  POUL, AFMC, ZMID and GPIM. Each claim links the EGX filing itself. The first
  attempt timed out; the retry answered.
