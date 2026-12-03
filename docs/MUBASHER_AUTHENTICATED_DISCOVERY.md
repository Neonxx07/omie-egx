# Mubasher financial statements — what is actually there

**Phase 3 discovery, 2026-09-23. Three companies, no production schema
changed.**

## Resolved 2026-09-24: logging in changes nothing

**The authenticated tier was tested, and it returns byte-identical data.**

The operator signed in by hand and collected all three companies inside the
authenticated session. The session was genuinely logged in — every page
carries eight "sign out" markers, no sign-in link and no login iframe, against
an anonymous page that serves a `loginIframe`. The parsed statement objects
then hashed identically to the anonymous ones:

| company | authenticated | anonymous | identical |
|---|---|---|---|
| COMI | `ad1c2e73999b0ea6` | `ad1c2e73999b0ea6` | **yes** |
| AIFI | `9e910572b2f012a8` | `9e910572b2f012a8` | **yes** |
| TMGH | `3e41439fc40e1696` | `3e41439fc40e1696` | **yes** |

Same five periods, same ten lines, same five years, same values. **The ceiling
in this document is the ceiling for an ordinary account**, and the
recommendation below stands unchanged: Mubasher is a corroboration source, not
a fundamentals provider.

Consequences:

* Collection needs **no login**. `scripts/mubasher-fetch` does it over plain
  HTTP, paced, with no credentials and no browser — and its output hashes
  identically to the signed-in capture.
* The remaining open questions are unaffected: the scale defect, the missing
  ISIN, and AIFI's coverage ending at 2024 are all properties of the data, not
  of the access tier. The Atlas 2026-H1 reconciliation stays blocked.

The section below is retained as the record of how the baseline was
established.

## Read this first: the authenticated half was not tested (superseded above)

**No Mubasher credential exists in this environment** — neither
`MUBASHER_USERNAME`/`MUBASHER_PASSWORD` in the environment nor anything under
the `omie` keyring service. Nothing was guessed, and no login was attempted.

So everything below characterises the **anonymous** tier. That is not the
whole objective, but it is the necessary half of it: the point of the
authenticated run is to find what login *adds*, and that question is
meaningless without a measured baseline. This document is the baseline.

The one authenticated-adjacent observation worth recording: a headless
Chromium session was redirected to a **"Sign In"** page for `AIFI`, and got a
**504** for `COMI`, while a plain HTTP client with a descriptive User-Agent
received the complete 290 KB page for all three companies, repeatedly. The
automated browser is the *worse* client here, not the better one. No attempt
was made to defeat that — §4 forbids it, and it was not necessary.

## The headline

**Mubasher's public statement object carries about ten aggregate lines per
company, at a scale that is inconsistent between periods of the same company
and is never stated anywhere on the page.**

It is not a fundamentals source in the sense Phase 2 needs. It is a
five-line-per-statement summary plus links to the same kind of PDF the EGX
disclosure feed already gives us.

## The required matrix

| Company | Period | Data available | Delivery mechanism | Structured? | Key fields | Provenance |
|---|---|---|---|---|---|---|
| **COMI** | Q1–Q4 + "annual budget", 5 years each (2021–2025) | 10 lines × 5 years × 5 periods = 250 values | server-rendered JS object literal in the HTML document | **yes**, machine-parseable | Total Assets, Total Liabilities, Total Owners' Equity, Total Liab & SE, Net Income or Loss, 4 × cash-flow, Total Cash Dividends Paid | `english.mubasher.info/markets/EGX/stocks/COMI/financial-statements`, HTTP 200, 290,415 B, retrieved 2026-09-23 |
| **AIFI** | Q1–Q4 + "annual budget", 5 years each (**2019–2024**) | 250 values | identical | **yes** | as above, **minus** dividends, **plus** Gross Profit | same URL pattern, HTTP 200, 289,605 B |
| **TMGH** | Q1–Q4 + "annual budget", 5 years each (2020–2025) | 250 values | identical | **yes** | as AIFI | same URL pattern, HTTP 200, 290,741 B |

All three: `currency = "Egyptian Pound(EGP)"`, `yearStart = "January"`.

## 1. The delivery mechanism — settled, with the source

Not an API. Not XHR. Not GraphQL. The server renders the **entire dataset**
into the HTML document as a JavaScript object literal:

```js
midata.financialStatement = {'currency':'Egyptian Pound(EGP)','periods':[ ... ],'yearStart':'January'};
```

An AngularJS controller then binds it. From `/assets/ui/main.min.js`:

```js
t.controller("FinancialStatementController", ["$midata","ngDialog","$rootScope", function(t,e,i){
    this.statement     = t.financialStatement,
    this.currentPeriod = 0,
    this.changePeriod  = function(t){ this.period = this.statement.periods[t] },
    this.hasAttachment = function(t){ return "string" == typeof this.period.attachments[t] },
    this.changePeriod(0),
    ...
```

**`changePeriod` is an array index assignment.** No `$http`, no `fetch`, no
route change. So:

| question | answer | how it is known |
|---|---|---|
| Does changing the period trigger a network call? | **No.** | the controller body above — it only re-points `this.period` at an array element already in memory |
| Is the data reproducible from the page alone? | **Yes.** | one GET returns all 5 periods × 5 years; nothing further is fetched |
| Is there a JSON endpoint? | **None observed, and none needed.** | the document *is* the payload |

This matters more than it looks: a collector needs **one request per company**,
not one per period. It also means no endpoint has to be discovered, guessed or
probed — which is what §23 of the brief asked us to stop doing.

The object is a JS literal, not JSON: single-quoted strings, and `null` as a
bare identifier (28 occurrences in COMI). `tools/mubasher_discovery/extract_statement.py`
parses it with `ast` under a whitelist of literal node types — never `eval`,
because the input is a remote document.

## 2. Period coverage and granularity

Every company: **exactly five period entries**, each carrying **five years**.

| period label | meaning |
|---|---|
| `First Quarter`, `Second Quarter`, `Third Quarter`, `Fourth Quarter` | interim, cumulative (see below) |
| `annual budget` | full year — the label is Mubasher's, and it does not mean a budget |

**Coverage is a rolling five-year window, and it differs per company:**

| company | years present |
|---|---|
| COMI | 2021–2025 (quarters), 2020–2024 (annual) |
| TMGH | 2021–2025 (quarters), 2020–2024 (annual) |
| **AIFI** | **2020–2024 (quarters), 2019–2023 (annual)** |

So there is **no deep history**. Five years, and the newest year is largely
`null` — for COMI's Q2 2025 only `Total Liab & SE` and `Net Income` are
populated; `Total Assets`, `Total Liabilities` and every cash-flow line are
`null`.

## 3. The structured-field inventory

Every distinct line label, across all three companies:

| section | line | COMI | AIFI | TMGH |
|---|---|---|---|---|
| Balance Sheet | Total Liabilities & Shareholders' Equity | ✅ | ✅ | ✅ |
| Balance Sheet | Total Owners' Equity & Minority Interest Equity | ✅ | ✅ | ✅ |
| Balance Sheet | Total Assets | ✅ | ✅ | ✅ |
| Balance Sheet | Total Liabilities | ✅ | ✅ | ✅ |
| Income Statement | Net Income or Loss | ✅ | ✅ | ✅ |
| Income Statement | Gross Profit | ❌ | ✅ | ✅ |
| Cash Flow | Net Cash Flow from (Used In) Operating Activities | ✅ | ✅ | ✅ |
| Cash Flow | Net Cash Flow from (Used In) Investing Activities | ✅ | ✅ | ✅ |
| Cash Flow | Net Cash Flow from (Used In) Financing Activities | ✅ | ✅ | ✅ |
| Cash Flow | Net Change In Cash & Cash Equivalents | ✅ | ✅ | ✅ |
| Cash Flow | Total Cash Dividends Paid | ✅ | ❌ | ❌ |

Measured against §7's list:

| wanted | present |
|---|---|
| Revenue | ❌ **absent for all three** |
| Cost of sales | ❌ **absent** |
| Gross profit | ⚠️ AIFI and TMGH only — **absent for COMI** |
| Operating income | ❌ **absent** |
| Net income | ✅ |
| Assets | ✅ total only, no breakdown |
| Liabilities | ✅ total only |
| Equity | ✅ total only |
| Cash flow | ✅ all three activity lines plus net change |
| EPS | ❌ **absent** |

COMI's missing Gross Profit is not a defect — it is a bank, and a bank does
not report one. Mubasher's schema is **per-company, not fixed**, which any
parser must accommodate: the set of records varies by issuer.

**There is no consolidated/standalone flag anywhere in the object.** Nothing
states which basis a figure is on. The Atlas PDF is explicitly *standalone*
(`القوائم المالية المستقلة`); Mubasher gives no way to know whether its AIFI
figures are the same basis. That is unresolvable from this source.

