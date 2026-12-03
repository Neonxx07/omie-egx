# How OMIE gets EGX company financial statements: research report and recommendation

**2026-10-30.** Owner brief: find the most comprehensive, reliable,
affordable and legally usable ways to obtain historical and current
financial statements for every EGX-listed company, delisted ones included.
No subscription bought, no vendor contacted, no access control bypassed.

## Why this matters

* The factors that hold in Egypt are all fundamental (Atlas Batch 0).
* No price signal survived realistic costs (Batch 1 pilot).
* **Statements are OMIE's most valuable missing data.**

## The nine deliverables

| # | deliverable | where |
|---|---|---|
| 1 | Research report (global and Egypt-specific) | this file + the five studies below |
| 2 | Provider and source comparison | [`vendors.md`](vendors.md), [`official_sources.md`](official_sources.md) |
| 3 | Per-company coverage matrix | [`pilot_coverage.md`](pilot_coverage.md) |
| 4 | APIs, endpoints, download methods | `vendors.md` (EODHD endpoints and quotas), `official_sources.md` (EGX BFF, EGID, Wayback), `pilot_coverage.md` (each IR site's mechanism) |
| 5 | Cost and licensing comparison | `vendors.md`; summary below |
| 6 | Historical recovery strategy | below |
| 7 | Primary and backup source architecture | below |
| 8 | Extraction and normalisation architecture | [`extraction_architecture.md`](extraction_architecture.md) |
| 9 | Implementation plan | below |

Also: [`how_others_do_it.md`](how_others_do_it.md), on how every other EGX
project and product sources its fundamentals.

## What the research established

1. **No free structured source exists. Every supply chain ends in a paid
   licence or in reading filings.**
   * Global portals resell Morningstar, S&P, FactSet or LSEG.
   * Researchers hand-collect from annual reports (9 of 12 papers) or use
     Refinitiv.
   * Open-source EGX projects scrape resale sites, often by impersonating a
     browser (not allowed for OMIE). The usable exceptions are hand-entry
     and the EODHD API.
2. **Official sources are documents, not data.**
   * Egypt has no XBRL yet: promised "by 2025", still not live.
   * Companies need keep only their latest statements online.
   * EGX's statement-announcement feed keeps **~4 months**: capture it daily
     or lose it.
   * **EGID sells a "Fundamental data" product** and evidently licenses
     individual researchers (a published dataset bought from EGID, a paper,
     AUC's partnership). Terms and price are unpublished.
3. **Company IR sites are the best free primary source for 15 of 19 sampled
   listed companies.**
   * 13 hold ≥ 5 years live; 2 more via the Wayback Machine.
   * The gap is small caps and Eastern: **5–6 of 19 have no public source
     outside EGX.**
4. **About 55% of sampled statement PDFs are scans.**
   * OCR is mandatory for more than half the corpus, including Arabic.
   * A gate-clean OCR route (RapidOCR + onnxruntime) read 23/24 Arabic-Indic
     figures on a synthetic scan; Tesseract read 0/24.
   * OCR loses minus signs, so every OCR'd figure must pass a sign-aware
     accounting identity before it counts.
5. **Delisted companies are the hardest gap.**
   * Ezz Steel: about 10 years recovered via Wayback.
   * Suez Cement and Al Ezz Dekheila: not publicly recoverable.
   * EODHD has fundamentals only for companies delisted after 2018.
   * The Wayback copies of EGX's own bulletin PDFs (≥ 3,943 captures,
     2013–2023, delisted firms included) are the richest historical archive
     found. **Using them needs EGX's written permission.**
6. **Vendors:**
   * **EODHD** is the cheapest structured API ($599.90/yr personal), but its
     EGX quality is unproven:
     * market cap 0 and blank revenue on its free pages;
     * an undefined `filing_date`;
     * no documented restatement or bank fields.
   * **S&P Capital IQ** shows the strongest EGX coverage (~220 companies,
     bank lines, small-cap quarterly) at roughly 10× the price.
   * **LSEG** is strong in the region.
   * **Decypha** offers Egypt-focused data, but its package is not on sale
     yet.
   * Twelve Data and FMP: no EGX statements.

## Cost and licensing summary

| route | cost | private research | derived ratios/signals | public display |
|---|---|---|---|---|
| Company IR PDFs (owner download) | free; ~15–40 min per company for 5 years | yes (issuer copyright on documents) | likely yes (**unverified legally**) | figures derived by OMIE: legal advice (D14) |
| EGX statement feed (BFF, daily) | free | owner-accepted (ADR 0046) | EGX terms forbid "derivative works": owner-accepted risk, private only | no |
| Wayback copies of EGX bulletins | free | **needs EGX permission** | same | no |
| EGID Fundamental data | unpublished | to ask (non-display) | to ask | display licence |
| EODHD personal | $599.90/yr | yes | **not addressed: ask** | prohibited |
| EODHD commercial internal | $3,990/yr | yes (in-company) | not addressed | prohibited |
| S&P / LSEG / FactSet | quote (≈ $1.5k+/mo, unverified) | contract | contract | contract |
| Decypha | $600/yr (not yet on sale) | terms not found | ? | ? |
| StockAnalysis / Simply Wall St | $99/yr | **manual personal use only** | no database | no |

## Recommendation: a hybrid, ranked

**Primary architecture, in layers.** Each figure records its source; the
layers are never blended (OMIE rule: "providers are never blended").

1. **Forward capture, now (free, official, point-in-time):**
   * the EGX statement-announcement feed **daily**, for the date and net
     profit of every new statement;
   * EGX `stock-info` daily (already captured): shares, P/E (earnings yield
     = 1/P/E), dividend yield and dividends, kept as a dated history.

   From today, every company's results are known with their true
   publication time.
2. **Primary documents (free, the source of truth):**
   * company IR PDFs for the ~15 of 20 with libraries, downloaded by the
     owner in a browser or by a polite per-site adapter where the site
     allows it (Technologyverse covers SWDY, EFID and ISPH with one
     adapter);
   * extracted by the pipeline in `extraction_architecture.md` (column
     consensus; OCR with sign-aware identity gates; provenance on every
     figure);
   * **archived while companies are listed.**
3. **Structured breadth (paid, after verification):** EODHD personal,
   **only after** its sample for ~10 tickers matches the primary documents
   on at least 3 companies, and after written answers on `filing_date`,
   restatements, banks and derived data. Use it for breadth and as a
   cross-check. Its figures are stored as EODHD's and never overwrite a
   primary document.
4. **The official historical archive (licence):**
   * **EGID Fundamental data, researcher / non-display licence** (draft
     extended: `docs/outreach/egid-data-inquiry.md`);
   * in parallel, **ask EGX for permission** to use its bulletin PDFs
     privately, which would unlock the 2013–2023 Wayback copies, delisted
     companies included.

   These are the only routes to the small caps and delisted firms that IR
   sites miss.
5. **Backups and cross-checks:**
   * LSE RNS for GDR issuers;
   * the Telecom Egypt factbook (Excel);
   * Mubasher (corroboration only);
   * StockAnalysis by hand for spot checks (its terms forbid automation);
   * ESTHMR for spot checks only (no bulk; never a signal input).

**Not recommended:**
* scraping resale portals (TradingView, Yahoo, Investing.com,
  StockAnalysis): terms forbid it, and the projects that do it impersonate
  browsers;
* the reverse-engineered Thndr API;
* S&P, LSEG or FactSet now: cost far above a private platform's needs
  until the cheaper layers prove insufficient.

## Historical recovery strategy

| gap | route, in order | honest expectation |
|---|---|---|
| large and mid caps, last 5–10 years | IR libraries → Wayback for rebuilt sites → EODHD as cross-check | **good** (15/19 in the pilot) |
| small caps with no IR site | EGID licence → EGX permission for bulletins → EODHD (if it covers them) → direct IR email | uncertain until EGID and EODHD answer |
| delisted after 2018 | EODHD (fundamentals kept) → Wayback IR captures → EGID | partial |
| delisted before 2018 | EGID → EGX bulletin copies (with permission) → LSE RNS for former GDR issuers | **often not recoverable** (Suez Cement, Al Ezz Dekheila) |
| restatements | store every version by publication time; later comparatives are new observations of old periods | only the primary-document layer can show this; EODHD likely overwrites |
| publication dates | EGX announcement feed (forward); EGID/EGX archives (history); otherwise the regulatory deadline, flagged as estimated | forward exact; history estimated |
| segments, operating metrics | annual reports and factbooks (Telecom Egypt Excel) | company by company |

**Never:** invented values, interpolation, or a default unit or sign.

## Implementation plan (dependency order)

1. **Now, small** (owner yes needed for items a and b; they touch the
   unattended job or the journal):
   * a. add EGX `financial-statements-filter` to the daily capture (one
     request a day; it is perishable);
   * b. keep the full `stock-info` fields (shares, P/E, dividends) as a
     dated history; optionally start the earnings-yield journal family;
   * c. send the EODHD sample request and the extended EGID inquiry
     (drafts ready; the owner sends).
2. **The primary-document store:** `document` rows with SHA-256, source
   URL, retrieval/publication/knowledge dates, and the immutable file.
   Start with the pilot's ~25 sample PDFs and the 15 coverable companies
   (~5 hours of owner downloading, or adapters where allowed).
3. **Extraction pipeline, measured.** Run on the pilot PDFs to measure what
   the brief asked: missing fields, accuracy against the document, time per
   company. Before any OCR'd figure counts:
   * column-consensus extraction for text PDFs;
   * RapidOCR path for scans (needs a decision on `python-bidi`, LGPL, or
     OMIE's own decoder);
   * sign-aware identity gates;
   * the numerals fix (done 2026-10-30).
4. **Concepts and templates:** non-financial, bank and insurer templates;
   an Arabic + English synonym dictionary; `months_covered`;
   consolidated/standalone; restatement events.
5. **EODHD decision.** If the sample matches the primary documents within
   tolerance on ≥ 3 companies and the written answers are acceptable,
   subscribe (personal) and load all EGX tickers as a separate
   provider-labelled layer.
6. **Batch 2** (pre-registered: `../atlas/batch2_fundamentals_prereg.md`):
   once ≥ 60 companies have ≥ 5 years of point-in-time statements, from any
   layer, provenance-labelled.

## Decisions for the owner

1. **Yes or no:** add the statement-announcement feed to the daily capture.
2. **Yes or no:** keep the full stock-info history; start the
   earnings-yield journal family.
3. **Python-bidi (LGPL) for Arabic OCR,** or OMIE writes its own
   decoder (feasible, more work).
4. **Send:** the EODHD sample request, the EGID inquiry, and a permission
   request to EGX (info@egx.com.eg) for private use of its bulletin PDFs.
5. **EGID's disclosure widget** (`ir.egidegypt.com`, embedded on some
   company sites): treat it as inside or outside ADR 0046's scope?
6. **Budget:** EODHD personal at $599.90/yr, once the sample passes.
