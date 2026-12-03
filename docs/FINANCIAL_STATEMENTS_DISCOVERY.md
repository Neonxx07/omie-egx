# `financial-statements-filter` — what the real response proves

Captured 2026-09-20 through a real browser on `beta.egx.com.eg`, clean
context, nothing persisted. Saved to `egx_recording/financial_statements/`
(`request.json`, `response.json`, `metadata.json`) — **gitignored**, because
ADR 0026 prohibits redistributing EGX data.

## The headline

**This endpoint is not a structured fundamentals API.** It is a
*disclosure-announcement feed*, and the financial facts are embedded as
**HTML prose** inside a text field. The actual statements are **PDF
attachments**.

None of `revenue`, `COGS`, `gross profit`, `operating profit`, `assets`,
`liabilities`, `equity`, `cash flow` or `EPS` exists as a field. The only
figure reliably present in machine-readable position is *net profit or loss*,
and it is inside a sentence.

## Request

Exactly as the frontend sends it:

```
POST https://beta.egx.com.eg/api/bff/egx/financial-statements-filter
Accept: application/json
Content-Type: application/json
x-egx-bff-request: 1
Referer: https://beta.egx.com.eg/en/media-center?tab=financials
```

```json
{"interval":50,"pageNumber":1,"pageSize":20,"dateFrom":"2026-08-20","dateTo":"2026-09-20"}
```

`searchText` is **not** sent by default, contrary to the earlier guess from
the JS bundle. It is accepted — `"COMI"` returns `totalCount: 0`, so whatever
it matches, it is not the ticker.

## Response

```json
{
  "data": [ ... 14 rows ... ],
  "success": true,
  "message": "Financial statements retrieved successfully",
  "totalCount": 14,
  "pageNumber": 1,
  "pageSize": 20,
  "totalPages": 1
}
```

## Row schema

| Field | Type | Meaning | Nullable | Evidence |
|---|---|---|---|---|
| `code` | int | announcement id; matches the PDF filename stem region | no | `294887`, and `/downloads/Bulletins/344385_1.pdf` |
| `dateStamp` | string | announcement timestamp, no timezone | no | `"2026-09-20T12:18:12"` |
| `heading` | string | English title, includes the Reuters code | no | `"Atlas … (AIFI.CA) Reports 6 Months Standalone Results"` |
| `content` | string | **HTML** carrying the facts and the PDF link | no | see below |
| `headingArabic` | string | Arabic title | no | observed on every row |
| `contentArabic` | string | Arabic HTML, same facts | no | observed on every row |
| `section` | string | `"Finanical Statements"` — EGX's own typo, padded | no | literal, all 14 rows |
| `sectionArabic` | string | `"النشرة الدورية"`, padded | no | literal, all 14 rows |
| `secId` | int | section id, `15` on every observed row | no | constant in sample |
| `material` | null | **unknown.** Null on all 14 rows | yes | never non-null in sample |
| `egx` | int | **unknown.** `0` on all 14 rows | no | constant in sample |

### What is inside `content`

Two distinct announcement shapes, mixed in one feed.

**Shape A — results announcement** (parseable figures):

Figures in this example: SYNTHETIC — not company data; mirrors the EGX
`financial-statements-filter` `content` layout observed 2026-09-20.

```
Company Name : Atlas for Investment & Food Industries<br />
ISIN Code    : EGS071L1C018<br />
Currency     : EGP<br />
F/S Standalone Period : From 01/01/2026 To 30/06/2026<br />
Net Profit   : 134,555<br />
F/S Standalone Period : From 01/01/2025 To 30/06/2025<br />
Net Comparative Loss   : 2,417,093<br />
Audit Status : Reviewed<br />
Source : …<br />
<a href="/downloads/Bulletins/344385_1.pdf">The Financial Statements (2,167 KB)</a>
```

**Shape B — statement attachment** (no figures at all; layout example, identifiers only):

```
Company: Misr Fertilizers Production Company - Mopco <br>
Symbols: EGS39061C014<br>
Reuters: MFPC.CA<br>
Content : <br>
Attached are the financial statements for the fiscal period ending on 30/06/2026 in English.<br>
<a href="/downloads/Bulletins/344376_1.pdf">The Financial Statements in English (2,341 KB)</a>
```

Note the label drift between shapes: `ISIN Code` vs `Symbols`, and `<br />`
vs `<br>`. A parser must handle both.

### What is extractable, and what is not

| wanted | available | how |
|---|---|---|
| company name | **yes** | prose label |
| ISIN | **yes** | `ISIN Code:` or `Symbols:` |
| Reuters code | sometimes | in `heading` as `(AIFI.CA)`, or a `Reuters:` label |
| currency | sometimes | `Currency : EGP`, shape A only |
| period start/end | sometimes | `From dd/mm/yyyy To dd/mm/yyyy`, shape A only |
| comparative period | sometimes | second `F/S Period` line, shape A only |
| **net profit / loss** | sometimes | `Net Profit :` or `Net Loss :` — **sign is in the label, not the number** |
| consolidated vs standalone | sometimes | the word `Standalone` in the label |
| audit status | sometimes | `Audit Status : Reviewed` |
| revenue, COGS, gross/operating profit | **no** | not present |
| assets, liabilities, equity | **no** | not present |
| cash flow | **no** | not present |
| EPS | **no** | not present |

**"Not present" means not present *in this feed*.** Every one of those fields
except operating profit **is** in the attached PDF — confirmed against a real
statement on 2026-09-21, see
[`EGX_FINANCIAL_PDF_TEST.md`](EGX_FINANCIAL_PDF_TEST.md). The fundamentals
are not missing from EGX; they are behind OCR.

