# Financial-data vendors for EGX companies: due diligence (2026-10-30)

* **Method:** public pages only. No API key, no sign-up, nobody contacted;
  prices read on 2026-10-30.
* **[UNVERIFIED]** marks marketing copy, third-party claims or inference.

## EODHD (owner-approved due diligence; no purchase)

* **Fundamentals API**
  ([docs](https://eodhd.com/financial-apis/stock-etfs-fundamental-data-feeds)):
  * statements: balance sheet, income statement, cash flow, yearly and
    quarterly;
  * fields: totalRevenue, costOfRevenue, grossProfit, operatingIncome,
    ebitda, netIncome, totalAssets, totalLiab, totalStockholderEquity,
    totalCashFromOperatingActivities, dividendsPaid;
  * **no bank-specific fields documented** (net interest income,
    provisions).
* **Dates:** each entry has `date` and `filing_date`, **neither defined**.
  Unknown whether `filing_date` is publication or load time.
* **History:** non-US from 2000, but *"minor companies have the last 6
  years and 20 quarters"*. Expect the short window for most EGX names
  [UNVERIFIED per ticker].
* **Restatements:** not documented. Assume overwritten (no as-first-reported).
* **Cost and limits:**
  * 10 API calls per fundamentals request.
  * Bulk Fundamentals needs the quote-only "Extended Fundamentals" plan and
    returns only the **last 4 quarters and 4 years**.
  * Single-ticker calls for ~225 EGX names fit easily in the daily quota.
* **Delisted:** `exchange-symbol-list/EGX?delisted=1`. Fundamentals only for
  companies **delisted after 2018** (before: prices only).
* **EGX coverage evidence:**
  * the [EGX exchange page](https://eodhd.com/exchange/EGX) lists 277
    active tickers;
  * public summary pages for COMI and SWDY show EPS and a latest-release
    date;
  * **market cap shows 0** and revenue and EBITDA are blank. A quality
    warning, possibly a free-view limit.
  * No count of EGX names with statements is published; the free key gets
    403.
* **Pricing** ([personal](https://eodhd.com/pricing),
  [commercial](https://eodhd.com/commercial-pricing)):

  | plan | price | fundamentals |
  |---|---|---|
  | Personal Fundamentals Data Feed | $59.99/mo or $599.90/yr | yes |
  | Personal All-in-One | $99.99/mo or $999.90/yr | yes |
  | Commercial internal use | $399/mo or $3,990/yr | yes |
  | Enterprise | $2,499/mo | — |
* **Terms, quoted:**
  * Personal ([terms](https://eodhd.com/financial-apis/terms-conditions)):
    non-professional users may *"store, manipulate, and analyze the data
    for private, non-commercial purposes"*. They may not *"[sell, resell,
    retransmit, redistribute,] display… or grant access to the Information…
    whether in its original or repackaged form"*.
  * Commercial internal use: *"data may only be used inside your
    company… Displaying it or sharing it with people outside your company
    is not permitted."*
  * **Derived data (ratios, scores, rankings, signals) is not addressed.** A
    public signal could count as "repackaged form". Ask in writing.
* **⚠ Terms changed since OMIE's 2026-08-16 reading.** The
  "delete within one month after the subscription ends" clause and the
  "prior written approval" route for professional users are no longer on
  the page. `docs/data-sources/eodhd.md` quotes the old text and needs
  re-dating. Ask about retention in writing.

## Comparison

| provider | EGX coverage evidence | history / quarterly / delisted | pub dates / restatements | delivery | cost | licence (internal / derived / display) | verdict |
|---|---|---|---|---|---|---|---|
| **EODHD** | 277 active tickers; partial fields | "minor" 6y/20q? · yes · after 2018 | `filing_date` undefined / undocumented | API; bulk = 4Q/4Y | $599.90/yr personal; $3,990/yr commercial | private / **silent** / prohibited | **cheapest; test with a sample first** |
| **S&P Global MI (Capital IQ, Xpressfeed)** | Feeds Simply Wall St (~220 EGX companies) and StockAnalysis: small caps have FY2021–25; COMI has 20 quarters | Pro "10–40 years" [UNVERIFIED for EGX] · yes · likely | vendor claims fast updates / unknown | terminal, feed, API | quote; ~$1.5k+/mo API [third-party, UNVERIFIED] | contract | **best public coverage evidence; request a quote** |
| StockAnalysis (S&P data, retail) | as above | — | — | web; 1 Excel download a day | $99/yr | *"personal, manual use… may not use bots, scripts, scrapers"*; no competing database | **manual spot checks only** |
| **LSEG (Worldscope, Workspace, Datastream, Zawya)** | Zawya claims 5,000+ Egyptian companies [third-party] | long; inactive companies included [UNVERIFIED] | as-reported/restated possible [UNVERIFIED] | terminal, API, feed | quote | contract | **strong option; request a quote** |
| FactSet | Supplies TradingView's EGX statements | ? | ? | terminal, feed | quote | internal only | request a quote |
| Bloomberg | no public count | ? | ? | terminal | ~$30k/yr/seat [UNVERIFIED] | restrictive | overkill |
| **Decypha (Mubasher)** | Egypt single-country tier; "normalized statements for listed and private companies" | not stated | ? | web, Excel add-in; no API stated | Egypt tier $600/yr (**"launching soon"**); Investor $3,750/yr | terms not found | **ask for a sample** |
| AskBorsa | B2B API | 5y claimed | alerts claimed | API | $500–2,000/mo | personal plans only; summaries are their IP | option |
| Mubasher public | ~10 lines, 5y | — | no | HTML | free | — | corroboration only (as before) |
| Twelve Data | 263 EGX stocks listed | **no statements for EGX** (page-derived) | — | API | Pro tier | — | no |
| Financial Modeling Prep | no evidence of Egypt | — | — | — | — | — | no |
| Alpha Vantage, Finnhub | absent or unmapped | — | — | — | — | — | reject |
| Argaam | Saudi and GCC; Egypt not named | — | — | — | quote | — | likely no |
| TradingView, Investing.com | have EGX statements | — | — | web | — | terms forbid storing or reuse | reference only / reject |
| Arab Finance, Thndr, brokers' research | no data product found | — | — | — | — | — | not a source |
| EGID | market data to vendors; **no fundamentals product found** | — | — | — | — | — | prices, not statements |

## Shortlist (surveyor)

1. **EODHD Fundamentals, $599.90/yr personal:** cheapest and already
   integrated. Get a sample and written answers before paying.
2. **S&P Global MI:** the strongest coverage evidence; probably 10× the
   cost or more. Its quality can be spot-checked by hand on StockAnalysis.
3. **LSEG Worldscope/Zawya:** deepest MENA history historically;
   point-in-time data may be possible.
4. **Decypha:** Egypt-focused and cheap, but not yet on sale.
5. **AskBorsa B2B.**

## Draft requests (NOT sent; for the owner)

**A. EODHD** (support@eodhistoricaldata.com, cc sales@eodhistoricaldata.com)

> Subject: EGX (Egyptian Exchange) fundamentals — sample request and
> licensing questions before subscribing
>
> Hello,
>
> I'm an individual investor considering the Fundamentals Data Feed (or
> All-in-One) mainly for Egyptian Exchange (EGX) companies, which I
> research for my own investing. Before subscribing, could you help with:
>
> 1. **Sample:** full `/api/v1.1/fundamentals/` JSON for COMI.EGX,
>    HRHO.EGX, TMGH.EGX, ETEL.EGX, SWDY.EGX, ABUK.EGX, EFIH.EGX, JUFO.EGX,
>    ORWE.EGX, KRDI.EGX and one EGX ticker delisted after 2018
>    ([owner to choose]).
> 2. **Coverage:** how many EGX tickers (active and delisted) have income
>    statement, balance sheet and cash-flow data, and the earliest annual
>    and quarterly period?
> 3. **Dates:** what exactly do `date` and `filing_date` mean? Is
>    `filing_date` the company's publication date or your ingestion date?
> 4. **Restatements:** when a company restates, is the earlier figure
>    overwritten or kept? Is as-first-reported history available?
> 5. **Banks:** do EGX banks (e.g. COMI) get bank-specific fields such as
>    net interest income and loan-loss provisions?
> 6. **Units/basis:** are values in EGP units, consolidated or standalone?
> 7. **Licence:** under the personal plan, may I compute and keep my own
>    ratios, scores and rankings for private use? Would sharing aggregate
>    statistics or derived signals (no raw figures) count as "repackaged
>    form"? Which tier would allow displaying derived results? What
>    retention rule applies after a subscription ends?
>
> Thank you,
> [Name]

**B. S&P Global Market Intelligence and/or LSEG** (sales forms; also works
for Decypha)

> Subject: EGX fundamentals — sample data and licence terms for a
> single-user research platform
>
> Hello,
>
> I run a private, single-user research platform covering the Egyptian
> Exchange and am evaluating standardized financial-statement data.
> I would appreciate:
>
> 1. A sample (annual and quarterly; as-reported and standardized if both
>    exist) for COMI, HRHO, TMGH, ETEL, SWDY, ABUK, EFIH, JUFO, ORWE, KRDI
>    and one delisted EGX company of your choice.
> 2. The number of EGX companies covered (active and inactive), history
>    depth, and whether each period carries its publication date and keeps
>    restated versions (point-in-time).
> 3. Delivery options (API, bulk file, Excel) and indicative pricing for
>    one user.
> 4. Licence terms for: internal analysis and storage; derived ratios,
>    scores and signals; and any display of derived (non-raw) results.
>
> Best regards,
> [Name]

Sources: as linked above, plus
[delisted data](https://eodhd.com/financial-apis/delisted-stock-companies-data-2),
[bulk fundamentals](https://eodhd.com/financial-apis/bulk-fundamentals-api-via-extended-fundamentals-plan),
[licence comparison](https://eodhd.com/financial-apis/commercial-vs-personal-license-use),
[COMI summary](https://eodhd.com/financial-summary/COMI.EGX),
[Twelve Data XCAI](https://twelvedata.com/exchanges/XCAI),
[StockAnalysis COMI](https://stockanalysis.com/quote/egx/COMI/financials/income-statement/),
[StockAnalysis terms](https://stockanalysis.com/terms-of-use/),
[Simply Wall St Egypt](https://simplywall.st/stocks/eg),
[Decypha packages](https://english.mubasher.info/decypha-packages),
[Argaam catalog](https://developer.argaam.com/catalog),
[LSEG Worldscope](https://lseg.com/en/data-analytics/financial-data/company-data/fundamentals-data/worldscope-fundamentals),
[Investing.com terms](https://www.investing.com/about-us/terms-and-conditions).
