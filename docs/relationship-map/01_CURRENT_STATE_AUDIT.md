# 01 — Current-state audit

**2026-10-09.** Deliverable 1 of the relationship-mapping brief. Every figure
below came from inspecting the code or querying the databases on this date;
nothing is carried over from memory. Where an earlier document is now wrong,
this says so.

Labels used throughout this workstream: **[verified]** observed directly ·
**[finding]** concluded from evidence · **[proposal]** a design not yet built ·
**[hypothesis]** untested.

## 1. Shape of the system [verified]

Ten Python packages in one `uv` workspace, Python 3.11, Apache-2.0, a
fail-closed licence gate (permissive allowlist), mypy strict over 117 source
files, **1,364 tests passing**, 46 ADRs.

| package | role | relevant to this brief |
|---|---|---|
| `core` | Evidence schema; **bitemporal store** (`effective_date` / `knowledge_date`); EGP↔USD **numeraire**; ingestion completeness ledger; experiment/trial log | the point-in-time foundation every relationship test needs |
| `egx` | EGX acquisition: EODHD + Yahoo adapters, **FX from two vendors**, trading **calendar**, symbol registry (ISIN-first), reconciliation, Mubasher/DirectFN providers | prices, FX, identity |
| `warehouse` | Raw→bronze→silver→gold Parquet, DuckDB views, universe, price backfill, corporate actions, daily capture | the scale layer |
| `eventstudy` | market-model event study with **Dimson / Scholes-Williams** thin-trading betas, rank & sign tests, bootstrap; **FCA market-cleanliness** test | event and leakage tests |
| `inference` | **Deflated Sharpe, PBO/CSCV, Harvey–Liu–Zhu t > 3** | multiple-testing control — directly required by §5 |
| `gold` | adapters **FRED, LBMA, WGC**; gold macro-state model and regime classifier | the only macro model; template for others |
| `filings` | numerals (Arabic-Indic), units, periods from filings | fundamentals path |
| `pdfreader` | provenance-tracked PDF text/table extraction, optional OCR | fundamentals path |
| `govdata` | government-document collector; **FRA** adapter | Egyptian official sources |
| `research` | asset catalogue, **research lanes**, a router choosing the next lane | roadmap mechanics |

## 2. The two databases [verified]

They have different jobs and both are needed.

### `omie_egx.duckdb` — the bitemporal research store

| table | rows | contents |
|---|---|---|
| `macro_observations` | 2,602 | **one series: `EGP_PER_USD`**, Yahoo, daily 2016-08-29 → 2026-08-28 |
| `bars` | 485 | COMI and EGX30, EODHD, 2025-08-28 → 2026-08-26 |
| `structural_breaks` | 72 | **6 real breaks, each stored 12 times** (see §6) |
| `experiment_log` | 3 | ingestion runs, 2026-08-28 |
| `financials`, `universe`, `corporate_actions`, `extracted_facts` | 0 | schemas exist, empty |

