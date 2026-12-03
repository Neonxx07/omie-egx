# Financial-document extraction and normalisation: recommended design (2026-10-30)

**Method:**
* Read-only; nothing installed in the project.
* Experiments ran in throwaway environments on **synthetic** inputs (session
  scratchpad, `scripts/`).
* Licences come from GitHub's SPDX field, PyPI or Hugging Face, checked
  with `license_gate.evaluate`.

## Five findings that change the plan

1. **The scanned path is fixable, and the fix passes the licence gate.** On
   a synthetic copier-style Arabic page (12 lines, 24 Arabic-Indic figures,
   blurred, 0.6° skew):
   * Tesseract `ara`: **0/24** on every setting (reproduces the Atlas
     0/11).
   * RapidOCR (Apache-2.0) with the PP-OCRv5 Arabic recogniser on
     onnxruntime: **23/24**.
   * RapidOCR + onnxruntime + img2table install as 27 packages; **all pass
     the gate**.
2. **OCR loses signs.** RapidOCR dropped the parentheses on **6 of 7
   negative figures**. `statements.validate()` combines values by absolute
   value, so a lost sign passes every identity check. Sign recovery needs
   its own check.
3. **A bug in `filings.numerals.parse_number`.**
   * With the U+066C Arabic thousands separator, group sizes are not
     checked: `'12٬3'` → 123 and `'١٥٨٩٬٢٤'` → 158924, both at
     confidence 1.0. OCR produced exactly that shape.
   * `'1589,24'` is accepted as decimal 1589.24 "by elimination" (0.8),
     which is wrong when its column uses comma grouping.
   * Fix: apply `_well_grouped` to U+066C; resolve with column consensus.
4. **Arabic visual order can be fixed without any bidi library.**
   * pdfplumber 0.11.10's `extract_text(char_dir="rtl",
     char_dir_render="ltr")`, plus reversing digit runs and swapping `()`,
     gave 4/4 correct lines on a synthetic visual-order PDF: scale header
     `بالألف جنيه مصري`, a total, a parenthesised negative, a note
     number.
   * PyICU's inverse bidi also got 4/4; usable as a test oracle.
   * Untested hypothesis: the doubled-alif `بااللف` artefact comes from
     reversing a *string* after ligature expansion. Sorting char objects
     should avoid it.
5. **Three OCR stacks are blocked through `python-bidi` (LGPL), not their
   own licences.**
   * EasyOCR hard-requires it.
   * The PaddleOCR install also pulls `crc32c` (LGPL) and `ujson`
     ("BSD-3 AND TCL").
   * RapidOCR's Arabic recogniser raises at runtime without it.
   * Options: an owner decision on LGPL (open in the register), **or** call
     onnxruntime directly with the Apache-2.0 Paddle Arabic ONNX model and
     do OMIE's own decoding and visual-order handling (finding 4 shows that
     is feasible).

## Architecture

**Stage 0 — Acquisition.** Extend the `pdf_reader.ingest` pattern to every
format:
* immutable raw file + SHA-256;
* `knowledge_date` (EGX announcement time), `retrieval_date`,
  `publication_date`;
* announcement code, URL;
* one `document` row per hash: format, issuer, language, creator, text
  layer.

**Stage 1 — Layout per format.** Output is cells with geometry, never
numbers.
* **Text-native PDF:** pdfplumber plus a **column-consensus extractor**:
  * right-align numeric tokens and cluster them into columns;
  * the label is the RTL-ordered remainder;
  * header rows give the periods;
  * every cell keeps page, bbox and raw glyphs;
  * no dependence on ruling lines.
* **Scanned PDF:**
  * pypdfium2 at 300 dpi; img2table finds the grid; OCR per cell, with
    confidence;
  * sign detected separately (parentheses in a widened box, or a minus),
    else `sign=unknown`, **never positive by default**.
* **Excel:**
  * `openpyxl` reads value, `number_format` and coordinate;
  * a `#,##0,` format *displays* thousands, so scale is never inferred from
    display;
  * formulas: cached value plus the formula, never evaluated;
  * `.xls` via `xlrd`.
* **HTML disclosures:** lxml. `financial-statements-filter` content gives an
  independent net-profit cross-check plus standalone flag, period and audit
  status (unit unstated, so corroboration only).
* **XBRL:** none in Egypt yet. Keep the concept model XBRL-shaped (Arelle
  later).

**Stage 2 — Interpretation** (extend `packages/filings`):
* `numerals`: the fixes in finding 3, plus column-level separator
  consensus.
* `units`: a scale declared anywhere in the document can be used, with
  confidence by distance. Arabic scale variants. An Arabic declaration
  covers an English twin only when both files belong to the same
  announcement.
* `periods`: `months_covered` (as SEC FSDS `qtrs`), so standalone vs
  cumulative is stored, not inferred.
* Add `entity_scope` (consolidated / standalone) and `presentation`
  (as-printed sign, `negating`).

**Stage 3 — Concepts** (new `filings.concepts`):
* Three OMIE templates:
  * non-financial;
  * **bank** (net interest income, ECL provisions, loans, deposits,
    capital; CBE rules, IFRS 9-based since 2019);
  * **insurer** (EAS 50 ≈ IFRS 17; effective date inconsistent in sources).
* An Arabic + English synonym dictionary with `label_key` folding, and a
  statement/parent hierarchy for subtotals.
* **An unmatched label stays a raw line item; no fuzzy auto-mapping.**
* Egypt has not adopted IFRS (EAS are IFRS-based). A nullable `ifrs_ref`
  is fine; do not ship IFRS taxonomy files (licence terms).

**Stage 4 — Validation gates.** They mark facts; they never change values.
* A (per table): assets = liabilities + equity; subtotal = sum of children;
  gross profit = revenue − COGS, **sign-aware**.
