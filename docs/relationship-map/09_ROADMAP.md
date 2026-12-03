> **Superseded 2026-10-19 as a plan.** Its phases A–H and progress log are kept as history and mapped into [`ROADMAP.md`](../../ROADMAP.md) (research items R1–R8).

# 09 — Phased roadmap

**2026-10-09.** Deliverable 9. Ordered by information value × feasibility ×
cost. Every item is free. "Unlocks" names the relationships (doc 06) that
become testable.

| phase | work | needs | unlocks | value |
|---|---|---|---|---|
| **A — now** | PoC on data held (doc 10); fix duplicated breaks; warehouse view specs + rebuild; store bridge | nothing | **M1, C1, C2** | proves the pipeline end to end on real data |
| **B — macro core** | IMF adapter (CPI, FX, reserves, rates, BoP); EIA (Brent, gas); World Bank monthly (gold, silver, wheat, LNG); adopt statsmodels | free EIA key | **E6, E7, E8, M4, E2, E3** | first validated Egypt-macro links |
| **C — US liquidity** | FRED H.4.1 series (WALCL, RRP, TGA), yields, USD index; net-liquidity proxy | **owner's free FRED key** | **M3, E1, E4 (later), H3** | the QE/QT question |
| **D — EGX breadth** | remaining 179 securities in polite batches (ADR 0046); sector mapping; corporate actions for them | ~1 week elapsed | **E9–E12**, company market exposures | turns the map from index-level into company-level |
| **E — market exposures** | per-company, per-regime factor betas (Dimson-corrected) for FX, oil, rates; event studies around devaluations and CBE decisions | B, D | `company_exposure_market` | the brief's core objective, from the market side |
| **F — fundamental exposures** | filing table extraction; Arabic text order (`pdf_oxide` / `pypdfium2` trial) | none, but large | `company_exposure_fundamental` | the brief's core objective, from the economics side |
| **G — flows** | test E4/E5 once ≥ 1 year of flows has accumulated | time | **E4, E5** | the carry-trade channel |
| **H — crypto** | DefiLlama, BTC (private use) | scope decision (v2-scope §4 recommended against BTC as an asset) | **S1, H3, H4** | lowest expected value for EGX |

## Ordering rationale

* **A before anything** — a pipeline that has not run end to end on real data
  is a design, not a capability.
* **B before C** — IMF needs no key and covers Egypt directly; FRED waits on
  the owner.
* **D and F are the long poles.** D is waiting (polite collection); F is
  engineering. Both are prerequisites for company-level answers.
* **G is calendar time.** The flows series cannot be back-filled; the daily
  job is the only way to get there.
* **H last** — the weakest a priori link to EGX, and a recorded
  recommendation against it.

## Definition of done per phase

Each relationship moved by a phase gets a `rel_evidence` row with n, effect,
interval, adjusted p-value, regime and an out-of-sample flag — or the status
`unverified` with the reason. A phase is not done because code exists.

## Progress — 2026-10-09

