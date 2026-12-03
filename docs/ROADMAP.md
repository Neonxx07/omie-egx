> **Superseded 2026-10-19.** Kept as the history of the data-platform phases. The authoritative plan is [`ROADMAP.md`](../ROADMAP.md); the verified state is [`STATE_OF_PLAY.md`](../STATE_OF_PLAY.md).

# OMIE roadmap — plan against measured state

The phase plan, annotated with what is actually in the repository. Status is
evidence, not intention: a phase is done when a dataset exists, is validated
and is queryable.

```mermaid
flowchart TD
    P0["PHASE 0 — Discovery<br/>✅ done"] --> P1["PHASE 1 — Data Foundation<br/>✅ substantially done"]
    P1 --> P2["PHASE 2 — Fundamentals<br/>🔵 in progress · re-planned"]
    P2 --> P3["PHASE 3 — Market Data<br/>⚪ partly built elsewhere"]
    P3 --> P4["PHASE 4 — News & Events"]
    P4 --> P5["PHASE 5 — Flows & Market Structure"]
    P5 --> P6["PHASE 6 — Gold Analytics"]
    P6 --> P7["PHASE 7 — OMIE Intelligence"]
    P7 --> P8["PHASE 8 — Multi-Market"]
```

## Phase 0 — Discovery ✅

| item | state |
|---|---|
| EGX BFF transport | documented — `EGX_DATA_DISCOVERY.md` |
| 18 confirmed endpoints | documented, with source bundles; 2 string-scan artifacts excluded |
| evidence state per endpoint | **`EGX_ENDPOINT_INVENTORY.md`** — 13 complete captures, 1 partial, 1 blocked, 3 never called |
| response schemas | 13 endpoints documented field by field; two distinct envelopes, four payload shapes |
| pagination behaviour | `EGX_PAGINATION.md`; regression test pins 6997/100 = 70 |
| source limitations | WAF behaviour recorded in two forms, including HTTP 200 block pages |
| architecture research | `BORSA_EVALUATION.md`, `DUCKLAKE_EVALUATION.md`, ADR 0039 |

## Phase 1 — Data Foundation ✅ substantially

| item | state |
|---|---|
| Raw/Bronze/Silver/Gold | built — `warehouse.layout`, 31 directories |
| Parquet canonical | yes; DuckDB holds only views |
| DuckDB | `db rebuild` drops and recreates; a test deletes the file mid-run |
| validation | Pandera for index and price; structural errors raise, source noise is flagged |
| manifests | per dataset, with notes; `data status` prints them |
| provider abstraction | `warehouse.providers` + `egxdata.providers`, EGX BFF at priority 0 |
| CASE30 + CASE30USD | **13,988 rows migrated and validated** |
| Borsa concepts | adopted; code not copied (ADR 0039) |

**Not done:** dbt-duckdb. Two models would be ceremony; the Parquet boundary
makes it easy to add when there are transformations worth managing.

## Phase 2 — Fundamentals 🔵 re-planned on evidence

The original plan assumed `financial-statements-filter` returns structured
fundamentals. **It does not.** Measured 2026-09-20:

- it is a **disclosure-announcement feed**; figures are HTML prose in a text
  field
- the only figure present is **net profit/loss**, with the sign carried by the
  *label* (`Net Loss`), not the number
- no revenue, COGS, gross/operating profit, assets, liabilities, equity, cash
  flow or EPS
- coverage **saturates at ~15 announcements, about four months** — a 26-year
  date range returns the same rows as a 4-month one
- `financial-statements-paged`, the documented fallback, is **WAF-rejected at
  the path level**

Full evidence: `FINANCIAL_STATEMENTS_DISCOVERY.md`.

### Revised Phase 2

```
financial-statements-filter  ->  announcement metadata + PDF URL
        +
/downloads/Bulletins/*.pdf   ->  the statements themselves  ->  pdf_reader
```

| step | state |
|---|---|
| capture a real response | ✅ done |
| understand the schema | ✅ done |
| pagination behaviour | ✅ done — self-consistent here, unlike the index endpoint |
| periods / currencies / units | ⚠️ **in prose only**, shape-dependent |
| attachment identity | ✅ done — `code` ≠ PDF stem on 14 of 14 rows; follow the `href`, never construct a path |
| fetch one statement PDF | ✅ done — obtained by the operator; the automated route stays closed |
| run `pdf_reader` against it | ✅ done — 0 text on 31 pages (no OCR installed) |
| install and run Arabic OCR | ✅ done — 31/31 pages recovered, **0 of 12 figures** |
| **read the numerals** | ⛔ **blocked — this is the live blocker** |
| normalize statements | ⛔ blocked on numeral recognition |
| build fundamental tables | ⛔ blocked on numeral recognition |

**The blocker is now digit recognition, and it is a hard one.** One real
statement (Atlas Foods, 6M to 2026-06-30) went through `pdf_reader` twice on
2026-09-21. The document is a **Canon iR-ADV copier scan**: 31 pages, 120
embedded images, zero characters, zero tables.

With `tesseract 5.5.3` and the `ara` pack installed, the second run recovered
all 31 pages as text — 55,170 characters at 79.4% mean confidence. **And not
one financial figure.** The Arabic line-item labels come through nearly
perfectly; the Eastern Arabic-Indic numerals come back as Latin letters,
inconsistently (SYNTHETIC illustration: `٤,٨١٢,٤٥٠` → `E,A)Y,Eoe`), so they cannot be recovered by
normalisation. Confidence on the five statement pages is 66.1% against 81.9%
elsewhere — the component flagged exactly the right pages, but 66% here means
*zero* figures, not *degraded* figures.