* B (cross-statement): net profit in the income statement = cash-flow
  starting line = movement in retained earnings; closing cash matches.
* C (cross-period): 9M + Q4 = FY. A derived Q4 is flagged `derived` with
  lineage, never stored as reported.
* D (cross-document): HTML net profit; Mubasher (corroboration); Arabic vs
  English twin.
* E (OCR only): an OCR figure is `accepted` **only if it takes part in a
  passing identity**, otherwise `quarantined`. This is the enforceable form
  of "never invent".

**Stage 5 — Store** (extend `core.store`, bitemporal):
* `extracted_facts` stays the atomic, append-only layer. It gains: bbox,
  table/row/col, raw_cell, concept, period_start/end, months_covered,
  entity_scope, scale, currency, status, check_ids, extractor_version,
  model_sha256, announcement_code.
* `financials` becomes a view over accepted facts.
* A restatement is a new document with a later knowledge date. The
  comparative column in a later report is a new observation of the old
  period (as SEC `prevrpt`); any difference is a `restatement` event.
* **Every fact is either traceable to (sha256, page, bbox, raw_cell) or
  `derived` with lineage.** This is a schema CHECK plus a test. No default
  scale, no default sign, nothing interpolated.

## Licences

| item | licence | gate | recommendation |
|---|---|---|---|
| pdfplumber, pdfminer.six | MIT | PASS | keep; add column consensus and RTL char ordering |
| PyMuPDF | AGPL-3.0 | REJECT | stays rejected |
| Camelot 2.0 | MIT | PASS | stays declined (consensus + identity gates beat self-graded confidence) |
| tabula-py | MIT (needs Java) | PASS | decline |
| **img2table 2.0** | MIT | PASS | **adopt for scanned grids** |
| **RapidOCR 3.10 + onnxruntime** | Apache-2.0 / MIT | PASS (27-package install clean) | **adopt; Arabic path needs `python-bidi` or OMIE's own decoder** |
| PP-OCRv5 Arabic weights | Apache-2.0 (HF) | — | OK; RapidAI's ONNX conversion licence unverified |
| PaddleOCR / EasyOCR | Apache-2.0, but pull LGPL/TCL | install REJECT | decline |
| docTR | Apache-2.0, pulls torch | — | defer (torch licence string) |
| Tesseract | Apache-2.0 | PASS | baseline only (0/24 on Arabic-Indic digits) |
| Surya | weights **CC-BY-NC-SA-4.0** | gate blind spot | decline (stricter than the register records) |
| KITAB-Bench | MIT | — | use for engine selection (Tesseract CER 0.54, EasyOCR 0.58, PaddleOCR 0.79, Surya 4.95) |
| PyICU | MIT (PyPI) | PASS unless reported as a bare classifier | test oracle only |
| python-bidi | LGPL-3.0 | REJECT | owner decision |
| openpyxl / xlrd / python-calamine | MIT / BSD / MIT | PASS | openpyxl primary |
| lxml / bs4 | BSD / MIT | PASS | lxml + defusedxml |
| Arelle | Apache-2.0 | PASS | only if XBRL appears |
| py-xbrl | GPL-3.0 | REJECT | no |
| edgartools; SEC FSDS | MIT; public | — | design references |
| Table Transformer | MIT (incl. `-v1.1-fin` weights) | PASS (torch caveat) | optional later |
| LayoutLM v2/v3 | CC-BY-NC-SA-4.0 | — | not usable |
| FinTabNet.c, PubTables-1M | CDLA-Permissive | — | evaluation only |
| OCRmyPDF | MPL-2.0 (needs AGPL Ghostscript) | PASS | decline |
| IFRS Taxonomy | licence for products | — | reference only |

## Risks

1. **Silent sign and digit errors from OCR.** Gate E, sign-aware identities
   and the `parse_number` fix are prerequisites.
2. **Scale (×1000) errors.** No defaults; Excel formats and unitless English
   twins are the live cases.
3. **Standalone vs cumulative interims.** Store months covered; derive Q4
   only with lineage.
4. **Visual-order repair is validated only on synthetic lines.** The real
   CIB Arabic filing is next.
5. **Bank and insurer templates;** EAS 50 timing.
6. **Licensing:** LGPL `python-bidi`; torch's licence string; model weights
   outside the gate.
7. **Coverage:** two text-native issuers and one scan so far. The OCR 23/24
   is one synthetic image.

## Unverified

* XBRL status.
* EAS 47/48/50 effective dates.
* RapidAI ONNX conversion licence.
* What pip-licenses reports for PyICU.
* PyICU on Windows.
* RapidOCR on the real Atlas scan.
* SEC FSDS field definitions (from knowledge).

Sources: [xbrl.org](https://www.xbrl.org/news/egyptian-exchange-revolutionises-financial-transparency-with-xbrl/),
[Daily News Egypt](https://www.dailynewsegypt.com/2024/01/16/egx-to-adopt-xbrl-system-by-2025/),
[KITAB-Bench](https://arxiv.org/html/2502.14949v1),
[IFRS Egypt profile](https://www.ifrs.org/content/dam/ifrs/publications/jurisdictions/pdf-profiles/egypt-ifrs-profile.pdf),
[IFRS taxonomy terms](https://ifrs.org/content/dam/ifrs/about-us/legal-and-governance/legal-docs/taxonomy/taxonomy-terms-and-conditions.pdf),
[ME Insurance Review on EAS 50](https://meinsurancereview.com/News/View-NewsLetter-Article/id/89435/type/MiddleEast/Egypt-Insurers-to-apply-Egyptian-Accounting-Standard-to-insurance-contracts-starting-in-2025).
