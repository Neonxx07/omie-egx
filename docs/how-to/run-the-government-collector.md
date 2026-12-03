# Running the government-document collector

Discovers documents on a source's listing pages, downloads the ones it has not
seen, and records provenance for every one. It does not extract, parse, OCR or
interpret anything — Phase 1 acquires and accounts for files, nothing more.

## One command

```bash
uv run omie ingest --source fra --listing-url "https://.../reports-page"
```

`--listing-url` is repeatable and **required**. The collector requests no path
it was not given: it does not guess, crawl, or follow links off the source's
own host.

Other options:

| flag | default | meaning |
|---|---|---|
| `--archive DIR` | `data/gov` | where documents, metadata and failures go |
| `--min-interval SECONDS` | `2.0` | delay between requests; **2.0 is a floor and cannot be lowered** |

## Access

No access policy is needed (ADR 0055): `omie ingest --source fra --listing-url …`
collects from the listing page you give it. A refused request is recorded and
skipped.

## What it writes

```
data/gov/
├── raw/<source>/           the bytes, unchanged, named <sha256[:16]>_<filename>
├── metadata/
│   ├── download_log.jsonl  append-only, one line per document per run
│   └── <source>/           one JSON sidecar per document URL
└── failed/<source>/        one JSON per failed attempt, with the reason
```

Separate on purpose: mixing failures in with documents makes "how many
documents do I have" unanswerable, and the point of recording a failure is
that it is *not* a document.

Every record carries: source, URL, discovery time, download time, publication
date (when the source states one), original filename, SHA-256, content length,
content type, ETag and Last-Modified.

## How it decides what is new

Three checks, cheapest first:

1. **Known URL → skipped without fetching.** Costs the source nothing.
2. **Known SHA-256 at a different URL → recorded as `duplicate_content`,
   bytes not written twice.** Regulators re-publish the same PDF under dated
   and mirrored paths constantly; without this, an archive of 500 files does
   not mean 500 documents.
3. **Otherwise → downloaded, hashed, stored.**

"Already seen" is rebuilt from the log on every start, so a collector run
twice reaches the same conclusion the second time.

## Failures

A document that cannot be fetched gets a record with a reason, in `failed/`.
Never a substituted value, never a silent omission — gaps are data.

Failures do **not** mark a URL as known, so a transient failure is retried on
the next run rather than becoming a permanent hole.

If a discovered document ever fails to produce exactly one record, the run
raises `IngestionIncomplete` rather than returning a shorter archive and
reporting success (ADR 0034).

## Adding a source

1. Build the source (reuse `HtmlListingSource` if the source lists documents
   as links on a page), or implement the `DocumentSource` protocol.
2. Register it in `BUILDERS` in `govdata/cli.py`.
3. **Establish its terms and access position, then record an `AccessPolicy`**
   in `govdata/access.py` with the evidence. Without one, collection is
   refused — there is no permissive default.

## Running the tests

```bash
uv run pytest packages/govdata -q
uv run mypy
```

The suite uses an injected fetcher and makes **no network requests**, so it
runs offline and does not depend on any institution's uptime.

---

# Parsing an EGX Daily Report you already hold

```bash
uv run omie parse-report path/to/DiscDoc_ID….pdf --out data/egx_reports
```

Writes `egx_daily_<trading-date>.json` and `egx_daily_<trading-date>_stocks.csv`.
Exits non-zero if the turnover reconciliation fails, so a bad parse cannot be
mistaken for a good one by a script that only checks the command ran.

**This reads a local file. It makes no network request**, and it is not a way
around the collection block in `../data-sources/egx.md`. The records it
produces are derived from an EGX document; reproducing, creating derivative
works from, and distributing that content are prohibited by EGX's terms. What
you do with the output locally is the operator's call; publishing it is not.

## Why it does not use page numbers

The report's printed page numbers are not the PDF's page indices. There is a
cover and a contents page in front, printed "Page 8" appears on two
consecutive PDF pages, and the annexes span many pages with no printed number.
In the 2026-08-24 issue Annex 5 runs across PDF indices 16–24.

So sections are found by their own sub-heading text and their tables' header
cells. Note that the numbered banners ("Market Indices", "Annex(5)") are
**images** — `extract_text` never returns them, so any rule keyed on those
silently never matches.

## Why it does not use column positions

Annex 5 has **24 columns**. Positionally, index 2 is the currency code and
index 7 is the 52-week low — so a parser that guesses `open` at 2 and `close`
at 7 does not crash, it emits plausible wrong prices. Columns are mapped from
the header row's text.

## The two checks

**Row accounting.** Every table row is accepted or explicitly rejected with a
rule and its content (ADR 0034). A dropped row raises rather than shrinking
the output.

**Turnover reconciliation.** Parsed per-security turnover is compared with the
total the report states for itself in Annex 2. On 2026-08-24 the
parsed and stated totals were 2 EGP apart on a total of several billion
(figures withheld; ADR 0046 condition 2). This is the check that matters: dropping rows, double-counting a
continuation page, or reading the wrong column all move this number, and none
of them move a row count.

## Known gaps

- **Arabic OTC Deals rows are not parsed.** In Annex 9 the RTL text and the
  numerals interleave under extraction (`"بريميير للاستثمار السياحى و 12759 1"`),
  and no reliable column order survives. Left unparsed rather than guessed at.
- **Corporate actions, investor flows and the sector table are not parsed
  yet.** The dividend and capital-increase figures on report page 7 are charts,
  not tables, so the numbers are in the drawing layer.