This is where **point-in-time** questions are answered ("what was knowable on
date *d*"). FRED's adapter writes here with `knowledge_date = realtime_start`
(ADR 0018), so revisions arrive as new rows.

### `egx_data/duckdb/omie.duckdb` — the warehouse

Views over Parquet. **Stale as of this audit**: it exposes the index history,
financial and market observations, but not the datasets built on 2026-10-09.

| dataset (Parquet) | rows | in DuckDB? |
|---|---|---|
| `silver_index_daily` — CASE30 + CASE30USD, 1998-01-01 → 2026-09-20 | 13,988 | yes |
| `silver_financial_observations` — Mubasher, COMI/AIFI/TMGH | 750 | yes |
| `silver_market_observations` — DirectFN | 3 | yes |
| `silver_securities` / `observations` — 223 securities | 223 | **no — needs `db rebuild`** |
| `silver_daily_prices` — 43 securities, raw | 143,711 | **no** |
| `silver_corporate_actions` — 426 actions, checked | 426 | **no view spec** |
| `gold_adjusted_prices` — 31 securities | 143,711 | **no view spec** |

Daily perishable captures (market-watch, investor-statistics) began
2026-10-08. **Correction 2026-10-17:** investor-statistics is one combined
total across shares, T-bills and bonds — it does not split them, so it is not
an equity-flow series. The split exists only in ESTHMR.

## 3. What exists for each category in the brief

| category | held now | capability in code | gap |
|---|---|---|---|
| **Precious metals** | none stored (fixtures only) | LBMA + WGC + FRED adapters; gold model, regime | no real gold series loaded; silver/platinum absent |
| **Energy / commodities** | none | none | everything |
| **FX** | **USD/EGP daily 10 y** (Yahoo) | `egx.fx` (two vendors), `core.numeraire` | official **CBE** rate; EUR/EGP; USD index stored |
| **Rates / policy** | none stored | FRED adapter (point-in-time) | UST curve, real yields, Fed funds, **CBE rates** |
| **Liquidity / QE-QT** | none | FRED adapter can carry it | WALCL, RRP, TGA, M2 |
| **Crypto** | none | none; deliberately scoped out (`design/v2-scope.md` §4) | everything |
| **Global equities** | none | Yahoo adapter | indices |
| **EGX market** | CASE30 28 y; 43 stocks to 2005; 223-security universe; actions | warehouse, event study, cleanliness | 179 stocks unfetched; EGX70/100/sector indices; flows history only from 2026-10-08 |
| **EGX fundamentals** | 750 headline figures, 3 companies | Mubasher provider, filings parsing (18/18 verified) | table extraction → stored facts; Arabic text order |
| **Egypt macro** | none stored | `govdata` collector (FRA only) | CBE, CAPMAS inflation, reserves, remittances, tourism, Suez |

## 4. Reusable for this brief, as-is [finding]

* **Point-in-time store + FRED adapter.** The hardest property in §5 —
  no look-ahead — already exists for macro series.
* **Multiple-testing machinery** (`inference`) and the **trial log**
  (`core.trials`). §5's "thousands of relationships" problem has a home.
* **Thin-trading betas** and **event study**. EGX's stale prices are the
  defining hazard for any lagged correlation.
* **Numeraire** conversion with refusal to invent a rate.
* **Trading calendar** (Sunday–Thursday) and the observed session list.
* **Placebo-baseline discipline** from the cleanliness test — the same idea
  as a base rate for a pattern.
* **Research lanes + router**: a mechanism for choosing what to work next,
  fit for the phased roadmap.

## 5. Constraints this work must respect [verified]

* **Licence gate:** permissive only (MIT, BSD, Apache-2.0, ISC…). GPL/AGPL
  dependencies are rejected.
* **No paid data** (owner, 2026-10-09).
* **EGX collection** only under ADR 0046: private, honest identity, a block
  ends collection. `www.egx.com.eg` out of scope.
* **ESTHMR** is per-request research access, not a bulk source.
* **Lightness** (ADR 0044): anything scheduled must stay within the budget.
* **Nothing data-shaped is committed** (ADR 0043).

## 6. Defects and debts found [finding]

1. **[fixed 2026-10-09]** **Duplicated structural breaks** — 6 rows × 12. The seeding is not
   idempotent; every store rebuild appended them again. Harmless for display,
   wrong for any count or as regressors. Fix: idempotent seed + dedup.
2. **Warehouse DuckDB is stale**; corporate actions and adjusted prices have
   no view specs.
3. **Calendar is weekday-only** — no holidays. The 6,997 observed CASE30
   sessions are the better calendar for EGX history.
4. **Two stores, no bridge.** Macro (FX) lives in the research store; prices
   at scale live in the warehouse. A relationship test needs both.
5. **README is wrong in one place I wrote on 2026-10-09:** it says no FX
   history exists. A 10-year Yahoo USD/EGP series exists (ADR 0036). What is
   missing is the **official CBE** rate. To be corrected.
6. Fixture-backed gold model has never run on real gold data in this repo.
7. **[fixed 2026-10-09, ADR 0047]** **Yahoo EGP/USD is dated one observation late** relative to EGX's own USD
   translation at every devaluation (found by the proof of concept, doc 10).
   `core.numeraire` uses it as dated, so USD returns on devaluation days are
   misdated by one session. Fix: align the series (or prefer the rate implied
   by EGX's CASE30/CASE30USD) — a code change, with a regression test pinned
   to 2024-03-06/07.
8. **The store's tie-break counter restarts at 0 on every open**
   (`BitemporalStore.__next_seq`). Rows ingested in a later session can tie
   with earlier rows of the same `knowledge_date`. Not yet observed to cause
   a wrong read; fix by initialising from the stored maximum.

## 7. Bottom line [finding]

The project is unusually well-equipped for the *method* this brief asks for
— point-in-time data, trial counting, multiple-testing correction, thin-trading
corrections, placebo baselines — and badly under-equipped for the *data*:
**one** macro series is held. The brief's work is therefore mostly
**acquisition and evidence discipline**, not new statistics or new
infrastructure.
