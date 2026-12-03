# Official Egyptian routes to EGX company financial statements (2026-10-30)

**Method:**
* No requests to www.egx.com.eg.
* A handful of plain, honestly identified requests to MCDR, FRA (one public
  PDF), CBE, a few company IR sites and the Wayback CDX index.
* Every block was recorded and respected.
* Downloads stayed in the session scratchpad.

## Already established by OMIE (not re-tested)

* **`financial-statements-filter` (beta BFF):** an announcement feed, not
  fundamentals.
  * ~15 rows reaching back **~4 months only**, whatever the date parameters.
  * Net profit appears only inside a sentence.
* **`financial-statements-paged`:** F5-blocked.
* **Statement PDFs:** live on www at `/downloads/Bulletins/{id}_n.pdf`
  (ids independent of announcement codes).
  * Large caps (CIB) are text-native.
  * The Atlas filing was a scan; OCR recovered 0 of 12 figures.
* **`news-search`:** reported 1,940 rows. Paging backwards is untested; it
  was WAF-rejected on 2026-10-17.
* **EGID:** 401 on the API, no published terms, outreach not sent
  (ADR 0038).
* **FRA:** WAF on `robots.txt`.

## New findings

1. **No XBRL in Egypt yet.**
   * EGX announced XBRL e-disclosure with EGID "by 2025" (Daily News Egypt,
     2024-01-16).
   * On 2025-12-21 the chairman said EGX had only *begun contacting*
     specialist firms, and that it "will provide the data from listed
     companies' statements to investors" (Al Mal).
   * No go-live, no mandate. Filings remain PDFs.
