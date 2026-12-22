# OMIE 2027: the plan to make money on the Egyptian Exchange

**Written 2026-11-07 for the owner and for the next Claude session that
continues the build.** Every number here was measured on OMIE's own data or
checked against a primary source during the 2026-10/11 work; the files are
named so the next session can verify rather than trust. This replaces the
ordering in [`ROADMAP.md`](../ROADMAP.md); the ADRs it cites still govern.

## 0. The one question

**Does OMIE's strategy beat Egyptian T-bills, after all costs, in EGP and in
dollars, on a record written before the outcome?** Nothing else is "making
money" in Egypt. Everything in this plan either moves that number or
protects it.

## 1. The honest starting point

Measured on OMIE's EGX 30 closes (1998–2026), the CBE/IMF T-bill series and
EGX's own forms (`tools/`, 2026-11-07):

| fact | number | consequence |
|---|---|---|
| The cash hurdle | CBE deposit rate **20%** (hike of 29 Oct 2026); 3-month T-bills **27.7%** (Aug 2025, last held) | a stock must return more than a quarter a year, after costs, to be worth owning |
| EGX 30 price index vs T-bills, 12-month windows since 2008 | the index beat T-bills in **41%** of 4,270 windows; median +9.0% vs 13.2%; worst window −69% | buy-and-hold equities lost to cash most of the time; **cash is the default, equities the exception** |
| the same since 2021 | index +30% a year vs T-bills 21% | equities won in the devaluation era, as a hedge against the pound |
| the pound | EGP 8.9 → 52.3 per dollar, 2016–2026: **−19% a year** | an EGP return is not a return until it is measured in dollars too |
| dividends | EGX average yield ~4.6% (Jun 2026); the value list 3–15% | a large part of a value stock's return arrives as cash; the price index above excludes it |
| round-trip cost of a typical EGX stock | ~**1.2%** (broker + fees + spread) | any signal must clear it; none of 48 price signals did (`RESULTS_MARKET_DRIVERS_2026.md`) |
| what holds in Egypt, 1997–2025 (JKP) | fundamentals: earnings yield, quality, profitability growth; price-only factors weak | the edge, if any, is in **fundamentals and events**, not charts |
| the live paper portfolio (value top 10, monthly) | started 2026-11-06; 3 of 10 picks already carry warnings found after formation | the screen is a first draft; v2 is already specified below |
| data OMIE holds | prices for 47 of ~225 stocks; disclosures since 2026-10-18; results forms 2024Q3→; 12 of 23 statements readable | **data is the binding constraint**, and most of it is now unlocked by a $19.99 trial and nightly jobs |

## 2. The thesis: where money can be made, in order of evidence

1. **Value with quality, held months, switched to cash by rule.** Cheap on
   *filed* earnings (not EGX's P/E, which mixes years: LCSW 3.1 vs 7.9
   filed), low debt, profit not a one-off, dividend paid, liquid. Evidence:
   the strongest Egypt factor result; the paper portfolio measures it live.
2. **Dividends, deliberately.** Egyptian studies found ex-day drops of about
   half the dividend (2006–2010, pre-tax); the November list yields 3–15%.
   Untested since the 10% tax; the paper portfolio records every dividend
   and the test is cheap.
3. **Events, pre-registered.** Corporate actions (ex-dates, splits, rights
   issues) move prices mechanically and OMIE now catches 5 of 5; disclosure
   themes across companies (nine gas-supply releases on 3 Nov, five stocks
   +7–20% two days later) are a hypothesis worth a study; the IMF-driven
   state IPO programme (up to four listings by summer 2027, 30 in the
   pipeline) is a scheduled event stream.
4. **Avoiding losses is the cheapest alpha.** Value traps (MASR, RTVC),
   stale-earnings ranks, a crash regime (OMIE's trend rule; ESTHMR's model
   now scored live), devaluation (dollar reporting). Each is a rule OMIE
   already has or can score.
5. **Execution without slippage.** EFG Hermes' Younit API (Apache-2.0 SDK,
   read-only by default, per-order caps) makes limit orders and position
   reads automatable for the first time on EGX. It removes a cost, it does
   not create an edge.

**Not a thesis:** chart patterns, intraday, whale-order chasing, AI price
forecasting, copying a bot. Each was tested or reviewed and rejected
(`docs/design/egx-intelligence-agent.md`, `RESULTS_MARKET_DRIVERS_2026.md`).

## 3. Non-negotiables (they are why the record can be believed)

* Every prediction, call and portfolio is written **before** the outcome and
  scored by code (ADR 0049); rules are frozen by hash; a rule change is a new
  version, never an edit.
* Every signal is **pre-registered**, tested after costs, corrected for
  multiple testing, and held to an untouched period (Atlas protocol).
* AI researches and explains; **code computes and validates**; the live
  record judges (ADR 0050, 0052).