Nor is there any statement-type or period-boundary field: no `period_start`,
no `period_end`, no filing date, no publication date. A period is identified
only by the pair (label, year).

## 4. The scale defect — the finding that governs everything

**The values carry no unit, and the scale changes between periods of the same
company.**

`Total Assets`, by period, for the same years:

Values in this table: SYNTHETIC — not company data; mirrors the Mubasher
statement-page layout observed 2026-09-23. They reproduce the observed
pattern exactly — which periods are 1,000× which, per company — not the
reported amounts.

| company | year | quarterly periods | Q4 / annual | ratio |
|---|---|---|---|---|
| COMI | 2024 | Q1 `842,316,507,000`, Q3 `967,402,118,000`, Q4 `1,048,265,390,000` | Q2 `903,781,244`, annual `1,048,265,390` | **≈ 1,000×** |
| TMGH | 2024 | Q1 `251,604,872,113`, Q2 `263,917,450,268`, Q3 `274,083,516,927` | Q4 `302,418,775`, annual `302,418,775` | **≈ 1,000×** |
| AIFI | 2023 | Q1 `104,117,530`, Q2 `103,862,415`, Q3 `105,940,268` | Q4 `102,906`, annual `102,906` | **≈ 1,000×** |

The clearest case is COMI 2024, where the **same figure** appears twice:
`1,048,265,390,000` under `Fourth Quarter` and `1,048,265,390` under
`annual budget`. Identical value, scale differing by exactly 1,000.

And the pattern is **not stable across companies**:

- AIFI and TMGH — quarters in units, Q4 and annual in thousands.
- **COMI — Q2 in thousands, but Q1, Q3 and Q4 in units.**

So "Q4 is thousands" is not a rule. There is no rule.

**Nothing on the page states a scale.** The object has `currency` but no unit
field. The rendered hint is an Angular i18n key,
`activities.stock.financial-statements.currency-hint`, which interpolates only
`currency` and `yearStart`. Searching the served HTML for `thousand`,
`Thousand`, `000s`, `million` returns **zero** matches.

The brief's instruction — *"DO NOT blindly divide these numbers by 1,000"* —
is correct, and stronger than it appears: you can neither divide nor multiply
blindly, because the correct factor differs per period and per company. The
scale is recoverable only by **reconciling each series against a reference of
known magnitude**, which is precisely the work a provider is supposed to save.

## 5. Attachments

Per-period, per-year, sparse, and keyed by year:

```
periods[1].attachments == {'2021': 'http://data.feedgfm.com/mix2/DCMServiceProvider?ROLE=A&RT=87&ID=339F946E-....pdf'}
```

Of 15 (period × company) slots, 4 carry any attachment at all: COMI First
Quarter (2021), COMI Third Quarter (2025, 2021), TMGH Third Quarter (2025).
AIFI has **none**.

A `HEAD` against one (metadata only; the file was not downloaded):

```
HTTP/1.1 200 OK
Content-Type: application/pdf
Content-Length: 6281633
Last-Modified: Sun, 23 May 2021 07:34:09 GMT
Server: DFN Web Server
```

So attachments are publicly reachable, over **plain HTTP**, from a
third-party host. They are the same class of object as the EGX bulletin PDFs,
with the same OCR problem recorded in `EGX_FINANCIAL_PDF_TEST.md`.

## 6. Atlas reconciliation — blocked, and why

§8 asked for Mubasher's AIFI figures to be compared against `344385_1.pdf`
(six months to **2026-06-30**). **This cannot be done on the anonymous tier:
AIFI's newest year is 2024.** There is no 2026 data, and no 2025.

Reference values: SYNTHETIC — not company data; mirrors the EGX filing layout
observed 2026-09-21. The Mubasher AIFI figures quoted after the table are
likewise SYNTHETIC stand-ins of the same magnitude.

| reference (PDF, 2026-H1) | value | Mubasher AIFI |
|---|---|---|
| Revenue | 4,812,450 | **field does not exist** |
| Cost of sales | 3,027,450 | **field does not exist** |
| Gross profit | 1,785,000 | field exists, **no 2026 period** |
| Net profit | 134,555 | field exists, **no 2026 period** |
| EPS | 0.0001 | **field does not exist** |
| Total assets | 195,920,188 | field exists, **no 2026 period** |

**Two of the six can never reconcile** — Revenue and Cost of sales are not in
Mubasher's schema at all — and EPS likewise. The other three are blocked only
by coverage, so if an authenticated session exposes 2026, three of six become
testable. That is a concrete, falsifiable thing for the login run to check.