2. **EGID sells a "Fundamental data" product**
   ([egidegypt.com/market-data](https://www.egidegypt.com/market-data.html)):
   * contents: financial statements, shareholder structure, board and AGM
     reports, governance/ESG, free-float and corporate-actions reports,
     company news;
   * real-time data is licensed "Display or Non-Display";
   * price, depth, delisted coverage, format and terms are **unpublished**.
   * `docs/outreach/egid-data-inquiry.md` asks only about trades and depth,
     and must be extended to this product.
3. **Company websites are an official channel but not an archive.**
   * Statements must be posted on EGX screens and the company website
     *"until publication of the next financial statements"*.
   * An annual summary must run in an Arabic daily newspaper.
   * Shareholder structure goes to EGX/FRA within 10 days of quarter end.
   * Source: Baker McKenzie guide, 2026-02-01, secondary.
4. **The Wayback Machine holds EGX bulletin PDFs** (CDX index only, no
   content fetched):
   * ≥ 3,943 unique `/downloads/Bulletins/*.pdf` captures with HTTP 200
     (query capped):

     | year | captures |
     |---|---|
     | 2013 | 117 |
     | 2014 | 804 |
     | 2015 | 559 |
     | 2016 | 432 |
     | 2017 | 394 |
     | 2018 | 3 |
     | 2019 | 34 |
     | 2020 | 173 |
     | 2021 | 711 |
     | 2022 | 472 |
     | 2023 | 244 |

   * None after 2023.
   * It includes companies that have since delisted.
   * **EGX's terms still attach to the content**, so retrieval needs EGX's
     written permission.
5. **Large IR sites block automated clients**, and their libraries are deep:
   * CIB: Incapsula; annual reports from 2013, quarterly decks 2016–2025.
   * EFG Holding: F5; per-quarter consolidated and standalone PDFs.
   * Telecom Egypt and Eastern Company: captcha.
   * CBE: rejection page.

   Every block was respected. **Owner download in a browser is the route.**
6. **MCDR:** per-company data only behind an investor login. No statements.
7. **GAFI and the commercial registry:** no published statements; extracts
   only for parties with a legal interest.
8. **CBE:** sector aggregates only. Whether Law 194/2020 kept the
   bank-publication clause of the 2019 draft is unverified.
9. **LSE RNS:** GDR issuers (CIB, EFG Holding, others) file results there,
   free to view.
10. **AUC library:** alumni access on site only. Which databases it licenses
    is unverified.

## Source matrix

| source | financial data | depth | delisted | format | access (verified) | cost | private research / derived / display |
|---|---|---|---|---|---|---|---|
| EGX BFF `financial-statements-filter` | announcement + net profit + PDF link | **~4 months (rolling)** | no | JSON | works via BFF | free | owner-accepted under ADR 0046 / EGX terms forbid "derivative works" / no |
| EGX BFF `news-search` | all disclosures | unknown (1,940 rows) | unknown | JSON | WAF-rejected 2026-10-17; backwards paging untested | free | as above |
| EGX `/downloads/Bulletins` PDFs | full statements | unknown | unknown | PDF | www out of scope for automation; owner by hand | free | personal viewing and one printed copy |
| Wayback copies of EGX bulletins | same PDFs | 2013–2023, sparse | **yes** | PDF | index checked | free | EGX terms apply; needs permission |
| **EGID Fundamental data** | statements, ownership, actions, free float, governance | unverified | unverified | unverified | product page only; API 401 | unpublished | display/non-display licence; terms unpublished |
| company IR sites | statements, annual reports, decks | large caps 10+ years | usually removed | PDF, text-native | **manual browser download**; automation blocked | free | issuer copyright on documents; derived figures likely lower risk (**unverified legally**) |
| LSE RNS (GDR issuers) | results announcements | years | former GDR issuers | HTML/PDF | public | free | LSE terms unread |
| statutory newspaper summary | annual summary | long | yes | print/scan | not checked | archive fees | publisher copyright |
| FRA, MCDR, GAFI, CBE | not company statements | — | — | — | — | — | not routes |
| EMIS, LSEG/Zawya, Capital IQ | standardized | varies | often | API/terminal | paywall | paid | vendor licence |

## Ranked recommendation (surveyor)

1. **Capture forward from EGX now, within ADR 0046.**
   `financial-statements-filter` keeps only ~4 months, so it must be
   captured daily or lost. The owner downloads each new PDF by hand. Spend
   one request testing whether `news-search` pages backwards; stop if
   blocked.
2. **Company IR libraries, downloaded by the owner** for EGX 30 and the
   holdings first. Text-native, free, deep for large caps.
3. **EGID Fundamental data licence.** The only official structured route
   that could include history and delisted companies. Extend the EGID
   inquiry: depth, delisted coverage, format, non-display private licence,
   derived-signal rights, price.
4. **Write to EGX (info@egx.com.eg)** for permission covering private
   storage and derived research, including the Wayback bulletin copies.
   That would unlock 2013–2023 statements, delisted companies included.
5. **LSE RNS** for GDR issuers, as a cross-check.
6. **Direct IR emails** for old years and delisted firms (low response
   expected).
7. **Watch the EGX XBRL project.**

## Unverified

* EGID terms and depth.
* `news-search` backwards paging.
* www archive depth.
* Wayback PDF contents.
* AUC database list.
* Law 194/2020 bank clause.
* IR site terms.
* Whether EGX fact books carry per-company figures.
* FRA listing-rule text (the summary rests on Baker McKenzie).

Sources: [Al Mal 2025-12-21](https://almalnews.com/2090288/),
[Daily News Egypt 2024-01-16](https://www.dailynewsegypt.com/2024/01/16/egx-to-adopt-xbrl-system-by-2025/),
[xbrl.org](https://www.xbrl.org/news/egyptian-exchange-revolutionises-financial-transparency-with-xbrl/),
[EGID market data](https://www.egidegypt.com/market-data.html),
[Baker McKenzie](https://resourcehub.bakermckenzie.com/en/resources/cross-border-listings-guide/europe-middle-east--africa/egyptian-exchange/topics/continuing-obligationsperiodic-reporting),
[CBE aggregate (Daily News Egypt)](https://www.dailynewsegypt.com/2026/10/10/financial-position-of-banks-operating-in-egypt-climbs-to-egp-27-661trn-in-q2-2026-cbe/),
[AUC alumni access](https://library.aucegypt.edu/access-and-membership/alumni),
[EFG statements](https://beta1.efghermes.com/investor-relations/financial-statements),
[EMIS profile](https://www.emis.com/php/company-profile/EG/Emaar_Misr_For_Development_Company_SAE__اعمار_مصر__en_2315208.html).