* No scraping, no bypassed access control, no bulk copying of ESTHMR
  (ADR 0046, 0053); a fact used in a scored call is checked at its primary
  source.
* OMIE never places an order without the owner's yes; advice is for the
  owner alone (FRA licence otherwise).

## 4. The plan, with gates

### Phase 0 — unlock the data (now → mid-December 2026)

| task | how | done when |
|---|---|---|
| **Full price history** | EODHD one-month trial ($19.99), `tools/eodhd_trial.py` against EGX's own 47 series; subscribe ($199/yr) only if it passes the fixed thresholds | ≥ 200 stocks with daily closes back to 2015, dividends and splits included |
| **Disclosure archive** | extend `warehouse.results_history` to EGX news-search sections 3, 4, 5, 7 (general, corporate actions, assemblies, insider/treasury), 8 requests a night. 2026-12-05: 4 held 2010–2026; 7 (insider) and 3 (FRA releases: tender offers) downloading, 20 requests on Fridays and Saturdays | 2015 → now held; share counts rebuilt backward from today's through every action |
| **Filed earnings for everyone** | `trader.filed_earnings` (done) + results archive to 2010 (running) | TTM profit for ≥ 150 companies, currency-converted |
| **Statements: book value, debt, cash** | AI reads each PDF (Arabic too); a figure is kept only if the balance sheet adds up and net profit matches the EGX form; liquid stocks first | ≥ 60 companies × 5 years |
| **Daily intelligence** | `/omie-acquire` every evening (ESTHMR, half the allowance); `what_moved` is perishable | a dated event store with yields per call; ESTHMR's crash readings scored live |
| **Younit, read-only** | owner opens an EFG Hermes ONE account and asks EFG about fees, paper trading, data terms; OMIE connects the official MCP in read-only mode | positions and quotes visible in the agent; no write tools enabled |
| **Value screen v2, pre-registered** | rank on filed TTM earnings; exclude: TTM loss, profit > 3× usual, debt/equity > sector median × 2 (when statements exist), no dividend in 2 years (optional), illiquid; sector-relative tie-break | the rule text and hash written **before** any backtest |

### Phase 1 — prove or kill the strategy (January → March 2027)

| test | pre-registered question | pass |
|---|---|---|
| **Batch 2, long-only value** | monthly top-10 by filed earnings yield (v2 rules), equal weight, broker costs, dividends in, 2015→2026, vs T-bills and EGX 30, in EGP and USD | excess over T-bills after costs > 0 with a bootstrap 90% interval above zero, in at least 2 of 3 sub-periods (2015–18, 2019–22, 2023–26), and not driven by one stock |
| **Regime overlay** | the owner's switch rule (index vs its average) applied to the value portfolio: in cash when off | improves the worst 12-month window without losing more than a third of the excess |
| **Dividend ex-day** | price drop vs dividend, all cash dividends held, after tax | an anomaly only if it survives costs and a holdout. **Done 2026-12-06 (S22): FAIL**, price drops 69% of the dividend, +0.98% before costs, −1.04% after (`s22_dividend_exday_results_2026-12-06.md`) |
| **Disclosure themes** | ≥ 3 companies filing the same topic within 2 sessions → 5- and 20-session excess returns | pre-registered; needs ~6 months of events |
| **Quality and debt** | add Piotroski-style and leverage screens once statements exist | each as a separate pre-registered test, FDR-controlled |

If Batch 2 fails: the project's main purpose is unproven on EGX; the plan
drops to "cash by default, research continues", and the owner is told so.

### Phase 2 — a record worth money (April → June 2027)

* Paper portfolio **v2** runs beside v1; the advisor's journal reaches ≥ 60
  scored calls; the agent's explanations keep their scorecard.
* Younit **paper or capped-limit** execution of v2's monthly rebalance
  (limit orders only, per-order cap ≤ EGP 1,000 until proven), every order
  approved by the owner.
* Monthly review: excess over T-bills in EGP and USD, drawdown, hit rate,
  costs paid, dividends received, flags that fired.

**Gate to real money:** six monthly periods with positive excess over
T-bills after costs *or* a passed Batch 2 and a live record consistent with
it; the crash regime off; the owner's written yes.

### Phase 3 — real money, by rule (July → December 2027)

* Start small (a tenth of the intended capital), scale a step each quarter
  the record stays positive, never on a good month.
* **Kill criteria, fixed now:** a drawdown of 20% from the peak; three
  consecutive monthly periods under T-bills; a rule broken; a data source
  lost. Any one pauses trading and reopens the research question.

### In parallel, all year

* The research agent (`/omie-agent`) explains every big move nightly from
  OMIE's data plus the ESTHMR events; the "none" share (72% today) is the
  coverage metric to drive down with licensed sources only.