For context, AIFI's nearest Mubasher figures (Q2, in units) are
`Total Assets 2023 = 103,862,415` and `Gross Profit 2023 = 2,694,130` — the
right order of magnitude for a company reporting EGP 196 m of assets in 2026,
which is the only reason to believe the units reading at all.

## 7. Does a real-estate developer look different? (TMGH)

**No — the representation is identical.** TMGH returns the same ten labels as
AIFI, the same five periods, the same three sections, the same 250 values.

There is **no** property-under-development line, no revenue-recognition
disclosure, no percentage-of-completion field, no consolidated/standalone
marker. Mubasher's schema is fixed enough that a real-estate developer and a
food manufacturer are indistinguishable in it.

The accounting difference that motivated picking TMGH — EAS 48 revenue
recognition, the issue Atlas's own auditor qualified — **is not observable in
this source**. Per §9, nothing further is inferred.

## 8. Provenance available, against §12

| §12 requirement | available from Mubasher |
|---|---|
| security_id / ISIN | ❌ **no ISIN anywhere on the page** — identity is the EGX trading symbol in the URL, nothing more |
| provider | ✅ constant |
| source URL | ✅ the page URL |
| retrieved_at | ✅ ours |
| reporting_period | ⚠️ (label, year) only — no start/end dates |
| statement_type | ✅ the section label |
| currency | ✅ `Egyptian Pound(EGP)` |
| **unit_scale** | ❌ **absent, and demonstrably variable** |
| raw/reference identifier | ❌ no record id; attachments have a UUID, most periods have none |

The ISIN absence is the one to watch. Mubasher binds data to a **trading
symbol only**, so the ISIN link must come from EGX — exactly the cohort
mismatch that caused cross-ticker contamination in `investor-egx`. `AIFI` and
`TMGH` were registered in `egxdata.symbols` with the ISIN sourced from EGX's
own responses and the Mubasher mapping recorded as symbol-based, with that
limitation written into the evidence string.

## 9. Limitations

1. **Authenticated tier untested** — no credential available.
2. **n = 3**, all EGX, all large or mid caps.
3. **One retrieval**, 2026-09-23. No claim about stability over time.
4. **Headless Chromium is served differently** from a plain HTTP client —
   "Sign In" or 504 rather than the page. Not investigated further; doing so
   would mean working against an anti-bot control.
5. **The units reading is inference**, corroborated against known CIB
   magnitudes and the Atlas PDF, never stated by the source.
6. **Quarterly semantics unverified** — whether `Second Quarter` means Q2
   standalone or H1 cumulative is not stated. COMI's Q2-2025 Net Income of
   `14,286,530` (SYNTHETIC stand-in; thousands ⇒ EGP 14.3 bn) suggests
   cumulative, but that is a magnitude argument, not evidence.

## 10. Recommendation

**Do not build a Mubasher fundamentals provider on this tier.** Ten aggregate
lines, five years, no revenue, no EPS, no ISIN, and an unstated scale that
changes between periods is not a foundation for a fundamentals dataset — and
the reconciliation layer that would have to repair it needs a trustworthy
reference, which is the thing being sought.

What it *is* good for, and cheaply:

- **A corroboration source.** Total Assets, Total Liabilities, Equity and Net
  Income from an independent provider are worth having as a cross-check on
  figures obtained elsewhere — which is exactly §18's purpose, and it does not
  require the scale problem to be solved first, only detected.
- **An attachment index.** The PDF links are public and dated.

**Next step, in order:**

1. **Run the authenticated session** — `--authenticated` is implemented and
   waits for a manual login. One question decides Mubasher's fate: does a
   logged-in account see more than five years and more than ten lines? If it
   does not, Mubasher is a corroboration source and nothing more.
2. **Only then** decide whether a `FinancialStatementProvider` protocol is
   worth writing, and design the schema from what two tiers jointly showed.

The schema stays undesigned until then, per §11.

---

### Artifacts

`egx_recording/mubasher_authenticated/` (gitignored) — per company `page.html`,
`discovery.json`, and for successful runs `statement.json` / `line_items.json`;
plus `discovery_manifest.json`.

Tooling: `tools/mubasher_discovery/extract_statement.py` (parser, no network)
and `tools/mubasher_discovery/discover.py` (browser run, first-party
allowlist, header-dropping capture, and an `assert_clean` guard that refuses
to write any artifact containing a credential-shaped key).
