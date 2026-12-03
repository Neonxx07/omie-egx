# State of play — verified 2026-10-19 (website row updated 2026-10-27)

Every line below was checked on 2026-10-19 against the repository, the test
suite and the running job — not copied from earlier reports. The plan is
[`ROADMAP.md`](ROADMAP.md). Earlier snapshots are history:
[`docs/STATE_OF_PLAY.md`](docs/STATE_OF_PLAY.md) (provider/filing phase).

Kinds of "done" are kept apart:

* **runs** — code that has executed on real data, with results on disk;
* **tested** — code covered by tests on synthetic fixtures, not yet run on
  real data or not scheduled;
* **designed** — documents only.

## Repository

| item | verified state |
|---|---|
| branch | `provider-and-filing-intelligence`; `main` is 10 commits behind it and 0 ahead |
| history | 53 commits; no remotes, no tags, no stash; nothing ever pushed |
| uncommitted | 11 entries: `packages/news/` (new), `filings/statements.py` + tests (new), `filings/periods.py` (stated-date fix), `pyproject.toml`, `uv.lock`, `tools/filing_benchmark.py`, three docs |
| backup | 2026-10-18 bundle + folder archive with checksums, verified by clone and fsck (`~/Documents/OMIE-backups/2026-10-18/`); predates the 11 uncommitted entries |
| history rewrite | rehearsed in a separate clone, not applied (227 values redacted; current tree byte-identical) |
| root clutter | ~75 ignored probe scripts and captures in the repository root, including `egx.cookies`; ignored by git, not yet moved |
| `LICENSE` | Apache-2.0 text with the template copyright placeholder unfilled |

## Quality gates (run 2026-10-19)

| gate | result |
|---|---|
| pytest | **1,558 passed** (13 packages 1,264 + root `tests/` 294) |
| mypy `--strict` | clean, 141 source files |
| licence gate | passed |

| package | source lines | tests |
|---|---|---|
| egx | 8,402 | 452 |
| warehouse | 4,644 | 164 |
| core | 2,680 | 71 |
| eventstudy | 2,115 | 93 |
| govdata | 1,997 | 60 |
| research | 1,819 | 75 |
| news | 1,356 | 26 |
| gold | 1,289 | 43 |
| filings | 1,269 | 153 |
| pdfreader | 1,174 | 35 |
| microstructure | 653 | 44 |
| macro | 580 | 27 |
| inference | 503 | 21 |

## Runtime

| item | verified state |
|---|---|
| scheduled capture | `com.omie.egx.daily` loaded (launchd, 17:30); last run 2026-10-18: **10/10 sources** |
| staged captures | 2026-10-08 → 10-18 (10-16 is a Friday, no session); repository warehouse imported to 10-17 |
| lost sessions | none; the 2026-10-15 failure is marked recovered by the 10-17 capture |
| price history | 43 of 222 securities, 143,711 daily rows (raw + adjusted) |
| corporate actions | 102 Yahoo splits/bonus issues checked against EGX's raw step, 324 dividends stored by date only; 3 documented actions from filings; **86 quarantined sessions** |
| securities master | 225 securities from 6 sessions of market-watch |
| bitemporal store | macro 17,329 rows; EODHD bars 485 (to 2026-08-26); **extracted facts 0, financials 0** |
| news store | 50 EGX disclosures (one genuine capture, 2026-10-18); not scheduled |
| website | **local, owner-only** (2026-10-27): `apps/web` on 127.0.0.1:8765 over a PostgreSQL 16 application database (`scripts/omie-appdb`); scanner, signal evidence, plan builder, paper journal; no public mode. The Streamlit research page (`apps/ui/app.py`) remains an internal tool |
| cloud | none |

## Capabilities

### Runs on real data

* **Data platform:** EGX BFF daily capture (session-aware, stop-on-block,
  ADR 0046), price-history backfill, Parquet warehouse, DuckDB.