Re-running page 5 under **18 configurations** (300/400/600 dpi × `ara+eng`,
`ara`, `eng` × psm 3/4/6) recovered 0 of 7 figures every time. This is not a
tuning problem.

Two findings change the plan:

- **The fundamentals are in the PDF.** Revenue, cost of sales, gross profit,
  EPS and a full cash-flow statement are all present — the fields the
  announcement feed lacks. Only *operating profit* is genuinely absent (not
  presented as a line). Phase 2 is a **numeral-recognition** problem, not a
  data-availability problem.
- **The feed reconciles with the filing.** The statement's net profit
  and its comparative loss (SYNTHETIC in `EGX_FINANCIAL_PDF_TEST.md`: 134,555
  and 2,417,093) match the announcement row exactly, so the feed's prose
  figure is a free check digit on OCR output.

### DirectFN evaluated and shelved as research-only (2026-09-28)

A third protocol, `MarketSnapshotProvider`, and a working `DirectFNProvider`
— and a decisive negative finding:

| item | state |
|---|---|
| public mechanism | ✅ one `GET`, server-rendered HTML table, 251 rows, no login |
| freshness | ⛔ **no timestamp; a frozen 2025-12-31 snapshot, 271 days old** |
| dating evidence | ✅ COMI matches an EODHD bar on 5 fields incl. exact volume; EGX30 matches CASE30 on 3 |
| advertised vs public | ✅ 9 of 15 fields arrive; bid/ask, quantities and VWAP are **NOT_PUBLIC** |
| depth / time & sales / history | ⛔ `SUBSCRIPTION_REQUIRED` / `NOT_PUBLIC` |
| reconciliation vs EGX BFF | ✅ `UNCOMPARABLE` — date before price |
| reconciliation vs EODHD @ 2025-12-31 | ✅ **`MATCH` on all five available fields** |

**The arithmetic is sound; the freshness is broken.** A source publishing no
timestamp while claiming a 15-minute delay cannot be used for anything
time-sensitive — and if an external reference is needed to date it, the
reference is the better source. Verdict: **research-only**.

`robots.txt` returns 404, so there are no directives; the collector paces at
5 s regardless. Terms of use unread, as for Mubasher.

### Mubasher landed as a corroboration provider (2026-09-26)

A second provider now reaches silver, without touching `FinancialStatement`
or the `financials` table:

| item | state |
|---|---|
| public delivery mechanism | ✅ identified — server-rendered JS object literal, no API, no login |
| `FinancialStatementProvider` protocol | ✅ separate from `DailyBarProvider` |
| `MubasherFinancialsProvider` | ✅ COMI, AIFI, TMGH — 750 observations |
| raw → bronze → silver → Parquet → DuckDB | ✅ `silver_financial_observations` |
| reconciliation | ✅ verdicts with arithmetic; never picks a winner |
| AIFI vs the EGX filing | ⚠️ all six `MISSING` — three fields absent, three years out of coverage |
| whole-universe collection | ⛔ **not built** — gated on reading Mubasher's terms |

**What Mubasher is worth:** four balance-sheet totals, net income, sometimes
gross profit, the cash-flow lines. **No revenue, cost of sales, operating
income or EPS at any tier**, and no stated unit — the scale differs between
periods of one company. Useful for cross-checking, not as a fundamentals
source.

`robots.txt` (read 2026-09-26) permits `/markets/`, disallows `/api/`, and
asks `Crawl-delay: 5` — the collector's default interval now matches it.

Next step is a digit-recognition attempt, cheapest first: a second OCR pass
over cropped numeric columns with the character set whitelisted to
`٠١٢٣٤٥٦٧٨٩,()`; failing that, a different engine; failing that, accept that
EGX's machine-readable fundamentals are net profit alone and that anything
more needs a licensed vendor. A scoring harness now exists — twelve known
figures on five known pages.

**Do not design the financial schema until one of those clears**, and do not
claim fundamentals until figures come back correct.

**Honest position:** fundamentals coverage from EGX's public frontend is
~4 months of announcements plus PDFs. Anything resembling a fundamentals
history needs either those PDFs parsed at scale, or a licensed vendor.

## Phase 3 — Market Data ⚪ partly built, in a different layer

Already present outside the warehouse: `egxdata.symbols` (verified security
identity, ISIN-first), `egxdata.providers` (Yahoo/AlphaVantage/Finnhub/EGID),
reconciliation with provenance, resumable backfill and incremental update,
242 real COMI sessions and a 10-year EGP/USD series in the bitemporal store.

Not yet collected from the BFF: `market-watch`, `price-volume-points`
(keys on **ISIN**, not ticker), `index-data`, `egx30-weights`.

## Phases 4–8 — not started

News and disclosures (Phase 4) reuse the same announcement feed shape as
Phase 2, so a parser written for one serves both. Flows (Phase 5) map to
`investor-statistics`. Gold analytics (Phase 6) is the first phase that needs
no new ingestion — `gold_index_returns` already exists as a view.

Phase 7's rule is fixed in `FUTURE_AI_RETRIEVAL.md`: AI sits **on top of**
gold, never inside it, and every claim resolves to a row or a document span.

## Two constraints that shape everything downstream

**Survivorship.** No vendor sells a point-in-time EGX universe. The only
identified route is archiving EGX Daily Reports, which needs written
permission nobody has requested. `warehouse` and `PointInTimeUniverse` are
built; the permission is not.

**Access.** EGX's edge appliance rejects non-browser clients. Collection runs
through a real browser context; OMIE normalizes locally. Nothing in this
project spoofs a User-Agent, replays session state, or probes for a request
shape the appliance permits.