| phase | status |
|---|---|
| **A** | **core done.** PoC run; FX dating defect found and fixed (ADR 0047) — USD returns now land on the right session and Sundays have a rate; duplicated structural breaks fixed. Still open: warehouse view specs + rebuild; store bridge; tie-break counter (audit #8). |
| **B** | **mostly done.** IMF adapter (11 Egypt series, 1990→), World Bank adapter (14 commodities, 1960→), statsmodels adopted, distributed-lag method tested on planted data. E6/E7/E8 tested as registered: oil and wheat **null**, exchange rate **+0.28 pass-through** (strong, registered repeat check not estimable). **Not done:** EIA (needs a free key), balance-of-payments series for M4. E2/E3 (gold) move to C — they need FRED's real yield and USD index. |
| **Microstructure** (2026-10-17) | **daily level built; trade level blocked on data.** Mubasher evaluated (`data-sources/mubasher-orderflow.md`): no collectable source carries trades, aggressor side or Level 2. `microstructure.capability` refuses those features in code; `microstructure.liquidity` (Amihud, Roll, zero-trading share) built and run on 31 securities. EGX investor-statistics found to combine shares, T-bills and bonds — corrected everywhere. **Blocked on:** a Mubasher Trade account, Mubasher's written confirmation of an export/API and its terms, and a sample export. |
| **Collector + reference events** (2026-10-17) | **done.** False "lost" fixed: captures record the session their payload names; `reconcile` closes losses another capture holds (2026-10-15 `market-watch` → held by 2026-10-17). Staged Oct 9–17 imported; universe rebuilt — 8 captures → 6 sessions, 1,331 observations. `stock-info` + `stock-categories` added to the daily run (10 requests). `eventstudy.reference_changes` turns tier, short-selling, listed-share and index-membership changes into point-in-time events (needs ≥ 2 daily captures; first on 2026-10-19). **Not done:** silver tables for investor-statistics and market-summaries; impact studies on these events (need months of changes). |
| **Order-flow engine** (2026-10-17) | **built, gated, no real input.** `microstructure.orderflow`: exact profile/POC/VA, footprint, delta, diagonal imbalances, exhaustion, absorption; tested on labelled synthetic tapes with hand-computed answers. EGX.news evaluated (`data-sources/egx-news.md`): unverified, not activated. **Blocked on** a permitted trade/depth source. |
| **E — devaluation exposure** (2026-10-17) | **run, mostly null.** Pre-registered (`research/PREREG_DEVALUATION_EXPOSURE.md`), results in `research/RESULTS_DEVALUATION_EXPOSURE.md`: no persistence of company reactions across 5 devaluations (ρ ≈ 0), no pre-event drift; H1's registered rejection traced to an unrecorded **rights issue** (COSG, ex-rights 2022-03-21) — p = 0.054 without it. **Next:** rights issues into the corporate-actions ledger (from EGX disclosures); then fundamentals-based exposure (phase F). |
| **Corporate-action integrity** (2026-10-18) | **done.** General correction, not a one-off: a sourced, private *documented actions* ledger (rights issues via TERP; splits, reverse splits, capital reductions with filed factors), and a *discontinuity screen* (|log r| > 0.25 with no action → quarantined, never converted to a factor). Studies exclude quarantined windows on event and placebo dates. 86 sessions quarantined; two 10-for-1 splits recovered from filings. Devaluation study rerun: H1 p 0.0038 → **0.074**, H2 and H3 still null. **Open:** IEEC 2024-03-25 and POUL 2026-09-27 unexplained; the 2008-10-26 multi-security break in the source series. |
| **News Catcher + Reader, stage 1** (2026-10-18) | **built, not activated.** `packages/news`: source registry with access verdicts (`data-sources/news-sources.md` — only EGX disclosures and Daily News Egypt metadata are permitted), EGX `news-search` and RSS/Atom parsers (entity declarations refused, offset-less times not assumed), append-only versioned store with first-seen times and a `known_at` look-ahead guard, polite catcher (backoff, stop on block, health and missing-data report), cross-source story clustering, bilingual rule-based reader (ISIN check digit, ambiguous tickers, event taxonomy, Arabic-Indic dates and figures), validated-only bridge to `eventstudy.Event`. 26 tests on synthetic fixtures. One genuine EGX capture (50 disclosures) validated the parser and exposed two classifier defects, fixed in reader 1.1 (design doc, *Genuine-sample validation*). **Not scheduled.** |
| **Filing statements, stage 2** (2026-10-18) | **digital path built and tested; scanned path measured as not working.** `filings.statements` (table → facts with page refs, evidence-only separator resolution, unit/period from the page, identity validation, benchmark, accepted-only bridge to `ExtractedFact`); `filings.periods` now honours stated dates (fixes non-December fiscal years). 11 tests. `tools/filing_benchmark.py` against private expected figures: Atlas scan **0/11** (no text layer, no tables, digits unreadable by tesseract). **Needs:** text-native filings to benchmark (permission to fetch from `data.feedgfm.com`, or PDFs from the owner). |