**Numbers are thousands-separated strings inside prose** (`134,555`), and
**negatives are expressed by the label** (`Net Loss`), never by a minus sign.
A parser reading the number without the label gets the sign wrong.

## Pagination

Different from `index-since-inception`, and **self-consistent here**:

| request | totalCount | totalPages | rows |
|---|---|---|---|
| size 20, page 1 | 14 | 1 | 14 |
| size 50, page 1 | 15 | 1 | 15 |
| size 50, page 2 | 15 | 1 | **0** |
| size 50, page 3 | 15 | 1 | 0 |

An over-range page returns `success: true` with an empty `data`, not an
error. `ceil(totalCount / pageSize)` agrees with `totalPages` in every
observed case — but one endpoint behaving does not make the metadata
trustworthy project-wide, and the derived count remains the rule.

## Coverage — the limiting finding

`interval` is a days-back window, and **it saturates**:

| request | totalCount | oldest row |
|---|---|---|
| `interval=50` | 14 | 2026-09-13 |
| `interval=200` | **15** | **2026-05-21** |
| `interval=1000` | 15 | 2026-05-21 |
| `interval=5000` | 15 | 2026-05-21 |
| no `interval` | 14 | 2026-09-13 |
| `dateFrom=2000-01-01` | 15 | 2026-05-21 |

A 26-year window returns the same 15 rows as a 4-month one. **There is no
history behind this endpoint** — roughly 15 announcements reaching back about
four months, for an exchange where 200+ companies file quarterly.

## `financial-statements-paged` is unusable

The documented fallback is **rejected by the edge appliance**, even from
inside a working browser session on the same page:

```
HTTP 200, text/html
<html><head><title>Request Rejected</title></head>…
Your support ID is: 4562065021032342924
```

Rejected at the *path* level, not the client level — the same browser context
successfully calls `financial-statements-filter` moments before. It is in the
JS bundle but not served.

## Unknowns

1. **`material`** — null on every observed row. Likely a materiality flag.
2. **`egx`** — `0` on every observed row.
3. **`secId: 15`** — constant; presumably the bulletin section id. Whether
   other values expose more history is unknown and was not probed.
4. **What `searchText` matches.** `"COMI"` returns zero.
5. **Why coverage stops at ~15 rows.** A rolling store, a server cap, or a
   narrow section filter — the response does not say.
6. ~~Whether the PDF filename stem relates to `code`.~~ **Settled — they are
   unrelated.** See below.

## What this means for Phase 2

Structured fundamentals **cannot be built from this endpoint**. The realistic
path is:

```
financial-statements-filter   ->  announcement metadata + PDF URL   (thin, ~4 months)
        +
/downloads/Bulletins/*.pdf    ->  the actual statements             (pdf_reader)
```

OMIE already has `pdf_reader` — deterministic, provenance-tracked PDF
extraction, built in August and never yet pointed at a financial statement.
That is the component this work hands the next phase.

**Not yet done, and not to be claimed:** no dataset has been collected,
normalized, validated or written to Parquet. No `bronze/financial_statements`
or `silver/financial_statements` exists, and no Pandera schema was written,
because the fields to validate are not the ones the endpoint returns.

## The announcement code is not the PDF filename — settled

Checked across all 14 captured rows on 2026-09-21. **The announcement `code`
and the attachment's filename stem never match, on any row:**

| `code` | attachment stem | equal? |
|---|---|---|
| 294887 | 344385 | no |
| 294870 | 344376 | no |
| 294845 | 344360 | no |
| 294844 | 344048 | no |
| … | … | no, 14 of 14 |

The two id spaces are independent, and the offset is not constant (294887 →
344385 differs by 49,498; 294844 → 344048 by 49,204). Worse, **one
announcement can carry several PDFs** — `code: 294612` links
`344080_1.pdf`, `344080_2.pdf` and `344080_3.pdf`.

**The rule:** never construct an attachment path from `code`. Parse the
`href` out of the `content` HTML and follow it. The evidence model keeps both
independently:

```
announcement_code   <- row.code          (the announcement's identity)
attachment_url      <- href in content   (one row may have several)
```

## The attachments cannot be fetched *from this environment*

**Superseded in part on 2026-09-21: the operator obtained
`344385_1.pdf` directly, and it has been through `pdf_reader` —
see [`EGX_FINANCIAL_PDF_TEST.md`](EGX_FINANCIAL_PDF_TEST.md). The
automated route below is still closed; the operator route works.**

Following the href verbatim, on 2026-09-21:

| host | client | result |
|---|---|---|
| `beta.egx.com.eg` | curl, descriptive User-Agent | `404`, Next.js HTML |
| `beta.egx.com.eg` | real browser, live session with cookies | `404`, Next.js HTML |
| `www.egx.com.eg` | curl, descriptive User-Agent | **connection reset** |
| `www.egx.com.eg` | real browser (Chromium) | **connection reset** |

The bulletins are served by the legacy host, which resets this network's
connections. `docs/data-sources/egx-webservice.md` already recorded that
behaviour for command-line clients; it is now confirmed for a real browser
too. The beta host serves the announcement metadata but **not** the
attachments its own HTML links to.

No User-Agent was masked and nothing was done to get past the reset — ADR
0026 forbids it.

**The Phase 2 blocker has moved.** One statement is now in hand and has been
through `pdf_reader`. The result: the document is a **photocopier scan with
no text layer**, so the pipeline extracted zero characters from 31 pages, and
**OCR is not installed in this environment**. Acquisition is no longer the
blocker; Arabic OCR is. Full result:
[`EGX_FINANCIAL_PDF_TEST.md`](EGX_FINANCIAL_PDF_TEST.md).
