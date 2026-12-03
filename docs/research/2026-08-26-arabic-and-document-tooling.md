# Arabic text, OCR, and document extraction — a second survey

**Date:** 2026-08-26. Nothing adopted. Every licence verified from
`api.github.com` and PyPI, then run through this project's own gate.

The [2026-08-25 survey](2026-08-25-ecosystem-survey.md) covered research
tooling — benchmarks, event studies, point-in-time universes. This one covers
the gaps that opened when `pdf_reader` and the EGX report parser landed:
Arabic text handling, OCR for scanned pages, and alternatives to pdfplumber
for tables.

---

## 1. Verified licences

| repo / package | licence | stars | last push | our gate |
|---|---|---|---|---|
| `docling-project/docling` | MIT | 65,557 | 2026-08-25 | **PASS** |
| `camelot-dev/camelot` | MIT | 3,811 | 2026-08-06 | **PASS** |
| `mpcabd/python-arabic-reshaper` | MIT | 443 | 2026-04-28 | **PASS** |
| `CAMeL-Lab/camel_tools` | MIT | 576 | 2026-06-08 | **PASS** |
| `PyICU` | MIT | — | — | **PASS** |
| `PaddlePaddle/PaddleOCR` | Apache-2.0 | 88,264 | 2026-07-22 | **PASS** |
| `JaidedAI/EasyOCR` | Apache-2.0 | 29,937 | 2025-12-05 | **PASS** |
| `mindee/doctr` | Apache-2.0 | 6,313 | 2026-08-21 | **PASS** |
| `Unstructured-IO/unstructured` | Apache-2.0 | 15,345 | 2026-08-24 | **PASS** |
| `datalab-to/surya` | Apache-2.0 *(code)* | 21,319 | 2026-08-21 | **PASS — see §3** |
| `datalab-to/marker` | Apache-2.0 *(code)* | 39,227 | 2026-08-25 | **PASS — see §3** |
| `MeirKriheli/python-bidi` | **LGPL-3.0** | 126 | 2026-06-30 | **REJECT** |
| `linuxscout/pyarabic` | **GPL-3.0** | 489 | 2026-01-16 | **REJECT** |

### Two corrections to the published consensus

Every 2026 comparison article consulted states that **Surya is GPL-3.0** and
**Marker uses GPL**. Both are now **Apache-2.0** — the API reports it and the
PyPI metadata agrees. They relicensed, and the write-ups have not caught up.

This is the second time in two surveys that a secondary source got a licence
wrong in a way that would have changed a decision. Checking the API costs one
request.

---

## 2. Arabic RTL: the standard stack is licence-incompatible with us

Every guide to Arabic text in Python recommends the same two packages. Both
fail this project's gate:

- **`python-bidi` — LGPL-3.0.** The Unicode Bidirectional Algorithm. This is
  the piece `pdf_reader.languages` needs and deliberately does without.
- **`pyarabic` — GPL-3.0.** Letter manipulation, diacritic stripping.

`arabic-reshaper` (MIT) passes, but solves the *other* direction of the
problem: it shapes logical text for **rendering**. Extraction needs the
inverse — presentation forms folded back and visual order restored — and
`arabic_reshaper` does not do that. NFKC already covers the folding half in
`languages.normalize_rtl`.

**This independently validates the decision recorded in
`pdf_reader/languages.py`.** That module declines bidi reordering on
correctness grounds — reversing visually-ordered text is a guess that reads
plausibly and is wrong on any line mixing scripts or digits. It turns out
there was a licensing reason as well, arrived at separately.

### The permissive route, if bidi is ever needed

**`PyICU` (MIT)** wraps ICU, which carries the reference implementation of the
Unicode Bidirectional Algorithm. It passes the gate and is the correct
implementation rather than a reimplementation.

The cost is a system dependency: ICU must be installed (`brew install icu4c`,
`apt install libicu-dev`), exactly like tesseract. `pdf_reader` already has a
precedent for handling that — an optional extra with a `probe()` that names
which piece is missing.

**Recommendation: do not adopt yet.** The only place order currently matters
is the EGX report's Arabic OTC Deals table, which is a small annex of a
document we are not yet permitted to collect automatically. Revisit if Arabic
disclosures become a real input.

**The other option is a policy change, and it is the owner's call.**
`FORBIDDEN_SUBSTRINGS` rejects `gpl` wholesale, which catches LGPL. For a
Python library imported unmodified, LGPL's obligations are widely read as not
reaching the importing project. Many Apache-2.0 projects depend on LGPL
libraries. If `python-bidi` were ever wanted, the honest route is to amend the
gate's policy deliberately and record why — not to add an exception.

