# How Mubasher's public financial-statement page delivers its data

**Answer: it does not fetch anything. The whole dataset is server-rendered
into the HTML document.**

Established 2026-09-23/24/26. Every claim below cites a file under
`egx_data/raw/` or `egx_recording/` — both gitignored, so the paths exist on
the operator's machine only.

## The public request

```
GET https://english.mubasher.info/markets/EGX/stocks/{SYMBOL}/financial-statements
Accept: text/html,application/xhtml+xml
User-Agent: OMIE-egxdata/0.1 (…; contact: set OMIE_CONTACT)
```

| property | value |
|---|---|
| method | `GET`, no body |
| parameters | **none** — the symbol is a path segment |
| authentication | **none required** |
| pagination | **none** |
| response | `200`, `text/html;charset=utf-8`, ~290 KB uncompressed |

Evidence: `egx_data/raw/financials/mubasher/{COMI,AIFI,TMGH}/*.request.json`,
each recording `"authenticated": false` alongside the page digest.

## What carries the data

A single JavaScript object literal in a `<script>` tag:

```js
midata.financialStatement = {'currency':'Egyptian Pound(EGP)','periods':[ … ],'yearStart':'January'};
```

An AngularJS controller binds it. From `/assets/ui/main.min.js`:

```js
t.controller("FinancialStatementController", ["$midata","ngDialog","$rootScope", function(t,e,i){
    this.statement     = t.financialStatement,
    this.currentPeriod = 0,
    this.changePeriod  = function(t){ this.period = this.statement.periods[t] },
    this.hasAttachment = function(t){ return "string" == typeof this.period.attachments[t] },
    this.changePeriod(0), …
```

**`changePeriod` is an array index assignment.** No `$http`, no `fetch`, no
route change. Changing the period selector re-renders from memory.

### What was ruled out, and how

| candidate | verdict | evidence |
|---|---|---|
| JSON/XHR endpoint | **no** | a clean-browser capture recorded 111 first-party requests on load; the only XHR/fetch are site chrome — `api/2/countries/eg/header/market-pulse`, `api/v1/marketStatus/EGX`, `api/v1/userProfile/detailedProfile`, `assets/i18n/en.json`. None carries statements. `egx_data/raw/mubasher/discovery/COMI/discovery.json` |
| GraphQL | **no** | no GraphQL request or payload in any capture |
| pagination | **no** | all five periods × five years are in the first response |
| a second request per period | **no** | the controller source above |
| downloaded document | **partly** — see attachments |

The decisive argument needs no capture at all: **one `GET` returns all 250
values.** Data that required a later request could not already be in the first
response.

## The delivery mechanism is a *literal*, not JSON

Single-quoted strings, and `null` as a bare identifier (28 occurrences in
COMI). `json.loads` cannot read it. `egxdata.providers.mubasher_parse` parses
it with `ast` under a whitelist of literal node types — never `eval`, because
the input is a remote document.

## Access limitation: a browser is served something different

| client | result |
|---|---|
| plain HTTP, descriptive User-Agent | `200`, full page, repeatedly, all three companies |
| headless Chromium | a **`Sign In`** interstitial (~6.8 KB) or a Cloudflare **504** |

Observed on 2026-09-23 and again 2026-09-26. **This is why the production
collector uses plain HTTP and not Playwright** — the simpler client is also
the one that works. No attempt was made to look less automated; that would be
evading a bot control, which §3 rules out.

Recorded as a provider status rather than worked around: a sign-in page
yields `INVALID_RESPONSE`, never a silent empty result.

## Response structure

```
{ currency, yearStart, periods: [ { label, year, years[], attachments{}, sections: [ { label, records: [ { label, values{ year: number|null } } ] } ] } ] }
```

Five periods per company, each carrying five years:

| period label | meaning |
|---|---|
| `First/Second/Third/Fourth Quarter` | interim |
| `annual budget` | **the full year, not a forecast** — its figures equal the Fourth Quarter figures for the same year, verified identical to the digit on COMI 2024 |

Three sections: `Balance Sheet`, `Income Statement`, `Cash Flow`.

## Fields that exist

Ten labels across the three companies. This is the complete list — nothing
was added that Mubasher does not provide.

| section | line | COMI | AIFI | TMGH |
|---|---|---|---|---|
| Balance Sheet | Total Assets | ✅ | ✅ | ✅ |
| Balance Sheet | Total Liabilities | ✅ | ✅ | ✅ |
| Balance Sheet | Total Owners' Equity & Minority Interest Equity | ✅ | ✅ | ✅ |
| Balance Sheet | Total Liabilities & Shareholders' Equity | ✅ | ✅ | ✅ |
| Income Statement | Net Income or Loss | ✅ | ✅ | ✅ |
| Income Statement | Gross Profit | ❌ | ✅ | ✅ |
| Cash Flow | Operating / Investing / Financing activities | ✅ | ✅ | ✅ |
| Cash Flow | Net Change In Cash & Cash Equivalents | ✅ | ✅ | ✅ |
| Cash Flow | Total Cash Dividends Paid | ✅ | ❌ | ❌ |

