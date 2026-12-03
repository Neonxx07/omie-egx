# Acquisition pilot: where 5 years of statements can actually be obtained (2026-10-30)

**Method:**
* No requests to www.egx.com.eg, and none to `ir.egidegypt.com` (EGID's
  disclosure widget; scope under ADR 0046 is an owner question).
* CIB's Imperva block was respected; no logins.
* At most a few page requests and 1–2 sample PDFs per company (about 25
  PDFs, kept in the session scratchpad, not in the repository).
* Text vs scanned judged from each sample's bytes (fonts/text operators vs
  images, producer string).
* "Years" = what the IR page or archive index lists; spot-checked, not
  every file opened.

## Per-company matrix

| company (ticker) | IR source | annual years | quarterly | language | format (samples) | Wayback | obstacles | minutes for 5y by hand | automation |
|---|---|---|---|---|---|---|---|---|---|
| CIB (COMI) | cibeg.com IR library | 2007–2024 | yes | EN | text | **complete** | Imperva blocks scripts | 20 (browser) | predictable paths to 2023; Wayback works |
| QNB Egypt (QNBA) | qnb.com.eg | 2019–2025 confirmed | yes | EN | text | — | no index page | 15 | **most predictable URLs** |
| ADIB Egypt (ADIB) | adib.eg financial results | 2009–2025 (147 files) | yes | EN (some AR) | text | — | firewall on some URL forms; filename typos | 15 | one page lists all |
| Crédit Agricole Egypt (CIEB) | ca-egypt.com | 2015–2025 | yes | EN | text | weak | list via WordPress ajax; bulk re-upload | 20 | medium |
| TMG (TMGH) | talaatmoustafa.com IR | 2020–2025 EN; older AR | yes | EN + AR | text | — | 380 free-text links | 15 | one page + name classification |
| Palm Hills (PHDC) | IR result centre | 2015–2026 | yes | EN | **text 2019, scanned 2024** | — | UUID CDN links | 20 | one page |
| Elsewedy (SWDY) | IR results (Technologyverse) | 2005–2026 | yes | EN | **scanned 2019, text 2025** | — | year list via POST with session token | 15 | Technologyverse adapter; Excel segment sheets |
| Ezz Steel (ESRS), delisting | IR page **404** | **Wayback FY2014–FY2023 + quarters to Q2 2024** | archive | EN | scanned | **strong, some captures cut at 1 MiB** | delisting approved Jan 2025 (completion unconfirmed) | 30 | Wayback CDX + raw `id_` URLs; check `%%EOF` |
| Oriental Weavers (ORWE) | new site from Q1 2025 | old years **only in Wayback** (2002–2024) | yes | EN + AR | — | good, some truncated | rebuild broke old links | 40 | Wayback for history |
| Juhayna (JUFO) | juhayna.com | 2011–2026 (233 files) | yes | EN + AR | **scanned** | — | archive re-uploaded 2025/11; old URLs broken | 20 | one page |
| Edita (EFID) | IR results (Technologyverse) | 2016–2026 | yes | EN (some AR) | **scanned** | — | EAS **and** IFRS versions; naming typos | 20 | Technologyverse adapter |
| Cairo Poultry (POUL) | cpg.com.eg | **none** | — | — | — | 1 PDF | contacts only | n/a | EGX/EGID/vendor only |
| AlKhair River (KRDI) | **no website found** | none | — | — | — | — | — | n/a | EGX/EGID/vendor only |
| Alexandria Flour Mills (AFMC) | alexflourmills.com | **FY2022–FY2026 only (5 years)** | last ~5 quarters | **AR only** | **scanned** | — | download tokens; older years removed | 15 | medium |
| Ibnsina Pharma (ISPH) | IR results (Technologyverse) | 2015–2026 | yes | EN | scanned 2018, text 2024 | — | free-text names | 15 | adapter |
| Cleopatra Hospitals (CLHO) | /en/investors | 2016–2026 | yes | EN (some AR) | scanned; 2024 scanned with OCR layer | — | path changed | 20 | one page |
| Telecom Egypt (ETEL) | ir.te.eg | 2006–2026 | yes | EN | **scanned** | — | GUID names; **Excel factbook** | 15 | good: year partials + factbook |
| Eastern Co. (EAST) | easternegypt.com (AR) | **none as PDFs** | — | AR | — | — | statements in a DirectFN iframe (TLS failed); disclosures via EGID widget (not touched) | n/a | EGID policy question |
| Zahraa Maadi (ZMID) | marketing site | **none** | — | — | — | 0 PDFs | no IR section | n/a | EGX/EGID/vendor only |
| GPI Urban Growth (GPIM) | eiud-eg.com | **none (no DNS)** | — | — | — | — | dead domain | n/a | EGX/EGID/vendor only |
| Egytrans (ETRS) | egytrans.com | not found | — | — | — | — | unreachable | n/a | — |
| Suez Cement (SUCE), delisted ~2021 | gone | Wayback 2006–2013 only | — | — | — | poor | — | n/a | **not recoverable publicly** |
| Al Ezz Dekheila (IRAX), delisted 2023 | via ezzsteel.com | fragments | partial | — | — | thin | — | n/a | **not recoverable to 5 years** |

