# `pdf_reader` against one real EGX financial statement

> **Figures: SYNTHETIC — not company data; mirrors the EGX filing layout
> observed 2026-09-21.** For open-source release (2026-10-18) every
> financial-statement figure read from `344385_1.pdf`, and the matching EGX
> announcement figures, was replaced with a deterministic synthetic value. The
> synthetic set keeps every property the findings depend on: the same twelve
> fields, whole-EGP units, Eastern Arabic-Indic digits with comma grouping,
> parenthesised negatives, a four-column income statement, and the same five
> internal cross-foots, which still balance. The OCR garbles quoted are
> synthetic illustrations of the observed failure pattern (unstable
> glyph-to-Latin mapping). Run measurements — page counts, character counts,
> confidences, configurations, hashes, file sizes — are not company figures and
> are unchanged. The original readings stay in the operator's gitignored
> evidence store.

**Verdict: OCR reads the Arabic words and cannot read the Arabic numbers.
All 31 pages were recovered as text; *zero of twelve* financial figures
survived. The blocker is digit recognition.**

Two runs are recorded here, in order:

| run | OCR | result |
|---|---|---|
| **1 — baseline** | not installed | 0 of 31 pages produced a character |
| **2 — with OCR** | tesseract 5.5.3, `ara+eng`, 300 dpi | 31 of 31 pages `OK`, 55,170 characters, **0 of 12 figures recoverable** |

This is a capability test, not an ingestion. No schema was designed, no table
was created, and the warehouse is untouched.

## The document

| | |
|---|---|
| file | `egx_data/raw/financial_statements/344385_1.pdf` (gitignored) |
| source | `https://www.egx.com.eg/downloads/Bulletins/344385_1.pdf` |
| how it got here | fetched by the operator — this host resets automated clients, see `EGX_ENDPOINT_INVENTORY.md` |
| sha256 | `7ee008bab6d2418e3f7210f614a73332a5abe50fd013f6d3b954ef6c7e57ec8c` |
| size | 2,218,498 bytes — **exactly the "(2,167 KB)" the announcement advertised** |
| issuer | شركة أطلس للاستثمار والصناعات الغذائية — Atlas for Investment & Food Industries |
| announcement | `code: 294887`, ISIN `EGS071L1C018` |

The size match is the first corroboration that the attachment link in
`financial-statements-filter` resolves to the document it claims to.

## Run 1 — baseline, before OCR was installed

```
$ python -m pdf_reader egx_data/raw/financial_statements/344385_1.pdf \
      --out egx_data/bronze/financial_statements/344385_1 --ocr auto

✓ 31 pages | ✓ text on 0 pages | ⚠ OCR needed on 31 | ✓ 0 tables | ✓ 0 errors
```

Output: `egx_data/bronze/financial_statements/344385_1/` —
`manifest.json`, `document.json`, `original.pdf.sha256`. No text files, no
table CSVs, because there were none to write.

| page status | count |
|---|---|
| `OK` | 0 |
| `OCR_NEEDED` | 0 |
| `MISSING` | **31** |
| `ERROR` | 0 |

Every page is `MISSING`, each with the same recorded reason: `pytesseract is
not installed`. The status is `MISSING` rather than `OCR_NEEDED` because OCR
was *requested* (`--ocr auto`) and could not run — the component distinguishes
"nobody looked" from "we tried and had no engine", and this is the second.

**The pipeline did not fail.** It did the one thing that matters in an
evidence-first system: it refused to produce text it did not have, and said
why, per page.

## Run 2 — with OCR installed

`tesseract 5.5.3` with the `ara` pack, `pytesseract 0.3.13`:

```
$ python -m pdf_reader egx_data/raw/financial_statements/344385_1.pdf \
      --out egx_data/bronze/financial_statements/344385_1_ocr --ocr on

✓ 31 pages | ✓ text on 0 pages | ✓ OCR needed on 0 | ✓ OCR recovered 31 | ✓ 0 tables | ✓ 0 errors
⚠ low-confidence OCR on 8 page(s): [4, 5, 6, 7, 8, 20, 23, 26]
```

All 31 pages `OK`, 55,170 characters, 9,367 words. `has_text_layer` stays
`false` on every page — correctly, since the characters came from a machine
guessing at pixels.