* **FX:** Yahoo bars re-dated to the Egyptian day (ADR 0047).
* **Corporate actions:** Yahoo actions checked against EGX's raw step;
  documented-actions ledger (rights issues via TERP); discontinuity
  quarantine.
* **Macro:** IMF (11 series) and World Bank (14 commodities) in the store.
* **Event studies:** engine plus four pre-registered studies run — results
  below.
* **Relationship map:** 30 nodes, 27 edges, evidence matrix.
* **Daily liquidity measures** (Amihud, Roll, zero-trading share) on 31
  securities.

### Tested, not scheduled or not yet on real data

* **News Catcher/Reader** — one genuine EGX sample validated (two classifier
  defects found and fixed); no source scheduled.
* **Filing statements** — digital path tested on generated PDFs; no real
  text-native filing held; scanned path **0/11** on the one real scan.
* **Reference-change events** — detector built; needs two consecutive
  `stock-info` captures (first pair: 2026-10-18 and 10-19).
* **Order-flow measures** — built and **locked**: no permitted trade-level
  source.
* **Streamlit research page** — renders from the research packages; tested
  for architecture; not a public website.

### Designed only

* Website, application database, community layer, cloud deployment —
  [`ARCHITECTURE.md`](ARCHITECTURE.md), [`COMMUNITY_TRUST.md`](COMMUNITY_TRUST.md).

## Research results to date

| study | result |
|---|---|
| leakage before COMI results ([pilot](docs/research/LEAKAGE_PILOT_COMI.md)) | **null** — no detectable leakage |
| pre-announcement moves, 10 mid-caps, 251 events ([FCA test](docs/research/PREREG_FCA_RESULTS_MIDCAPS.md)) | **null** — 7.0% vs placebo 7.7% |
| EGP → CPI pass-through ([Phase B](docs/research/PREREG_PHASE_B_INFLATION_PASSTHROUGH.md)) | **+0.28 over 13 months**, p < 0.0001; oil and wheat links null |
| company exposure at devaluations ([results](docs/research/RESULTS_DEVALUATION_EXPOSURE.md)) | **null on corrected data** (H1 p 0.074; no persistence; no pre-event drift) |
| devaluations → EGX30 in EGP ([proof of concept](docs/relationship-map/10_PROOF_OF_CONCEPT.md)) | positive over [0,+5] in 5 of 5 |
| first look at repeating patterns ([note](docs/research/PATTERNS_FIRST_LOOK.md)) | exploratory, descriptive |
| market drivers and pre-move signals, 40 stocks, 2005–2026 ([results](docs/research/RESULTS_MARKET_DRIVERS_2026.md), 2026-10-30) | ~2/3 of weekly variance company-specific; EGX 30 carried 1% of 2021–26 moves; 20-day breakout +0.98%/5 sessions net in 2021–26 (q 0.024), null 2016–20 → **provisional**; 33 of 48 signal tests rejected |

## Blocked, and on what

| item | blocked on |
|---|---|
| any EGX data on a public page | permission from EGX or an EGID licence (ROADMAP D1, D2) |
| scheduled news capture | owner approval (D5) |
| filing-extraction benchmark on real digital filings | documents (D7) |
| official macro events (CBE, CAPMAS, fuel) | no permitted automated source (D11) |
| order-flow analysis | no permitted trade-level source |
| FRED/EIA series | owner's keys (D8) |
| cloud | hosting account (D10); ADR 0046 scope (D4) |

## Not started

Website (Phase 2), application database, accounts and community layer
(Phase 4), cloud (Phase 3), public-release files (`SECURITY.md`,
`CONTRIBUTING.md`, code of conduct).

## Known inconsistencies in older documents

Historical documents describe states that have since changed; they are kept
as records, not corrected in place. Notably, `docs/ROADMAP.md` says EGX
collection "runs through a real browser context" — since ADR 0046 it is plain
HTTP with an honest identity.
