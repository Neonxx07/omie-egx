# pdf_reader

Deterministic PDF extraction with provenance, for Arabic/English financial
documents.

**No AI or LLM anywhere. No network. The input file is opened read-only and is
never modified, moved, or overwritten.** Every extracted fact carries the page
it came from and the SHA-256 of the document it came from. Anything that
cannot be extracted is recorded as `MISSING` with a reason — never guessed,
interpolated, or fabricated.

## Install

```bash
uv sync --all-packages          # base install: text + tables, no OCR
uv sync --all-packages --extra ocr   # adds pytesseract (Python binding only)
```

OCR additionally needs the **tesseract binary and the Arabic language pack**,
which pip cannot install:

| platform | command |
|---|---|
| macOS | `brew install tesseract tesseract-lang` |
| Debian / Ubuntu | `sudo apt install tesseract-ocr tesseract-ocr-ara tesseract-ocr-eng` |
| Fedora / RHEL | `sudo dnf install tesseract tesseract-langpack-ara tesseract-langpack-eng` |
| Windows | install the [UB-Mannheim build](https://github.com/UB-Mannheim/tesseract/wiki), tick **Arabic** under *Additional language data*, then add the install dir to `PATH` |

Verify with `tesseract --list-langs`; you need both `ara` and `eng`.

Without them the component still runs. Pages with no text layer come back
`MISSING`, and the reason names which piece is absent — the Python binding is
a pip install, the binary and language packs are a system package, and those
are different afternoons.

## Run

```bash
python -m pdf_reader report.pdf                       # → ./output/report/
python -m pdf_reader report.pdf --out /tmp/x --ocr on
python -m pdf_reader report.pdf --ocr off             # never attempt OCR
```

```
✓ 57 pages | ✓ text on 57 pages | ✓ OCR needed on 0 | ✓ 99 tables | ✓ 0 errors
```

Exit codes: `0` clean, `1` the document failed or a page errored (the manifest
is still written), `2` bad invocation.

## Output

```
output/<stem>/
├── original.pdf.sha256     the hash; the original stays where it was
├── manifest.json           provenance, tool versions, per-page status
├── text/page_001.txt       one file per page
├── tables/table_p005_001.csv
└── document.json           machine-readable summary
```

Page numbers live **inside** each page and table record, never in a parallel
array. A consumer that filters, reorders or partially reads the JSON cannot
separate a value from the page it came from.

Page statuses: `OK` (text obtained, from the layer or from OCR) · `OCR_NEEDED`
(no text layer, OCR not attempted — re-run with `--ocr on`) · `MISSING` (no
text obtainable, reason recorded) · `ERROR` (the page raised; the run
continued).

## Why not PyMuPDF

The brief specified PyMuPDF. It is **dual-licensed AGPL-3.0 or commercial**.
This project is Apache-2.0 and `tools/license_gate.py` is an allowlist that
fail-closes on any `gpl` substring, so adding it would fail CI, and shipping
it would put an AGPL obligation on an Apache-2.0 codebase.

`pdfplumber` (MIT) covers every role it was assigned, and was already a
dependency:

| role | replacement |
|---|---|
| page text | `page.extract_text()` |
| text-layer detection | `len(page.chars)`, `len(page.images)` |
| document metadata | `pdf.metadata` |
| render page for OCR | `page.to_image(resolution=300)` → PIL, via pypdfium2 |

Net new dependencies: **none**. `fpdf2` was likewise avoided for test fixtures
— it is LGPL-3.0 — so the tests build PDFs from raw bytes instead
(`tests/_pdf_fixtures.py`).

## OCR confidence

When OCR runs, every page carries a confidence block:

```json
"ocr_confidence": {
  "mean_confidence": 41.5, "min_confidence": 12.0,
  "word_count": 20, "low_confidence_words": 15,
  "suspect": true, "engine_version": "5.0.0"
}
```

`image_to_data` is used rather than `image_to_string` — the same recognition
pass, but it also returns per-word confidences, and asking for the text alone
throws them away with no second chance to get them.

Pages below a 70% mean are listed in `manifest.json` under `suspect_ocr_pages`
and printed by the CLI. That is **not** an error status: whether 55%-confident
Arabic is usable depends on what a consumer does with it, and this component's
job is to report the number, not to decide. A page with a text layer carries
no confidence block at all — characters the document actually contained have
no confidence to report, and a number there would imply a measurement nobody
made.

Tesseract's `-1` layout boxes are excluded rather than counted as
zero-confidence words; averaging them in would score a page on its layout
rather than on how well it was read.

## Design notes

**A page with no text and a page that says nothing look identical to an
extractor.** Both yield `""`. Conflating them turns a scanned annual report
into 84 silently blank pages. `has_text_layer` and `looks_scanned` keep them
apart, and OCR output never sets `has_text_layer` — characters a machine
guessed from pixels have different provenance from characters the document
contained.

**Table cells are not coerced to numbers.** `"1,234"` stays a string.
Interpreting it belongs to a component that knows what the column means, and
doing it here would destroy the evidence of what the document said.

**Arabic is normalised, not reordered.** NFKC folds presentation forms
(U+FB50–U+FEFF, which PDF extraction emits constantly) back to canonical
letters, so the same word compares equal to itself typed normally. Character
*order* is left exactly as extracted: reversing visually-ordered text is a
guess that reads plausibly and is wrong on any line mixing scripts or digits,
and a correct fix needs a full bidi implementation this component does not
depend on.

**Every page is accounted for.** `verify_page_accounting` raises if the number
of page records does not match the page count the document reports. A silently
absent page is indistinguishable from a page that does not exist.

## Tests

```bash
uv run pytest packages/pdfreader -q
uv run mypy
```

28 tests, no network, no sample documents, no OCR engine required.