### Confidence, and where it falls

| | mean confidence |
|---|---|
| overall | **79.4%** |
| **statement pages (4–8)** | **66.1%** |
| every other page | 81.9% |
| best page | 89.0% (page 18, a prose note) |
| worst page | 63.3% (page 26, a numeric note) |
| pages ≥ 90% | **none** |
| pages below the 70% suspect threshold | **8** |

**The eight flagged pages are `[4, 5, 6, 7, 8, 20, 23, 26]`.** Pages 4–8 are
the five financial statements. Page 20 is the fixed-assets matrix. The
component flagged precisely the pages the fundamentals live on, and it did so
without being told which those were — the confidence signal works.

The pattern is exact: **prose reads at 85–89%, numeric tables read at 63–69%.**

### The measurement that matters: zero figures recovered

Confidence is a proxy. The real test is whether the digits are right, and
ground truth exists — the figures read visually from the same pages.

**0 of 12 ground-truth figures appear anywhere in 55,170 characters of OCR
output**, searched as both Western and Arabic-Indic digits:

| figure | value | in OCR output? |
|---|---|---|
| revenue | 4,812,450 | no |
| cost of sales | 3,027,450 | no |
| gross profit | 1,785,000 | no |
| admin expenses | 4,316,920 | no |
| finance income | 2,471,305 | no |
| profit before tax | 135,785 | no |
| net profit | 134,555 | no |
| total assets | 195,920,188 | no |
| total liabilities | 117,604,282 | no |
| total equity | 78,315,906 | no |
| cash at end | 8,744,635 | no |
| comparative loss | 2,417,093 | no |

### The failure mode

**Eastern Arabic-Indic digits are transcribed as Latin letters.** From the
income statement, revenue `٤,٨١٢,٤٥٠`:

```
E,A)Y,Eoe          <- one column
E,AN V,E0 o         <- the same number, adjacent column
```

Net profit `١٣٤,٥٥٥` became `NYE,oo0`; the comparative loss `٢,٤١٧,٠٩٣`
became `(v,ENV, + 9Y)`.

**The mapping is not stable.** The same glyph becomes different Latin
characters in different columns, so it cannot be undone with a substitution
table. Only 310 Arabic-Indic digit characters survive in the whole document,
against 1,155 Latin ones that are mostly misreadings.

Meanwhile **the Arabic labels come through nearly perfectly**:
`صافي المبيعات / الإيرادات`, `تكلفة المبيعات`, `مجمل الربح`,
`صافي الربح (الخسارة) قبل ضرائب الدخل` are all exact; `ضريبة الدخل` lost one
letter (`ضريية`). The row names are extractable. The numbers beside them are
not. That is precisely backwards from what a fundamentals pipeline needs.

### It is not a tuning problem

Page 5 re-run under **18 configurations** — 300 / 400 / 600 dpi × `ara+eng`,
`ara`, `eng` × psm 3, 4, 6:

**Every configuration recovered 0 of 7 figures.** Higher DPI raised the count
of surviving Arabic-Indic characters (5 → 24) without recovering a single
complete number. Recorded in
`egx_data/bronze/financial_statements/344385_1_ocr/digit_recovery_test.json`.

## The fifteen questions