---

## 3. A gate blind spot this survey found

**Surya's code is Apache-2.0. Its model weights are not.**

> "Modified AI Pubs Open Rail-M … free for research, personal use, and
> startups under $5M funding/revenue."

That is a field-of-use restriction on the artifact that does the actual work.
`tools/license_gate.py` inspects **distribution metadata**, so `surya-ocr`
reports `Apache-2.0` and the gate **passes it** — while the model it downloads
at runtime is restricted.

Confirmed by running it through our own gate:

```
gate: surya-ocr        Apache-2.0  -> PASS
```

The gate is not wrong; it is answering the question it was built to answer.
But "the licence gate passed" does not mean "this dependency is unencumbered"
for any package that ships or downloads model weights. `marker-pdf` is from
the same authors and should be assumed to share the pattern until checked.

**Recommendation:** record the limitation in the gate's own docstring so the
next person reading it does not over-trust a PASS. Building a weights-checking
mechanism would be speculative — there is no live case, and the licences live
on model hubs in no standard field. This is the same distinction the gate
already draws for `UNKNOWN`: what it has established versus what it has not.

---

## 4. Against our actual open needs

### OCR for scanned Arabic pages — real options exist

`pdf_reader` currently uses tesseract via an optional `pytesseract` extra,
untested against a live engine because none is installed here. Three
permissive alternatives, all gate-clean:

| | licence | note |
|---|---|---|
| **PaddleOCR** | Apache-2.0 | 88k stars; the accuracy recommendation in most 2026 comparisons |
| **EasyOCR** | Apache-2.0 | 80+ languages, word-level boxes and confidences; last push 2025-12 |
| **docTR** | Apache-2.0 | Mindee; active |

The interesting one is **confidence scores**. `EasyOCR` emits per-word
confidence; tesseract can too. `pdf_reader` currently records OCR text with no
quality signal, so a page OCR'd at 40% confidence is indistinguishable from
one at 99%. For an evidence-first system that is a gap worth closing before
adding a second engine.

**`KITAB-Bench`** (MIT, MBZUAI, ACL 2025) is a multi-domain Arabic OCR and
document-understanding benchmark. Not a dependency — a way to choose between
the engines above on Arabic specifically rather than on general benchmarks.

### Table extraction — no reason to switch

**Camelot** (MIT) offers per-table confidence scores, which pdfplumber does
not. Tempting, but the EGX parser already reconciles against the report's own
stated turnover — a stronger check than a heuristic confidence, because it is
an external fact rather than the extractor grading itself.

**Docling** (MIT, 65k stars) and **Unstructured** (Apache-2.0) are
document-understanding pipelines aimed at feeding LLMs. Both are heavyweight,
both bring model dependencies, and `pdf_reader` is explicitly a deterministic
no-AI component. Wrong shape for this project.

**Recommendation: keep pdfplumber.** Revisit Camelot only if a document
appears whose tables pdfplumber cannot find.

### CBE and CAPMAS — still no official API

The external-audit assessment (§3.6) recorded CBE T-bill yields and CAPMAS CPI
as wanted inputs. Searching again: **neither publishes a documented
machine-readable API.** What exists is third-party redistribution —
Alphacast carries CBE weighted-average interest rates from June 2010, and
several commercial services resell CBE exchange rates.

That is a licensing question, not a technical one, and it is the same shape as
EGX: a third party redistributing an official source does not confer the
right to redistribute it further. The route to CBE data remains CBE's own
terms, unexamined.

---

## 5. Recommendations

**Do now, no dependency:**

1. **Record the model-weights limitation** in `tools/license_gate.py`. One
   docstring paragraph. Prevents over-trusting a PASS.
2. **Capture OCR confidence** in `pdf_reader`, whichever engine is used. A
   page OCR'd badly currently looks like a page OCR'd well.

**Do if Arabic documents become a real input:**

3. **`PyICU` (MIT)** for bidi, as an optional extra with a `probe()`, following
   the tesseract precedent. Not `python-bidi` — unless the gate policy on LGPL
   is deliberately amended, which is an owner decision.
4. **Benchmark tesseract against PaddleOCR and EasyOCR using KITAB-Bench**
   before adding a second engine.

**Do not:**

5. **Do not adopt Docling, Unstructured, or Marker.** Model-backed document
   pipelines, against a component that is deterministic by design.
6. **Do not switch table extractors.** The turnover reconciliation is a better
   check than any extractor's self-assessed confidence.
7. **Do not assume a licence from a comparison article.** Two of the most-cited
   ones in this survey were wrong about Surya and Marker.