## Summary

* **≥ 5 years of annual statements on the company's own site: 13 of 19
  listed names.**
  * COMI via a real browser or Wayback.
  * AFMC only just qualifies: Arabic, scanned, exactly 5 years.
* **With Wayback added: 15** (ORWE's and ESRS's histories survive only
  there).
* **No public source outside EGX: 5–6**, all small caps plus Eastern:
  POUL, KRDI, EAST, ZMID, GPIM, ETRS.
* **Quarterly:** the same 15. Most publish consolidated and standalone; EFID
  and ETEL publish both EAS and IFRS.
* **Text vs scanned (24 samples): 10 text, 1 scanned with an OCR layer, 13
  scanned images (~55%).**
  * Banks and TMG are text-native.
  * Signed auditor copies from food, telecom and industrials are photocopier
    scans.
  * The same company switches between years.
  * **OCR is mandatory for more than half the corpus**, including Arabic.
* **Delisted recovery:**
  * success for Ezz Steel (about 10 years via Wayback);
  * failure for Suez Cement and Al Ezz Dekheila.
  * **Lesson: archive while companies are still listed.**
* **Effort:** about 15–20 minutes per cooperative company for 5 years by
  hand, 30–40 with Wayback, about 5 hours for the 15 coverable names.
  Scripted, one listing-page adapter per site.
* **Shared IR platform:** Technologyverse (SWDY, EFID, ISPH, under
  `irfiles.technologyverse.com/<ticker>/`). One adapter covers several
  companies.

## Obstacles

1. Scanned PDFs are the majority.
2. Link rot from site rebuilds (Juhayna, Oriental Weavers, CAE, Ezz Steel).
   Wayback is the fallback.
3. **Wayback truncates large PDFs at exactly 1 MiB.** Check for the PDF end
   marker (`%%EOF`) and try other capture dates.
4. Bot protection (CIB Imperva; ADIB firewall), respected.
5. JavaScript or session-token listings (Elsewedy, CAE, AFMC, Telecom
   Egypt).
6. Unpredictable filenames everywhere except QNB and pre-2024 CIB.
7. **Small caps and Eastern have no IR documents.** Routes left: EGX
   (out of scope for automation), the EGID widget (policy), or
   aggregators (financialfilings.com, Tracenable; terms unread).
8. **LSE RNS** for GDR issuers (CIB, Edita, Ezz Steel, Telecom Egypt):
   stable and dated. Coverage not surveyed.

## Not measured yet (owner asked; next step)

The pilot measured **availability**, not **extraction accuracy**:
* missing fields per statement;
* figures matching the official document;
* end-to-end processing time.

Those need the extraction pipeline run on the sample PDFs (implementation
plan, step 3).

## Unverified

* ISINs; QNB's current ticker (QNBA or QNBE).
* Whether Ezz Steel's delisting has completed.
* CIEB FY2022; Palm Hills FY2022/FY2025.
* TMG English statements before 2020.
* CIB live in a normal browser.
* financialfilings.com and Tracenable contents.
* Whether ZMID, KRDI, GPIM or ETRS post statements anywhere besides EGX.
* RSS feeds.