| # | question | answer |
|---|---|---|
| 1 | page count | **31** |
| 2 | text layer | **none** — 0 characters across all 31 pages |
| 3 | language | **Arabic**, with English on the auditor's letterhead. After OCR, `languages_detected` is `ar,en` on 30 of 31 pages and `ar` on page 1 |
| 4 | tables detected | **0** — pdfplumber finds tables from text and ruling lines; this document has neither |
| 5 | OCR required | **yes, for 100% of pages** |
| 6 | OCR available | **now yes** — `tesseract 5.5.3` + `ara` pack, `pytesseract 0.3.13`. It runs, and it cannot read the numerals |
| 7 | statement types | **all five, plus notes** — see below |
| 8 | reporting period | six months ended **2026-06-30** |
| 9 | comparative periods | **three in the income statement**, one elsewhere — see below |
| 10 | currency | **EGP** (جنيه مصري), stated in every column header |
| 11 | units | **whole pounds** — no thousands or millions scaling anywhere |
| 12 | extractable fields | see [the twelve-field table](#12-can-the-fields-be-extracted) |
| 13 | page-level provenance | **yes, and it works** — see below |
| 14 | extraction confidence | **79.4% overall, 66.1% on the five statement pages**, no page above 89%; 8 pages flagged suspect — and even so, **0 of 12 figures recovered** |
| 15 | problems | see [Problems](#15-problems) |

## Why it has no text layer

Not a guess — the PDF says so:

| evidence | value |
|---|---|
| `Creator` | **`Canon iR-ADV 4051 PDF`** |
| `Producer` | `Adobe PSL 1.1e for Canon` |
| `CreationDate` | 2026-09-17 (two days before the auditor signed, three before EGX published) |
| characters, all 31 pages | **0** |
| embedded images | **120** (3–9 per page), `DeviceGray` and `DeviceRGB` |
| vector rects / lines | **0** |

A Canon iR-ADV 4051 is an office multifunction copier. This document is
**paper, photographed**. Every figure in it is pixels. The
`looks_scanned` flag is `true` on all 31 pages, which is exactly the
signal that flag exists to raise.

Two pages are **landscape** (PDF pages 7 and 20) — the changes-in-equity
statement and the fixed-assets note, both wide matrices.

## 7–11. What the document actually contains

**Source of this section: a person reading rendered page images. Not
`pdf_reader`.** It is recorded so the gap between "what the pipeline got"
(nothing) and "what is in the document" (a complete interim report) can be
measured. Saved as
`egx_data/bronze/financial_statements/344385_1/visual_reading_NOT_PIPELINE.json`,
named so that nothing mistakes it for extraction output.

### Statements present

| PDF page | printed folio | statement |
|---|---|---|
| 1 | — | title page |
| 3 | — | limited review report (Aly Saad Zaghloul El-Maazawy & Co) |
| 4 | 1 | **Separate statement of financial position** |
| 5 | 2 | **Separate income statement** |
| 6 | 3 | **Separate statement of comprehensive income** |
| 7 | 4 | **Separate statement of changes in equity** (landscape) |
| 8 | 5 | **Separate statement of cash flows** |
| 9–31 | 6–28 | **Notes 1–28** |

Note the offset: **PDF page = printed folio + 3**. Any citation must say which
numbering it means. `pdf_reader`'s `page` field is the PDF index.

### Periods

| statement | period | comparatives |
|---|---|---|
| income / comprehensive income | 6M to 2026-06-30 | **3M to 2026-06-30, 6M to 2025-06-30, 3M to 2025-06-30** — four columns |
| financial position | as at 2026-06-30 | as at **2025-12-31** |
| cash flows | 6M to 2026-06-30 | 6M to **2025-06-30** |
| changes in equity | 6M to 2026-06-30 | opening balances from 2024-12-31 |

The income statement carrying **both** a six-month and a three-month column
for **both** years is the single most important structural fact here. A
parser that grabs "the first number on the revenue row" gets a quarter when it
wanted a half-year, or vice versa, and nothing about the number itself says
which.

### Currency, units, numerals

EGP, stated per column. **Whole pounds — no scaling.** Figures are written in
**Eastern Arabic-Indic numerals** (`١٩٥,٩٢٠,١٨٨`) with Western comma
separators, and negatives in **parentheses**, not with a minus sign.

### The review is qualified

The report is a **limited review**, not an audit, and its conclusion is
**qualified** (`الاستنتاج المتحفظ`) on three points (details not reproduced:
filing content). What matters here is that a qualified conclusion is a field
the extractor must capture alongside the figures.

Any fundamentals pipeline must carry this. A qualified interim review is a
different evidentiary object from an audited annual, and a number lifted out
of one without the qualification attached is a misleading number.

## 12. Can the fields be extracted?

Two columns, because they answer different questions: is the field **in the
document**, and can `pdf_reader` **get** it today.

| field | present in the PDF? | extractable by `pdf_reader` today? |
|---|---|---|
| revenue | **yes** — 4,812,450 (6M 2026) | **no** |
| cost of sales | **yes** — (3,027,450) | **no** |
| gross profit | **yes** — 1,785,000 | **no** |
| operating profit | **no — not presented as a line** | no |
| net profit / loss | **yes** — 134,555 | **no** |
| total assets | **yes** — 195,920,188 | **no** |
| total liabilities | **yes** — 117,604,282 | **no** |
| total equity | **yes** — 78,315,906 | **no** |
| cash flow | **yes** — full statement, operating (33,416,780), investing (2,745,000), financing 42,000,000 | **no** |
| EPS | **yes** — 0.0001 | **no** |

**Every "no" in the right-hand column survived the OCR run.** The cause has
changed but the answer has not: in run 1 there was no text; in run 2 there is
text, the row labels are correct, and **not one figure is.** These are not
parsing or layout difficulties — the digits themselves do not come back.

**This corrects a claim in `FINANCIAL_STATEMENTS_DISCOVERY.md`.** That
document says revenue, COGS, gross profit and EPS "do not exist". That is
true of the **API**, and it is what the announcement feed shows. It is
**not** true of the statements themselves: the PDF has all of them, plus a
full cash-flow statement. The fundamentals are there. They are behind OCR,
not absent.

**`operating profit` is the one genuine absence.** The income statement goes
gross profit → admin expenses → finance income → other income → pre-tax. No
operating line. It could be *derived* (1,785,000 − 4,316,920 = −2,531,920),
but deriving is not extracting, and a derived figure must never be stored as
if it were reported.

### Corroboration that the reading is right

Five internal checks, all passing:

| check | result |
|---|---|
| balance sheet balances | equity 78,315,906 + liabilities 117,604,282 = assets **195,920,188** ✓ |
| income statement foots | 1,785,000 − 4,316,920 + 2,471,305 + 196,400 = 135,785; − 1,230 tax = **134,555** ✓ |
| cash flow foots | −33,416,780 − 2,745,000 + 42,000,000 = 5,838,220; + opening 2,906,415 = **8,744,635** ✓ |
| cash ties to balance sheet | closing cash **8,744,635** = balance-sheet cash ✓ |
| equity statement ties | closing equity **78,315,906** = balance-sheet equity ✓ |

And one external check, which is the useful one:

**The PDF's net profit 134,555 and its 2025 comparative loss 2,417,093 are
byte-for-byte the `Net Profit` and `Net Comparative Loss` figures in the
`financial-statements-filter` announcement row.** The announcement feed and
the attachment agree. That is the first evidence that the two sources can be
reconciled at all — and it means the feed's single prose figure can serve as a
**check digit** on whatever OCR eventually produces.

## 13. Page-level provenance

Present and working, independent of the extraction failing:

- **`sha256` of the source**, in `manifest.json`, `document.json` and a
  standalone `original.pdf.sha256`.
- **Per-page records** — `page`, `has_text_layer`, `char_count`,
  `image_count`, `tables_found`, `looks_scanned`, `status`, `error`.
- **Tool versions pinned in the output**: `pdfplumber 0.11.10`,
  `pypdfium2 5.13.0`, `pillow 12.3.0`, and honestly
  `pytesseract: "not installed"`, `tesseract: "unavailable"`.
- **Page accounting is verified** — the manifest asserts every page landed in
  exactly one status bucket.
- The input file was **not modified**.

**What does not exist yet is sub-page provenance.** The unit is the page. A
number on PDF page 4 can be cited as "page 4 of this sha256", not as "this
bounding box on page 4". For a 31-page scan where page 4 holds forty figures,
page-level is not enough to tie one fact to one location. Tesseract emits
per-word bounding boxes and `ocr.py` already parses its output; carrying those
through to the record is a known, bounded piece of work, not a redesign.

## 14. Extraction confidence

Present and informative after run 2: **79.4% overall, 66.1% across the five
statement pages, nothing above 89%**, 8 pages flagged below the 70%
threshold — and the flagged set is almost exactly the set of pages that
carry figures.

**The threshold is right but not sufficient.** A 66% mean flags the page,
which is correct behaviour. What it does not convey is that figure recovery
at 66% is not "degraded" but **zero**. Mean word confidence is computed over
all words, and this document's words are mostly Arabic labels that read well;
the digits that fail are a minority of tokens and their failure is invisible
in the average.

For this document class, confidence is a useful *alarm* and a misleading
*quality estimate*. Any downstream rule of the form "accept pages above N%"
would accept pages whose numbers are entirely wrong.

## 15. Problems

1. **~~OCR is not installed~~ — installed, and it does not solve the
   problem.** tesseract 5.5.3 with the `ara` pack reads the Arabic prose well
   and the Arabic-Indic digits not at all.
2. **Eastern Arabic-Indic numerals are the blocker.** `١٩٥,٩٢٠,١٨٨` comes
   back as Latin letters, inconsistently, so there is nothing to normalise —
   the information is destroyed at recognition time, not at parsing time.
3. **Confidence understates numeric failure.** 66% mean on a statement page
   corresponds to 0% figure recovery, because the average is dominated by
   labels that read correctly.
4. **Parenthesised negatives.** `(3,027,450)` is −3,027,450. Same trap as the
   announcement feed's `Net Loss` label, in a different disguise.
5. **Four-column income statement.** 6M and 3M for two years. Column identity
   must come from the header, and the header is Arabic prose in a scan.
6. **No ruling lines.** Columns are held apart by whitespace alone, so table
   reconstruction will have to come from OCR word coordinates, not from
   pdfplumber's line-based table finder — which is why `tables_found` is 0 and
   would likely stay low even with a text layer.
7. **Two landscape pages** (7 and 20) in a portrait document. Rendering and
   column logic must not assume one orientation.
8. **PDF page ≠ printed folio** (offset 3). A citation that does not say
   which is ambiguous.
9. **One announcement can carry several PDFs.** `code: 294612` links three.
   This test covers one file of one announcement.

## What this test settles, and what it does not

**Settled:**

- The attachment link in `financial-statements-filter` resolves to the real
  statements, and the size matches what the feed advertises.
- EGX interim statements — at least this one — are **scanned images**, so any
  fundamentals pipeline is an **OCR pipeline**. This is not a parsing problem.
- `pdf_reader` behaves correctly in both runs: it failed loudly and per page
  when it had no engine, and when it did have one it recorded the confidence
  that flags these pages as unreliable. It never invented text.
- **Arabic OCR is not sufficient for EGX statements.** tesseract 5.5.3 with
  the `ara` pack, across 18 configurations, recovered **not one** of twelve
  figures. The labels are readable; the numerals are not.
- The statements contain revenue, COGS, gross profit, EPS and a full cash-flow
  statement — the fields the API lacks. The earlier "these do not exist"
  finding applies to the feed, not to the filings.
- The feed's prose net-profit figure reconciles exactly with the statement,
  giving a free cross-check on future OCR output.

**Not settled — and not to be claimed:**

- Whether *any* engine can read these numerals. Only tesseract has been
  tried, across 18 configurations. A model with stronger Arabic-Indic digit
  support, or a digit-specialised pass over cropped number columns, is
  untested.
- Whether tables can be reconstructed from OCR coordinates. Moot until the
  digits are legible.
- Whether other issuers' statements are text-native. **n = 1.** One copier
  scan does not establish a document class; the next statement may well carry
  a text layer.
- Any figure in this document as an OMIE fact. Nothing here is ingested.

## Next step

That measurement is done, and it came back negative. The open question is no
longer "can we read the PDF" but **"can any engine read Eastern Arabic-Indic
digits off a copier scan"**. Three candidates, cheapest first:

1. **A digit-specialised second pass.** Crop the numeric columns and re-run
   with `tessedit_char_whitelist` restricted to `٠١٢٣٤٥٦٧٨٩,()` — narrowing
   the character set is the standard remedy when a general model maps digits
   onto letters. Small, bounded, and testable against the same ground truth.
2. **A different engine.** Anything with stronger Arabic-Indic numeral
   support. The evaluation harness now exists: twelve known figures on five
   known pages.
3. **Accept the announcement feed as the only machine-readable source**, which
   means net profit and nothing else — and no fundamentals from EGX without a
   licensed vendor.

**Do not design the financial schema until one of these clears.** Ground
truth for scoring any attempt is
`egx_data/bronze/financial_statements/344385_1/visual_reading_NOT_PIPELINE.json`.

One thing worth keeping: the announcement feed's net-profit figure
reconciles exactly with the statement, so whatever engine is tried has a free
check digit to be scored against.
