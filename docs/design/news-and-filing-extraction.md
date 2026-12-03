> Component design. Where it fits: [`ARCHITECTURE.md`](../../ARCHITECTURE.md) §4; plan: [`ROADMAP.md`](../../ROADMAP.md) R1, R2, M3–M6.

# News Catcher, News Reader, and filing extraction — design

**2026-10-18.** Two tracks, built on what exists: `govdata` (fail-closed
access registry, append-only archive, polite fetcher), `pdf_reader` (pages,
tables, OCR with page provenance), `filings` (numerals, units, periods that
refuse rather than guess), `core.domain.ExtractedFact`, and
`eventstudy.events.Event`.

## Principles carried over

* **Access is a precondition.** A source with no recorded verdict is not
  collected (same rule as `govdata.access`). Verdicts: `collect_fulltext`,
  `collect_metadata`, `manual_only`, `blocked`, `unknown` — only the first
  two may run unattended, and `collect_metadata` never stores bodies.
* **Four times, never merged.** `published_at` (what the source states),
  `first_seen_at` (when OMIE first held it — the look-ahead guard),
  `event_at` (when the thing happened, e.g. a board meeting), `effective_at`
  (when it takes effect, e.g. an ex-date). Any may be `None`; none is
  defaulted from another.
* **Four kinds of statement, never merged.** `reported_fact` (a structured
  field an authoritative source published, e.g. the ISIN on an EGX
  disclosure), `extracted_claim` (parsed from text by OMIE), `finding`
  (statistical result), `hypothesis`. The reader emits only the first two.
  Nothing emits trading signals.
* **Ambiguity is an answer.** An ambiguous ticker, number, date or unit is
  recorded with its reason and no value — never resolved by default.

## Track 2 — news (`packages/news`)

```
sources ──► catcher ──► store (append-only, private) ──► reader ──► claims
   ▲            │                                                    │
 access     health/missing-data report             validated only ──► eventstudy Event
```

### Schema

| record | key fields |
|---|---|
| `NewsSource` | `name`, `kind` (`egx_bff` \| `rss` \| `html_listing`), `url`, `publisher`, `languages`, `verdict`, `min_interval_s`, `evidence` |
| `NewsItem` (one row per *version*) | `source`, `source_item_id`, `version`, `url`, `publisher`, `language`, `title`, `summary`, `body` (only if `collect_fulltext`), `published_at` (+ `published_at_raw`, `timezone_basis`), `first_seen_at`, `fetched_at`, `content_sha256`, `supersedes_sha256`, `isin`, `section`, `attachments`, `licence_basis` |
| `Claim` | `item_key`, `item_version`, `kind` (`reported_fact` \| `extracted_claim`), `field` (`isin`, `ticker`, `organisation`, `event_type`, `figure`, `date`, `sector`), `value`, `unit`, `status` (`accepted` \| `ambiguous` \| `rejected`), `reason`, `evidence` (text span + offsets + language), `confidence`, `extractor_version` |
| `StoryCluster` | `cluster_id`, member item keys, method (`same_source_id`, `url`, `content_hash`, `title_shingles`) |
| `SourceHealth` | per source: last success, consecutive failures, last error, items in window, expected cadence, gap flag |

**Versions and corrections.** `(source, source_item_id)` identifies a
story; a changed `content_sha256` appends `version + 1` with
`supersedes_sha256`. `first_seen_at` of version 1 is never rewritten.

**Deduplication**, cheapest first: same source id → same canonical URL →
same content hash → near-duplicate titles (Arabic-normalised character
shingles, Jaccard ≥ threshold) across sources, which *clusters* stories but
never deletes either copy.

**Politeness.** Injected fetcher, per-source minimum interval, bounded
retries with backoff for timeouts and 5xx; a block (401/403/429, firewall
page, reset) stops that source for the run and is recorded — never retried
around (ADR 0046).

### Reader

Rule-based and bilingual, deterministic and versioned: ISINs (format and
check digit), tickers (gazetteer from the listing master; a ticker that is
also a common word or maps to more than one issuer is `ambiguous`),
organisations (issuer and authority gazetteers, EN/AR), event types (keyword
taxonomy EN/AR: results, dividend, rights issue, split, capital change,
board decision, AGM/EGM, insider trade, rate decision, CPI release, fuel
price), dates (Arabic/English month names, `dd/mm/yyyy`, Arabic-Indic
digits), figures with units (`filings.numerals` + `filings.units`).

### Event integration

Only items whose `event_type` claim is `accepted` become `Event`s.
`Event.timestamp` = `published_at` when the source is authoritative and its
timestamp verified, else `first_seen_at`; the basis is recorded in
`metadata`, with `event_at`, `effective_at`, `first_seen_at` and the source
references.

## Track 1 — filings (`packages/filings`)

`pdf_reader` tables → `filings.statements`: for each numeric cell a
`StatementFact` with the verbatim label and cell text, page and table and
row/column, the parsed value or `None`, the unit (from the page's own
declaration, Arabic or English), the period (from the column header), a
status (`accepted` / `ambiguous` / `rejected`) and per-dimension confidence
(extraction, numeral, unit, period). Then **validation** by accounting
identities found on the same page (e.g. revenue − cost of sales = gross
profit; assets = liabilities + equity) → `validated` / `failed` /
`not_checkable`. A **benchmark** compares facts with a known-figures file and
reports exact matches, mismatches and misses — real expected figures live
only in `egx_data/expected/` (private).

## First end-to-end test (synthetic, labelled)

1. A synthetic EGX disclosure (EN + AR) announcing a rights issue for a
   synthetic ISIN is caught; a second poll returns a *corrected* body.
2. The store holds version 1 and version 2; `first_seen_at` is version 1's.
3. The same story arrives from a synthetic RSS feed with an Arabic title
   variant → clustered with the disclosure, not duplicated.
4. The reader extracts the ISIN (check digit valid, `reported_fact`), event
   type `rights_issue`, the subscription price with its unit, and the
   entitlement date written in Arabic-Indic digits; an ambiguous ticker in
   the RSS text is marked `ambiguous`.
5. One `Event` is produced, timestamped at publication, carrying first-seen,
   event and effective times and both source references.

## Stages

1. News core: models, store, EGX disclosure and RSS parsers, versions,
   dedup, health, reader v1, event bridge, the end-to-end test.
2. Filing statements: table → facts, validation, benchmark harness.
3. Activation: a single verified capture from each permitted source, then
   scheduling — after the access verdicts are reviewed.

## Genuine-sample validation — 2026-10-18

One live request to EGX `news-search` (ADR 0046; honest UA; private store
`egx_data/news`): 50 disclosures, 0 rows skipped, all timestamps parsed
(+03:00, Cairo summer time, via zoneinfo), 49 published ISINs all pass the
check digit (33 in the equity listing master). Reader v1.0 on that sample
exposed two real defects, both fixed in v1.1 with synthetic regression tests:

| defect (v1.0) | measured | fix |
|---|---|---|
| "Shareholding Structure" disclosures typed `board_decision` (their form names the board) | 18 of 18 | EGX's own section label is a `reported_fact` and outranks text cues for every specific section; only "General" is classified from text |
| bond coupon declarations typed `cash_dividend` ("Declares Bond Dividends") | 15 of 15 "dividend" titles | `bond_coupon` type subsumes the dividend cue; not bridged as an equity event; equity events need an ISIN in the listing master |

After the fix: 25 events (shareholding 17, insider trade 3, results 2,
board decision 2, general assembly 1); 25 not bridged, each with its reason
(bond coupon 15, no event type 7, ISIN problems 3). No live source is
scheduled.