**Absent for every company: Revenue, Cost of sales, Operating income, EPS**,
and any breakdown of assets, liabilities or equity.

The record set is **per company, not fixed** — COMI has no Gross Profit
(it is a bank), and only COMI has dividends paid. A parser must accept a
varying set.

## Currency and units

`currency` is `"Egyptian Pound(EGP)"` on all three. **There is no unit field,
and the scale is inconsistent between periods of the same company:**

Values in this table: SYNTHETIC — not company data; mirrors the Mubasher
statement-page layout observed 2026-09-23. The 1,000× pattern per period and
per company is the observed one; the amounts are not.

| company | year | quarterly periods | Q4 / annual |
|---|---|---|---|
| COMI | 2024 | Q1 `842,316,507,000`, Q3 `967,402,118,000`, Q4 `1,048,265,390,000` | Q2 `903,781,244`, annual `1,048,265,390` |
| TMGH | 2024 | Q1–Q3 in units (`251`–`274` bn) | Q4 and annual `302,418,775` |
| AIFI | 2023 | Q1–Q3 in units (`103`–`106` m) | Q4 and annual `102,906` |

COMI 2024 total assets appear as **both** `1,048,265,390,000` and
`1,048,265,390` — the same figure, 1,000× apart. And the pattern is not stable
across companies: COMI puts Q2 in thousands and Q1/Q3/Q4 in units; the other
two put only Q4 and annual in thousands.

Searching the served HTML for `thousand`, `000s`, `million` returns **zero**
matches. The rendered hint is an Angular i18n key
(`activities.stock.financial-statements.currency-hint`) interpolating only
currency and fiscal-year start.

**Consequence:** `unit_scale` is `null` on every stored row, with
`unit_scale_reason` attached. Nothing is rescaled anywhere in the pipeline.

## Consolidated vs standalone

**Not stated anywhere in the object or the page.** Stored as
`consolidation = unknown`. The Atlas filing states standalone
(`القوائم المالية المستقلة`) on its title page; Mubasher gives no equivalent,
so its rows cannot claim either.

## Interim semantics are unresolved

Nothing says whether `Second Quarter` means Q2 standing alone or the six
months to June. `period_end` is therefore derived (2025-06-30) and
**`period_start` is left null**, because choosing one would halve or double
every interim flow figure.

## Attachments

Per period, per year, sparse, on a third-party host over plain HTTP:

```
http://data.feedgfm.com/mix2/DCMServiceProvider?ROLE=A&RT=87&ID=<UUID>.pdf
```

A `HEAD` on one returned `200 application/pdf`, `Content-Length: 6281633`,
`Last-Modified: Sun, 23 May 2021`. Of fifteen (company × period) slots, four
carry any attachment. AIFI has none. These are the same class of scanned
document as the EGX bulletins — see `EGX_FINANCIAL_PDF_TEST.md`.

## Errors observed

| condition | what the collector records |
|---|---|
| Cloudflare `504` | `TRANSPORT_ERROR`, retried (bounded) |
| request timeout | `TIMEOUT` |
| sign-in interstitial at `200` | `INVALID_RESPONSE`, **not** retried |
| `403` / `401` | `NOT_PERMITTED`, **not** retried |
| `404` | `SYMBOL_UNSUPPORTED` |
| object present but empty | `SCHEMA_ERROR` |

The statements host was unreachable for roughly three hours on 2026-09-24
while the login host answered in 0.28 s — so the outage was path-specific, not
an IP block.

## Permitted-use status

### robots.txt — read 2026-09-26

`https://english.mubasher.info/robots.txt` exists. Three findings, all acted on:

| finding | consequence |
|---|---|
| `/markets/` is **not** disallowed | the collected path is permitted |
| `User-agent: *` → **`Crawl-delay: 5`** | **the default interval was raised from 3 s to 5 s** to match it |
| **`Disallow: /api/`** | the JSON endpoints behind the page are off limits — a second, independent reason this collector reads the HTML page |

`Disallow: /` appears only under a "Bad bots we block" heading naming
AhrefsBot, BLEXBot and SEOkicks-Robot; it does not apply to `*`.

Also disallowed and therefore never touched: `/*/search`, `/*/news-search`,
`/*/companies-search`, `/services/`, `/dwr`, `/mobileapp`, and every
customer-account and alert path.

### Terms of use — still unread, and it gates scaling

`robots.txt` is a crawling directive, not a licence. **Mubasher's terms of
use have not been read**, so nothing is yet established about redistribution
or derived works. Before collection widens beyond this controlled set,
somebody must read them and record the finding, exactly as
`docs/data-sources/egx.md` did for EGX. Scaling to 221 companies is a terms
question before it is a technical one.