* The daily Time Machine (block bootstrap, costs in) for sizing and stops,
  once prices cover the market.
* The claims register scores every outside model OMIE is shown (ESTHMR's
  crash model first).

## 5. The scoreboard (one page, every month)

1. Paper/live portfolio: excess over T-bills after costs, EGP and USD; max drawdown.
2. Journal: each family's live verdict (learning / live edge / no edge / contradicted), Brier skill.
3. Coverage: % of big moves with direct evidence; filings captured vs filed.
4. Data: stocks with full prices; companies with TTM earnings; statements read.
5. Spend: EODHD, EGID, Younit, Claude; useful events per ESTHMR call.

## 6. Budget (known today)

EODHD prices $19.99 trial then $199/yr; EODHD fundamentals $599.90/yr only
if the sample beats the AI-read statements on cost per correct company-year;
EGID/Capital IQ/LSEG quotes unknown (request sent only on the owner's yes);
Younit fees unknown (ask EFG); the Claude subscription runs the agents.

## 7. Open owner decisions (nothing below starts without them)

1. Store the EODHD key in the Keychain (`EODHD_API_KEY`) and run the trial.
2. Open an EFG Hermes ONE account; email hermescontactcenter@efg-hermes.com
   about Younit fees, paper trading, data terms, API key.
3. Send the EGID inquiry and the ESTHMR data-licence request (drafts in
   `docs/outreach/`, `docs/research/financial-data/vendors.md`).
4. Decide the nightly schedule for `/omie-acquire` (needs a Claude session).
5. Approve the v2 screen rules before Batch 2 runs.

## 8. Handoff to the next session

Read, in order: this file; `ROADMAP.md` §Direction changes; ADRs 0046,
0048–0053; `docs/research/paper_portfolio_rules.md`;
`docs/research/esthmr_audit_2026-11.md`; `docs/design/egx-intelligence-agent.md`;
`docs/research/atlas/protocol.md`. Then `tools/omie_paper.py --assess`,
`tools/omie_acquire.py report`, `tools/omie_advise.py record`.

Commands that exist: `/omie-brief`, `/omie-value`, `/omie-scan`,
`/omie-check`, `/omie-advisor`, `/omie-agent`, `/omie-acquire`. Tests:
`.venv/bin/python -m pytest -q` (1,816 pass); types: `.venv/bin/python -m mypy`.

First ten tasks, in order: (1) run the EODHD trial when the key is in;
(2) extend the results-history backfill to sections 3/4/5/7; (3) write the
v2 screen rules and hash them; (4) wire `/omie-acquire` into a nightly
routine; (5) the AI statement reader with identity checks on 20 liquid
stocks; (6) rebuild share counts backward from corporate actions;
(7) pre-register Batch 2; (8) Younit read-only MCP in the agent; (9) the
dividend ex-day test; (10) the nightly movers section in the brief.

Rules the next session must keep: never edit a ledger or a frozen rule;
never scrape; never let a model supply a figure; say "unproven" until the
record says otherwise; report failures with their output.

## 9. Verified against the code, 2026-11-07 (owner: "this is the plan we are following from now on")

The first session under this plan checked its claims before building on them.
Three findings change it.

1. **Filed earnings missed a sixth of the market.** `trader.filed_earnings`
   kept only forms starting 1 January: 41 of 255 filers never file one (42
   close their year in June: EAST, EGAL, EGCH, MPCI, NIPH and 29 more liquid
   stocks). It also mixed group and parent figures, used 30 forms dated before
   their own period ends (CCAP's "nine months to Sep 2026", announced in March,
   turned +19.7bn into −15.1bn) and ignored restatements (LCSW H1 2025: 148m
   filed, 190m restated). **Fixed:** fiscal years read from each company's
   own forms, one basis, the latest comparative first, unit slips refused,
   point in time (`as_of`), dollars at the rate on that day. Twelve-month
   profit now for 242 companies (219 fresh), was 204. LCSW 313.9m, EAST
   10.4bn, ORAS 11.7bn on the group basis.
2. **Batch 2 was already pre-registered** on 2026-10-30
   (`docs/research/atlas/batch2_fundamentals_prereg.md`: nine JKP factors,
   `ni_me` top-10 among them). That file governs. The Phase 1 table above
   differs (periods, benchmark, pass rule) and is reconciled only by a dated
   addendum written before any Batch 2 outcome is seen, never by editing.
3. **The Phase 1 pass rule above cannot be passed by a good strategy.**
   Monthly EGX 30 excess over T-bills since 2008 has a standard deviation of
   8.4%. A 90% interval above zero over a four-year sub-period needs about
   2.0% a month (27% a year) over cash. A strategy truly earning 6% a year
   over T-bills passes one sub-period 11% of the time and "2 of 3" about 3%.
   **Replacement for the addendum:** significance is judged on excess over
   the equal-weighted eligible universe (market risk cancels; at ~3.5%
   tracking error, a true 0.8% a month is found 86% of the time over 142
   months), as the 2026-10-30 file already does; excess over T-bills, in EGP
   and USD, is reported as an estimate with its interval and the probability
   of beating cash over 12 months. The real-money gate (§4) uses the
   estimate, the factor test and the live record together.

### The work, ranked (return impact, evidence, data today, effort, cost/risk)

| # | task | why now | blocked by |
|---|---|---|---|
| 1 | **Value screen v2** (rules frozen 2026-11-08, hash `8d30a07d…`, `docs/research/paper_portfolio_v2_rules.md`; **approved by the owner 2026-11-08, first formation December 2026**): rank on filed TTM earnings yield (now fixed); v1's flags with fixed windows; liquidity as Batch 2's (60-session median ≥ EGP 1m, ≥ 80% sessions traded); text + hash before any test; a paper ledger beside v1 from the first month after approval | changes what is bought; every month of delay is a month of live record lost | owner approval (§7.5) before it starts |
| 2 | **Batch 2 addendum** (written 2026-11-08, `docs/research/atlas/batch2_addendum_2026-11-08.md`): v2 as the registered variant of `ni_me` top-10, the corrected pass rule, periods fitted to data held (results archive from 2010) | must precede any data touch | — |
| 3 | **Monthly scoreboard** (§5) in USD and EGP (built 2026-11-08: `tools/omie_scoreboard.py`, nightly `egx_data/scoreboard/latest.md`, a final page per month), ready for the 30 November review | the first month-end is in three weeks | — |
| 4 | EODHD trial | prices for the whole market | key in Keychain (§7.1) |
| 5 | Disclosure archive (built 2026-11-08: `warehouse.results_history.backfill_disclosures`; sections named from EGX's rows, corporate actions first; takes over the results archive's 8 a night when that completes, no extra EGX load) | dividends, actions, share counts back to 2015 | — |
| 6 | Batch 2 backtester sharing `trader.paper`'s formation and rebalance code | answers the one question | 4, 5 |
| 7+ | statements reader, share counts, Younit read-only, dividend test, movers in the brief | as §8 | as §8 |

Not done in this session: the library delta (FinRL, skfolio/Riskfolio,
linearmodels, Arabic NLP) and the pipeline/data audits. The verifier run
stopped on the account's spend limit before reporting. The 2026-10-30
survey (`docs/research/atlas/survey_open_source.md`) still stands: arch
adopted, Qlib design-only, vectorbt rejected (Commons Clause), TA-Lib as
oracle only.

### Done on 2026-11-08 (second session day)

* v2 approved and recorded; first formation December 2026.
* Monthly scoreboard nightly (`tools/omie_scoreboard.py`).
* Batch 3 pre-registered (earnings drift; yield-gap cash switch); ideas in
  `docs/research/atlas/ideas_2026-11-08.md`.
* Disclosure archive built (row 5).
* **The T-bill benchmark was the deposit rate** after the IMF series ended
  (Aug 2025): 20% against a 25.0% 3-month auction yield. Now the weekly
  auctions (`egx_data/reference/tbill_91d.csv`, updated by hand from CBE's
  results; the scoreboard flags it when stale). No ledger mark was affected.
* The dossier now gives code-computed scenarios (OMIE's calibrated 80% range
  and fall probability), costs and liquidity for a slot, and the v2 reading;
  the advisor and agent skills write every call as the 11-part evidence card.
* Trap flags ignore forms dated before their own period ends (ISMQ).
* **EODHD free-tier trial run (owner's key, 2026-11-08): FAIL, 9 of 18 series
  pass** the thresholds fixed in advance (report
  `egx_data/research/eodhd_trial_2026-11-08.md`). Diagnosed causes, not excuses:
  five stocks lack the Sunday sessions of 16 Nov 2025 – 18 Jan 2026; EODHD's
  "close" around corporate actions is not the traded price (POUL ×3.7 with
  "adjusted_close" equal to the traded price; LUTS Jul–Aug 2026); penny stocks
  rounded to two decimals (KRDI, LUTS); AIFI and AIHC not covered; one bad day
  (2025-11-24); EGX 30 closes agree but 13 extra sessions. Under the protocol
  EODHD cannot be adopted as is. A paid month is the owner's call; any "EODHD
  with repairs" use needs its own thresholds written before more data is seen.

* Found on the way: **POUL has an unrecorded corporate action**, adjusted price
  38.20 → 9.53 on 2026-09-27 after three untraded sessions; OMIE's quarantine
  caught it, so no screen or ledger used the false fall. Cause: a five-company
  merger into Cairo Poultry, capital EGP 479.0m → 1,789,351,397 shares at EGP 1
  (Sigma Capital 2026-09-23, via ad-hoc-news); EODHD files it as a 3.688 split.
  Market value barely moved (≈18.3bn → ≈17.1bn), which suggests holders got the
  new shares (≈ −7%, not −75%), but the swap ratio is not in any source read:
  stays quarantined until the EGX merger circular gives the factor for
  `reference/documented_corporate_actions.csv`. The key is now in the Keychain
  (owner, 2026-11-08); the nightly jobs use it within the free limit.

**Next without an owner decision:** the Batch 2 engine (a panel-based core
shared by the live v2 screen and the backtest; runs only when prices and the
2010 archive are in). **Waiting on the owner:** EODHD key (§7.1), EFG Hermes
ONE account (§7.2), licence emails (§7.3), the nightly analyst's schedule and
budget (§7.4).

## 10. Scope narrowed, and the first pilots on held data (2026-11-14)

**Owner decision (2026-11-14):** ESTHMR is better than OMIE at data breadth and
presentation and is used for reading and research. OMIE keeps only what ESTHMR
cannot do: a point-in-time archive (what was known on each date), the Time
Machine (rules tested on history after costs), the prediction journal (every
call scored against T-bills) and the paper portfolios. New data collection is
built only where no licensed source covers it. ESTHMR still never feeds a
scored prediction and never yields a trade instruction (its own terms; ADR 0053).

**Pilots on held data** (`docs/research/atlas/old_data_review_results_2026-11-14.md`):
earnings drift killed (holdout negative); four macro cash switches fail as
registered; **T-bills beat the EGX 30 in 2011–2018 and 2019–2025, in EGP and USD**.
Alive: B2-V (needs whole-market prices), quality (balance sheets), tender offers
and insider buying (disclosure archive). Forward-only, journal-scored: the trend
drawdown guard and the real-rate switch.

**The four agents (ADR 0052):** stocks advisor (built), news/intelligence (built),
trading skills (built), Time Machine (engines 002–004 built; next: bootstrap
outcome ranges, stops and sizing, then `/omie-timemachine`).

**Owner decision (2026-11-14): TradingView history via tvDatafeed** (the source behind
EGXPy), unofficial, as an exception to ADR 0046's no-private-interface rule. Bars
stay in `egx_data/external/tv_bars/` and are used only if `tools/tv_trial.py`
passes the same fixed thresholds EODHD failed, against OMIE's adjusted closes; one
request at a time, ≥ 3 s apart, stop after 3 consecutive failures (task 005).

**Owner decision (2026-11-14): Mubasher statements by capturing the page's own API
answers** in the owner's logged-in browser profile (task 007), as an exception to ADR
0046. The owner was told Mubasher's robots.txt now says `Disallow: /` and that the
account is at risk. Fixed limits: ≥ 30 s between companies, ≤ 25 per run; a blocked page
is logged and skipped. Licensed access
(DirectFN) and the EGX filing PDFs remain the routes that need no exception.

## 11. The end product: one simple card per stock (owner, 2026-11-14)

Research done the same day (US, crypto, Egypt; sources in the session record) found no
secret strategy anywhere. What survives is slow and plain: cheap, profitable companies,
traded rarely, with T-bills as the default and protection against devaluation. Crypto is
out (Law 194/2020 Art. 206 as reported, weak evidence). Copying funds or wallets,
earnings drift, foreign flows as a signal, and AI as a stock picker are dropped.

**What the owner sees** (plain words, for a retail investor):

```
COMI — now 128
⚠ Likely to fall toward 100 in the next 4 weeks
Chance: 62%  (happened 31 of 50 times in situations like this)
Why: profit turned down · price far above its trend · insiders selling
What to do: don't buy now. If you hold it, sell part.
How good are we: our "62%" calls came true 58% of the time
```

**How a card's numbers are made — code only, never a model:**
1. Describe today's *situation* for the stock from the findings (value, profit
   direction, trend, volume, insider notices, T-bill rate).
2. Find every past EGX case in the same situation, using only data known then.
3. Count what followed over 1, 4 and 12 weeks: share that rose 10%, fell 10%,
   typical high and low. Those counts *are* the chance and the targets.
4. Reasons = the findings that defined the situation. Action = fixed rules
   (e.g. a sell target where past rises usually stalled).
5. Every card is journalled and scored; the card shows the calibration line.

**Limits fixed now:** fewer than 30 past cases → "not enough evidence"; a situation
type appears only after passing on years it was not built on; 90% will be rare and
most honest cards say 55–65% or "no clear signal".

**Build order (DeepSeek codes from task files; Claude plans and reviews):**
1. Combine table: company × year fundamentals with the EGX announcement date (task 012).
2. Value + quality rule, pre-registered (with signal-by-group check, published
   effects halved, trade only on a large rank change).
3. T-bills / stocks / gold rule; results also in real and USD terms (gold slice:
   owner decision pending; needs a gold-in-EGP history).
4. Agents → findings: Fundamentals built (task 011; its cash check needs a bank/
   financial-sector rule), then Movement, Macro, Whale (forward-only: insider notices
   scored at 1, 3, 6 months before any use).
5. Card engine: situation definitions registered first → matching and counting →
   card writer → journal scoring → daily cards for holdings and top candidates.

## 11a. Card engine design: the fixed answers (2026-11-14, before any counting)

These rules are registered now. Changing one later is a new version with a new ledger row.
Cards use OMIE's own data only (ESTHMR is never an input, ADR 0053). No model sets a number.

**Situations**
1. A situation is a **named type from a registered list of at most 12**, each built from at
   most 3 features. *(Amended 2026-11-14 before counting: at most 15, adding RSI divergence
   and Ultimate RSI types; cards_prereg_addendum1_rsi.md.)* A full grid of every feature is not used (too few cases per cell).
   Features: value+quality score, profit direction, long trend, stretch, volume, insider
   notices. The T-bill rate is not a stock feature; it acts through the market rule (18).
2. Levels, fixed now and never tuned: value+quality = thirds of the eligible universe
   (cheap / middle / expensive); profit direction = latest known annual net income vs the
   year before (up / down / turned to profit / turned to loss); trend = close above or
   below its 200-session average; stretch = close more than 15% above, within, or more
   than 15% below its 50-session average; volume = 20-session median value traded at
   least 3× its 250-session median, or not; insider = net buy notices in 90 days ≥ 2,
   net sell ≥ 2, or neither (forward-only until a history exists).
3. A chance is shown only with **≥ 30 independent cases, in ≥ 12 different months, from
   ≥ 10 different stocks**.
4. One pool: all eligible non-financial stocks (B2-VQ liquidity filter). Banks and
   financials are a second pool. No sector or size splits.

**Counting honestly**
5. One case per stock per episode: the first session the stock enters the situation. A
   new case needs ≥ 20 sessions outside it, and outcome windows of one stock never overlap.
6. Months are the unit: the chance is the **average of monthly hit rates** (each month
   equal weight); its range comes from resampling whole months. The card shows cases and
   months ("31 of 50 cases, in 14 months").
7. Features use only data with `known_at` ≤ that session and prices up to its close. The
   outcome window starts at the **next** close.
8. Not corrected: delisted companies are missing and outcomes are price-only (no
   dividends). Both are stated on the method page; rule 12's shrink is the allowance.

**The chance**
9. Both numbers are shown: the situation's chance and the **usual chance** for any
   eligible stock in the same months ("62% vs 48% usual"). A situation qualifies only if
   it beats the usual chance by ≥ 10 points in the build period.
10. Periods: build 2019–2022, check 2023–2024, final 2025→ untouched until one run. Pass:
    in the check period the hit rate is within 10 points of the build rate **and** ≥ 5
    points above the usual chance, with the 90% lower bound above the usual chance.
11. Under 30 scored live calls the card says: "New signal: history only, N live calls scored."
12. Shown chance = usual + **half** of (measured − usual), capped at 80%. (62 vs 48 shows 55.)

**Targets and actions**
13. Outcomes are counted after round-trip costs: "rise" = any close ≥ +10% in the window,
    "fall" = any close ≤ −10%. "Toward X" = today's price × (1 + median window-end return),
    with the middle half of cases as the range. Sell target = median peak gain of winners.
14. Two windows only, 4 and 12 weeks, each a ledger row. A type's card uses the window
    with the larger edge in the build period, fixed at registration.
15. Actions by shown chance: fall ≥ 60% → "Don't buy. If you hold it, sell half."; fall
    55–60% → "Don't add."; rise ≥ 60% → "Can buy: one slot (10% of your money)."; rise
    55–60% → "Watch." At the sell target: "Sell half." "Part" always means half.
16. No stop-loss by default. A stop (exit below the 25th-percentile worst dip of past
    winners) is tested as a variant and used only if it improves the check-period result.

**Conflicts**
17. The portfolio rule picks buys; a card is a **veto only**: a fall card ≥ 60% blocks a
    new buy that month (the next stock fills the slot). It never forces a sale. The veto is
    itself tested as a variant before the paper portfolios use it.
18. When the market rule says T-bills, cards carry "Market rule: stay in T-bills. No buys."
    Rise cards become "Watch only"; fall cards are unchanged.
19. Holdings get a card every day, with holder wording. Other stocks appear only with a
    qualifying buy or watch card.

**Staying honest**
20. Retire a type after ≥ 20 scored live calls if its live hit rate is below the usual
    chance or 15 points under its shown chance, or if a yearly re-test fails.
21. Re-test every January with one more year. A retired type returns only as a new
    registered version that passes on data after its retirement.
22. Every card is written, before its outcome, to an append-only hash-chained journal
    (`egx_data/journal/cards.jsonl`, as the prediction journal, ADR 0049). Never edited.

**What the owner sees**
23. At most 5 cards a day: holdings with a signal first, then the largest edge. The rest
    is one line: "No change in your other stocks."
24. Exact words: "No clear signal. Nothing unusual in COMI today." and "Not enough
    evidence: only 12 similar past cases (30 needed)."
25. Each card has a cost line: "Cost to buy and sell ≈ 0.75% on 1,000 EGP. Easy to trade."
    A buy card is hidden when the order would exceed 1% of the 20-session median value traded.
26. English first, from fixed text templates; Arabic templates later with the same numbers.

### Build checklist (in order; one task file each; tests on made-up data; planner runs real data)

- [x] **C0** (2026-11-16: B2-VQ not shown, gate fails in holdout; batch2_vq_results_2026-11-16.md) Finish Step 2 first: check Mubasher prices against EGX corporate actions
      (task 009 tool), export monthly T-bill returns to CSV, run `tools/omie_b2vq.py` once,
      write the result doc and ledger rows.
- [x] **C1** Pre-registration doc `docs/research/atlas/cards_prereg.md`: the list of ≤ 12
      named situation types (each = up to 3 feature levels from rule 2), written before C3 runs.
- [x] **C2** `trader/situations.py`: feature levels per stock per session (rules 2, 7),
      pure functions over `fundamentals_annual` + `mubasher_daily`; includes RSI divergence and
      Ultimate RSI (addendum 1).
- [x] **C3** (run 2026-11-16: 1 of 13 passes, no card action; cards_v1_results_2026-11-16.md) `trader/case_count.py`: episodes (5), outcomes after costs (13), monthly
      hit rates and month bootstrap (6), usual chance (9), minimums (3), periods and pass
      rule (10), shrink (12). Output: one row per type × window: 13 types (R1–R5, F1–F5, D1,
      D2, U1) × 2 windows = 26 ledger rows.
- [x] **C4** `trader/card.py`: card from a type's row + today's price: target and range
      (13), action (15), cost line (25), wording (24), market banner (18). Fixed templates.
- [x] **C5** (2026-11-17: live from the 2026-11-17 session; replay PASS; cards_forward_v1_validation_2026-11-17.md) `trader/card_journal.py` (task 019): append-only hash-chained journal (22).
      **First use (ADR 0054): a watch-only forward journal of R3 and F5**, every signal,
      entry, and marks at 1/4/8/12 weeks with T-bill, EGX30, equal-weight and same-day usual
      benchmarks (`cards_forward_v1_prereg.md`; first review ≥ 2027-11-16). Scoring of shown
      cards, calibration line (11) and retirement (20) use the same events. Needs D1.
- [x] **D1–D7 data fixes** (closed 2026-12-05: what could not be fixed is in `docs/research/atlas/data_limitations.md`; B2-VQ re-run with dividends 2026-12-05, not shown, `batch2_vq_tr_results_2026-12-05.md`. D1 done 2026-11-17: ADR 0057, d1_prices_2026-11-17.md; run states, attempt records, universe and quality report 2026-11-18: d1_c5_foundation_2026-11-18.md, which also holds the D2–D8 plan; D2 done 2026-11-22: of 166 suspect prints 113 real, 36 bad, 17 unresolved (d2_prints_2026-11-22.md; C5 bad-print rule v2 registered as addendum 1); D3 2026-11-22: 9 of 55 loaded, 14 provider gaps await a Mubasher session (d3_tickers_2026-11-22.md); D4 2026-11-24: 354 share ISINs, 74 gone and none priced, universe by month (d4_delisted_2026-11-24.md), listing archive downloading nightly; D5 2026-11-24: Mubasher is price return (not dividend-adjusted); dividends parsed from EGX Corporate Actions notices, total-return series beside price, section 4 history downloading nightly (d5_dividends_2026-11-24.md); D7 2026-11-25: 415 of 536 undated company-years are non-December fiscal years (most hold the following year), 100-day lag leaks on 12.6%; rule `trader.known_at_d7` registered as addendum 2 on 2026-11-25 (owner), table rebuilt, replay PASS (d7_statement_dates_2026-11-25.md); D6 done 2026-11-21: EGX30 refreshed nightly from EGX and EGX30 total return held from 2009; D8 dollar listings 2026-11-21: d6_d8_2026-11-21.md) (ADR 0054 §2; `audit_2026-11-16_data_and_c3_method.md`): D1
      nightly whole-market price refresh, D2 bad-print flag, D3 the 55 tickers without
      history, D4 delisted companies, D5 dividends and total returns, D6 benchmarks (EGX30
      refresh and total return, daily T-bill accrual), D7 statement dates. Limits that
      remain go to `docs/research/atlas/data_limitations.md`. No new strategy before these.
- [x] **C6** (2026-11-28: built and in the nightly run; market rule = EGX 30 vs its 200-day
      average until C8, owner choice; first run 2026-11-26: 0 cards, F5's 45% earns no action) `tools/omie_cards.py`: nightly: situations → qualifying types → ≤ 5 cards
      (23, 19) → journal → `egx_data/cards/YYYY-MM-DD.md`. Added to the nightly run.
- [x] **C7** (2026-11-28: F5 veto INCONCLUSIVE, 4 vetoed buys in 2019–2026; stop not testable, no rise type
      passes; c7_f5_veto_results_2026-11-28.md) Variants, each registered then run once: veto on the portfolio (17), stop (16).
- [ ] **C8** Step 3 market rule (T-bills / stocks / gold) feeding banner 18; gold slice
      only after the owner decides.
- [~] **C9** Movement, Macro and Whale agents write findings; card "Why" lines read them.
      (2026-11-28: cards and holdings lines read the fundamentals findings and today's movement
      levels. Macro = the market-rule line (C8). Whale waits: no insider table yet, the disclosure
      archive is still downloading, and rule 2 keeps insider notices forward-only.)
      2026-12-16: insider data built: `silver/insider_trades` (`trader.insiders`, `tools/omie_insiders.py`).
      2026-12-22: Movement agent built (`trader.agents.movement`, `tools/omie_agent_movement.py`):
      nightly, after the news step, the last 5 sessions' 10 biggest moves (≥ EGP 1m traded) are
      explained by `trader.intel.explain` and kept as findings (tier direct / indirect / none;
      mechanical moves skipped). Cards now run after it and show a move as an "Also:" line for 7 days.
      First run: 48 moves, 10 with a company disclosure before the close, 1 market or sector, 37 none.
      2026-12-22: Macro agent built (`trader.agents.macro`, `tools/omie_agent_macro.py`): nightly after
      the macro and T-bill refreshes, monthly facts as findings with `known_at` = publication date
      (`knowledge_date`), comparisons read as known that day. No thresholds, no signal. 3,489 facts;
      latest: inflation 12.7% (Oct 2026), real 3-month T-bill yield +12.4 points.
      2026-12-22: Fundamentals agent moved into the nightly run (before the cards). Its last manual run
      (2026-11-14 12:47) predated that evening's statements reload, so 44 findings for companies added by
      the reload had never been written; the first nightly-style run added them (757 findings in all).
      2017-04..2020-04 comes from the bulletins' own text (5,594 trades, 97% matched to an ISIN). The
      2020-on English PDFs are read in memory, newest first, from the nightly disclosure share of 8
      (about 1,860 left); the disclosure archive resumes after them. Next: a pre-registered
      "insiders buying" study once 2020-on is held. It stays forward-only and must be registered before any test.

## 12. Last addition: news through the Claude API (owner, 2026-11-22)

**Owner decision: this is the last thing added to the project, after everything above
(C6–C9 and D1–D7).** Nothing here starts before then.

Why the Claude API and not FinGPT (github.com/ai4finance-foundation/fingpt, reviewed
2026-11-22): FinGPT's models are English/Chinese (no Arabic), trained on US and Chinese
data, Llama-2 era (2023), and need an NVIDIA GPU; its Forecaster is a price prediction, a
new signal (ADR 0054). Ideas kept from it: per-source news collection with timestamps,
the "positive developments / concerns" summary without the forecast, labelling news by the
following price move as an event study, scoring a model against hand labels before use,
and adding the filing's text to a short headline before labelling.

In order:

1. **News archive:** nightly, every EGX news item and disclosure (ESTHMR news, EGX
   disclosures, Mubasher) with its publication timestamp and source, deduplicated. Data
   only, no signal. Prerequisite for the rest (same timing problem as D7).
2. **Labeller, scored first:** about 200 headlines labelled by hand; the model (Claude
   Haiku 5.5, Batch API) labels type (earnings, dividend, capital increase, insider,
   legal…), tone and tickers, and is measured against the hand labels (weighted F1) before
   any label is used. Model and prompt version recorded on every label. AI labels; it
   never validates.
3. **Registered news event study:** registered in the strategy registry before any count:
   after news of type X, the 1/5/20-session outcome after costs, using only news public
   before the session. Scored like any other strategy.
4. **Card summary:** "positive developments / concerns" from recent news and filings,
   no price guess (ADR 0052 advisor).

Needs from the owner: an Anthropic API key (console.anthropic.com, separate from the Claude
subscription; kept in `.env`, never committed or printed) and a monthly spend limit (about
$10). Only public news text is sent; never holdings, the database or `egx_data` files.
Rough cost: labelling a few cents a month (backfill of 50k items about $3); card summaries
on Opus 5.5 about $0.40 a night, half with the Batch API.
