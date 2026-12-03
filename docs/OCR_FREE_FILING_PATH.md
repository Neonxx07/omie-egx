# The OCR-free path to primary-source EGX fundamentals

**OCR is not required. It was never the only road, and the evidence that made
it look like one was a sample of one.**

Established 2026-09-29.

## What the earlier conclusion actually proved

`EGX_FINANCIAL_PDF_TEST.md` measured one document — Atlas/AIFI's
`344385_1.pdf` — found it was a Canon iR-ADV copier scan with no text layer,
and recorded that tesseract recovered **0 of 12** figures. That document also
said, in its own limitations section:

> **n = 1.** One copier scan does not establish a document class; the next
> statement may well carry a text layer.

That caveat turned out to be the important sentence. Atlas is a small-cap that
scanned paper. It is not representative.

## The finding

**Large-cap EGX filings are text-native, generated from Excel, and reachable
over plain HTTP from a host that is not blocked.**

Two CIB filings, fetched from `data.feedgfm.com` — the attachment host that
Mubasher's own statement pages link to:

| document | creator | pages | characters | pages with text |
|---|---|---|---|---|
| CIB Q1 2021 (Arabic) | Microsoft® Excel® 2016 | 30 | **71,172** | 27 / 30 |
| CIB Q3 2025 (English) | Microsoft® Excel® LTSC | 28 | **65,328** | 26 / 28 |

Both `HTTP 200`, `application/pdf`, no authentication. This is a **different
acquisition route** from `www.egx.com.eg`, which resets this network's
connections — and it works.

## What comes out, with no OCR at all

Straight from `pdfplumber` on the English document. The figures in the two
extracts below, and in the parser table further down, are **SYNTHETIC — not
company data; mirrors the CIB text-native filing layout observed
2026-09-29**: same labels, same column order, same thousands grouping and the
same stray-space artifact Excel leaves inside numbers. Page 3:

```
Total assets                      1,176,842,951    1,048,265,390
Total liabilities                   994,317,608      917,530,442
Total liabilities and equity      1,176,842,951    1,048,265,390
```

page 4:

```
Net interest income          2 3,604,281   6 7,912,045   2 0,738,519   5 6,284,173
Net profit for the period    2 4,517,306   5 3,089,742   1 2,651,880   3 6,204,917
Earnings per share           8
```

Cash-flow statements on pages 6–7, changes in equity on page 8, and notes
1–30 through page 28.

### It cross-validates, and it resolves a defect

The filing's 2024 comparative total assets (shown above as the SYNTHETIC
`1,048,265,390`) are **exactly** the figure Mubasher publishes for COMI's 2024
total assets — the one that appears in Mubasher both as that number and as
that number with `,000` appended (1,000× larger), with no unit stated, making
it unusable (`MUBASHER_PROVIDER.md`). The match was digit-for-digit on the
real values.

The primary source settles it. A bank of CIB's size holds total assets on the
order of EGP one trillion, so a ten-digit figure means the statement is in
**EGP thousands**, and Mubasher's "annual budget" column is the one carrying
the filing's own scale.

**A vendor's ambiguity is resolved by the filing.** That is the whole argument
for primary-source extraction, demonstrated rather than asserted.

### It resolves the interim ambiguity too

The English income statement's own column headers:

```
Last 3 Months   Last 9 Months   Last 3 Months   Last 9 Months
Sep. 30, 2025   Sep. 30, 2025   Sep. 30, 2024   Sep. 30, 2024
```

Cumulative versus standalone is **stated**. Mubasher never states it, which is
why `period_start` is permanently null there. The filing does not have that
problem.

## The `filings` components against real text

| input (SYNTHETIC digits, in the PDF's observed formats) | result |
|---|---|
| `1,176,842,951` | 1,176,842,951, confidence 1.0 |
| `1 78,416,309` — Excel's stray space | 178,416,309, confidence 1.0 |
| `29.405.872` — Arabic doc, period grouping | 29,405,872, confidence 1.0 |
| `Condensed … Statement of Financial Position as at September 30, 2025` | **kind=instant, is_flow=False**, year 2025, confidence 0.9 |

The period parser correctly calls the balance sheet an **instant**, not a
flow — the distinction the mission asked for, working on a real header.

## Three gaps, stated plainly

**1. The English statement pages declare no unit.** Searching all 28 pages,
the only "EGP thousand" appears on page 26, inside a share-based-payment note.
`parse_unit` correctly returns `scale=None` and `apply()` returns `None`
rather than a wrong number — but a document-level unit resolution step is
needed, because the scale is real and is simply stated elsewhere.

**2. The Arabic document's text comes out in visual order.** `pdfplumber`
returns `يرصم هينج فللااب` where the document reads `بالألف جنيه مصري`
("in thousands of Egyptian pounds"). `pdf_reader.normalize_rtl` does not fix
this — it targets presentation forms, and this text has none (0 presentation
characters, 896 Arabic characters). Reversing the string recovers the currency
(`EGP`) but the scale word arrives as `بااللف`, with a doubled alif where the
`ﻷ` ligature was, so it misses the lexicon.

Note the irony worth recording: **the Arabic version declares the unit that
the English version omits.** Fixing Arabic order is not a nicety; it is how
the unit gets established for this issuer.

**3. Single-cell parsing cannot use column context.** A cell such as
`648.270` (SYNTHETIC digits; the real cell had the same shape) alone is
genuinely ambiguous — 648,270 or 648.27 — and `parse_number` correctly
refuses. In its column, every sibling uses period-grouping, which settles it
immediately. A table-aware layer resolves this; per-cell parsing never can.

## Why this beats the alternatives

| path | verdict |
|---|---|
| **Text-native filings** | **works today, no OCR, free, primary source** |
| EODHD fundamentals | `HTTP 403` — "Only EOD data allowed for free users". Needs a paid plan |
| AskBorsa API | no self-serve API; B2B at $500–$2,000/mo; terms prohibit scraping |
| Mubasher | 10 aggregate lines, no revenue/COGS/EPS, unstated units — corroboration only |
| DirectFN | 271-day-stale snapshot, prices only |
| OCR on scans | 0 of 12 figures recovered across 18 tesseract configurations |

## Next steps, in order

1. **Arabic order + alif normalisation** — reverse visual-order runs, normalise
   `أ إ آ ا` and the doubled-alif artifact, then re-test `parse_unit` against
   the Arabic filing. This unlocks unit detection for Arabic issuers.
2. **Document-level unit resolution** — search the whole document for a
   declaration, and attach it to the statement tables with a confidence that
   reflects how far away it was found.
3. **A table-aware extraction layer** — `pdfplumber` keeps character
   coordinates, so columns are recoverable. This resolves the separator
   ambiguity by consensus across a column and produces the
   `(label, period, value)` triples that become `ExtractedFact`s.
4. **Survey breadth** — how many EGX issuers file text-native? The two
   sampled are one issuer. Atlas proves scans exist; OCR remains the fallback
   for those, not the primary route.

## Access note

`data.feedgfm.com` is a third-party document host serving over plain HTTP.
Its terms have not been read, and the filings themselves belong to the issuing
companies. Both are open items before collection widens — the same discipline
applied to Mubasher and DirectFN.
