> Component design. Where it fits: [`ARCHITECTURE.md`](../../ARCHITECTURE.md) §4; plan: [`ROADMAP.md`](../../ROADMAP.md) R2.

# Filing intelligence — where it goes, and what already exists

**Audit first.** Most of the pipeline the mission describes is already in this
repository under other names. This note records what exists, what is genuinely
missing, and where the missing parts belong — so the new work extends the
architecture rather than shadowing it.

## What already exists

### The fact model — `core.domain.ExtractedFact`

The mission's example JSON is, field for field, a type this repo has had since
August:

| mission field | `ExtractedFact` |
|---|---|
| company | `entity: EntityRef \| None` |
| metric | `label` — *the document's own words, verbatim and untranslated* |
| value | `value: float` |
| currency / unit | `unit: str` (required) |
| period | `effective_date` |
| source_type | `source` (`CBE`, `CAPMAS`, `EGX`, `FRA`) |
| document_id | `document_sha256` — bytes as received |
| source_url | `document_url` |
| page | `page: int`, 1-based as printed, plus `page_label` for when the printed folio differs |
| extraction_method | `extraction_method` — `text_layer`, `ocr`, `table` |
| confidence | `confidence: float`, **not optional and not defaulted** |

It also carries what the mission's example omits and this repo already
insisted on: **three dates**, not two — `effective_date` (the period),
`knowledge_date` (when it became public) and `retrieval_date` (when we
fetched it), because "a document published in March, describing January,
downloaded in August, has three distinct dates".

`citation()` already renders a one-line checkable reference.

**Decision: do not invent a new fact type.** The mission says not to hard-code
its JSON if a better abstraction exists. This is the better abstraction.

### Storage — `core.store.BitemporalStore`

`extracted_facts` exists as a table with every field above plus `ingest_seq`.
`seed_facts` is append-only; `facts_asof(asof, source, label, entity)` reads
back a vintage. A revision is a new row with a later `knowledge_date`, never
an overwrite.

**Decision: no storage work is needed.** Filing facts are `ExtractedFact` rows
in the table that already holds them.

### Document extraction — `packages/pdfreader`

Already the `DocumentSource → Extractor → Page → Block/Table` interface the
mission asks for, under different names:

```
ingest.SourceDocument      sha256, size, producer, creation date, page count
pipeline.read_pdf          orchestration, OCR mode auto/on/off
extract_text.PageText      raw + RTL-normalised text, char count, image count,
                           has_text_layer, looks_scanned, ScriptProfile
extract_tables.ExtractedTable   cells + page coordinates, one CSV per table
ocr.OcrOutcome             per-word mean/min confidence, low-confidence count
manifest.PageRecord        per page: status, languages, tables, ocr_confidence
manifest.PageStatus        OK / OCR_NEEDED / MISSING / ERROR
```

It is deliberately "deterministic, provenance-tracked, **no AI, no network**",
and the OCR layer is already replaceable behind `OcrOutcome`.

**Decision: extend, do not replace.** The financial layer consumes `PageText`
and `ExtractedTable`; `pdf_reader` gains no financial vocabulary.

### The document → facts precedent — `packages/govdata`

`documents.py → parsers/egx_daily.py → facts.py → list[ExtractedFact]`
already turns a parsed EGX daily report into citable facts. That is exactly
the shape the filing work needs, one layer over.

**Decision: mirror this layering.** A filing parser produces `ExtractedFact`s
the same way `facts_from_report` does.

### Reconciliation — already twice built

`egxdata.providers.reconcile_financials.compare` and
`reconcile_market.compare_market` both return a verdict with arithmetic and
**no chosen value** — `Comparison` has `left_value` and `right_value` and no
`value` field, so "a or b" is unrepresentable. Both already classify
`MATCH / MISMATCH / MISSING / UNCOMPARABLE`, handle zero-vs-null, refuse to
compare across periods, and treat a power-of-ten gap as a unit problem rather
than a disagreement.

**Decision: task 10 extends these, it does not start over.** The mission's
`RECONCILED / MINOR_DIFFERENCE / MATERIAL_DIFFERENCE / UNRESOLVED` maps onto
the existing statuses; a filing is simply another observation, distinguished
by `source_type`, never by being silently preferred.

## What is genuinely missing

Three deterministic text components, and one model refinement.

| gap | evidence it is missing |
|---|---|
| **Arabic-Indic numeral normalisation** | `pdf_reader.languages` profiles script and normalises RTL, but has no digit handling at all |
| **Unit-scale recognition** | nothing anywhere parses "EGP million" / "بالألف جنيه"; `unit` is a free string |
| **Period normalisation** | `egxdata.providers.mubasher.classify_period` exists but is provider-shaped and only knows Mubasher's five labels |
| **Multi-dimensional confidence** | `ExtractedFact.confidence` is one float |

The first three are exactly the failures already measured in this repository:

* `EGX_FINANCIAL_PDF_TEST.md` — tesseract returned **0 of 12** figures from a
  real Atlas filing because it transcribed Arabic-Indic figures as Latin
  letters (SYNTHETIC illustration: `٤,٨١٢,٤٥٠` → `E,A)Y,Eoe`).
  Numeral handling is the blocking defect, not a nicety.
* `MUBASHER_PROVIDER.md` — the same figure appears twice, 1,000× apart, in
  one company's data (SYNTHETIC illustration: `1,048,265,390,000` and
  `1,048,265,390`) because the source states no unit.
  Unit scale is the difference between a bank and a rounding error.

## Where the new work goes

A new package, `packages/filings`, between `pdf_reader` and `core`:

```
pdf_reader        bytes  → pages, text, tables, OCR confidence
      ↓
filings           text   → numerals, units, periods, metrics   ← NEW
      ↓
core.domain       ExtractedFact
      ↓
core.store        extracted_facts (bitemporal)
      ↓
reconciliation    filing vs EODHD vs Mubasher vs …
```

**Why a package and not a module in `pdf_reader`.** `pdf_reader`'s contract is
"get the characters out, and say how sure you are". Teaching it what a fiscal
year is would widen that remit and couple document extraction to Egyptian
accounting convention. `govdata` sets the precedent for a domain layer sitting
over the extractor.

**Why not inside `govdata`.** That package is government-document acquisition
— discovery, archive, robots, provenance of *sources*. Company filings arrive
by a different route and the text components are reusable by both.

## What this turn adds

Three deterministic components, offline-tested, with no document parsing yet:

1. `filings.numerals` — Arabic-Indic and Extended Arabic-Indic digits,
   separators, decimals, negatives, parentheses, mixed forms; **returns
   uncertainty rather than a guess** when separators are ambiguous.
2. `filings.units` — currency and scale from Arabic or English declarations,
   with an explicit "not established" outcome.
3. `filings.periods` — `FY/H1/Q3/9M/2025`, Arabic equivalents, and the
   flow-vs-instant distinction ("year ended" is not "as of").

Each answers with a value **and a confidence**, and each is buildable and
testable without a PDF.

## What this turn does NOT change

* `ExtractedFact`, `extracted_facts`, `BitemporalStore` — untouched.
* `FinancialStatement`, the `financials` table, silver/gold financials —
  untouched.
* `pdf_reader` — untouched; no financial vocabulary added.
* Provider protocols, `DailyBarProvider`, `FinancialStatementProvider`,
  `MarketSnapshotProvider` — untouched.
* AskBorsa — remains an isolated discovery client with no provider, per the
  standing rule and `ASKBORSA_API_EVALUATION.md`.

## Confidence: why one number is not enough

The mission asks for separate dimensions, and the PDF test shows why. On the
Atlas filing, OCR reported **66.1% mean confidence on the statement pages** —
which correctly flagged them — while recovering **zero** figures. The average
was dominated by Arabic labels that read perfectly; the digits that failed
were a minority of tokens and their failure was invisible in the mean.

So a single number is not merely coarse, it is *misleading in the direction
that matters*. The proposed split:

| dimension | what lowers it |
|---|---|
| `extraction` | OCR mean confidence, no text layer, a scanned page |
| `numeral` | ambiguous separators, mixed digit systems, presentation forms |
| `unit` | no declaration found, conflicting declarations on one page |
| `period` | a label that could be flow or instant, a non-January fiscal year |
| `metric` | a label matched by synonym rather than exactly |
| `provenance` | no page number, no document digest |

`ExtractedFact.confidence` stays a float for storage compatibility; the
dimensions ride alongside and the stored scalar is their minimum, so a fact is
never more confident than its weakest component.

## Open questions

1. **Where do the dimensions live?** Adding fields to `ExtractedFact` touches
   ADR 0009's evidence unit and the `extracted_facts` schema. A sibling record
   keyed by the fact's digest avoids a migration. Decide before task 9.
2. **Does `note` suffice for the raw/normalised pair?** The mission wants
   `display_value` *and* `normalized_value` retained. `ExtractedFact` has one
   `value`. Options: store the normalised value with the raw in `note`; or add
   fields. This is a real schema question and is deferred.
3. **Whose filings, and under what terms?** EGX's own terms prohibit
   redistribution (ADR 0026). Company filings are the companies'. Acquisition
   route and permitted use need recording per source before collection widens.
4. **Metric identity.** `label` is verbatim and untranslated by design. A
   `metric_id` mapping Arabic and English labels onto one concept is needed
   before facts from two filings can be compared — and it must be a recorded
   mapping with evidence, never a fuzzy match, for the reason `symbols.py`
   gives.

## Statement extraction — built 2026-10-18 (`filings.statements`)

`pdf_reader` artifacts → `StatementFact` per numeric cell under a period
header: verbatim label and cell, page/table/row/column, printed value, scaled
value only when the page declares its scale, period from the header,
`accepted` / `ambiguous` / `rejected` with reasons, and confidence per
dimension (extraction, numeral, unit, period; the fact's confidence is the
minimum). Separator ambiguity is resolved only by evidence elsewhere in the
column (else the table) and the reason says so. Accounting identities
(gross profit; assets = liabilities + equity) mark facts `validated` or
`failed` without changing them. `benchmark` compares with known figures;
`to_extracted_facts` writes only accepted facts and requires the filing's
publication time as `knowledge_date`.

`filings.periods` fix in the same change: a date the label states now wins
over the conventional one (*year ended 30 June 2025* had become 31 December),
instants get their date, and a bare date keeps its end but stays ambiguous —
a page titled "statement of financial position" is the only evidence that
makes it an instant.

**Measured:**

| document | path | tables | benchmark |
|---|---|---|---|
| synthetic statement PDF (tests) | text layer | 1 | 2/2 expected matched, 1 correctly missing; identity checks pass |
| Atlas `344385_1.pdf` (real, scanned) | OCR off | 0 | **0 of 11 matched — all missing** |
| same page 4, tesseract `ara` and `ara+eng` (one-page probe) | OCR | — | 0 of the known figures in the text; 3–4 numeric tokens on the page |

**The scanned path does not work yet, and the reason is measured:** tesseract
does not recognise the Arabic-Indic digits in this copier scan, and
pdfplumber finds no tables without a text layer. Fixing it needs table
reconstruction from OCR word boxes plus digit-level recognition — or a heavier
OCR engine, which conflicts with the resource budget. Text-native filings (the
large-cap norm, `OCR_FREE_FILING_PATH.md`) are the path that works; none is
held locally to benchmark against.
