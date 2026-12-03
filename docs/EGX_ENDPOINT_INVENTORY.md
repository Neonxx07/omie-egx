# EGX BFF endpoint inventory — the authoritative evidence matrix

**This file is the single source of truth for what is *known* about each EGX
BFF endpoint, and how it is known.** Where another document disagrees with
this one about evidence state, this one is correct.

Everything below was re-derived on 2026-09-21 from capture files already on
disk. No endpoint was called to produce this document, with one exception
recorded in full under [The PDF attachment is not
reachable](#the-pdf-attachment-is-not-reachable).

## The distinction this file exists to enforce

A request URL appearing in a network log is **not** a captured response. The
earlier audit blurred the two, which made four endpoints look better evidenced
than they are and one look worse. The classification is therefore explicit:

| class | meaning |
|---|---|
| `CAPTURED_JSON` | a complete JSON response body is saved on disk |
| `CAPTURED_JSON_PARTIAL` | a real `200` body is saved, but **truncated** — the row schema is proven, the full payload is not |
| `BLOCKED_OR_REJECTED` | called, and the edge appliance refused it |
| `CODE_ONLY` | present in the frontend bundle; **never called**, no request and no response observed |

## The matrix

18 confirmed endpoints. `Confirmed` means the endpoint name was read out of
the frontend's own JS bundle or observed in a request — never guessed.

| Endpoint | Confirmed | Successful JSON | Blocked | Response schema | Data collected |
|---|---|---|---|---|---|
| `market-watch` | yes | **yes** | no | 25 rows × 48 fields | no |
| `market-status` | yes | **yes** | no | object, 3 fields | no |
| `market-summaries` | yes | **yes** | no | `marketCap` + 8 rows × 6 fields | no |
| `index-data` | yes | **yes** | no | `liveIndex` (8) + `dailyIndex` 61 × 2 + `intervalIndex` (empty) | no |
| `investor-statistics` | yes | **yes** | no | `investorsType` 4 × 10 + `invsetorsStatistics` 25 fields | no |
| `news-search` | yes | **yes** | no | 50 rows × 16 fields | no |
| `gold-market-watch` | yes | **yes** | no | 5 rows × 16 fields | no |
| `silver-market-watch` | yes | **yes** | no | 3 rows × 10 fields | no |
| `indices-summary` | yes | **yes** | no | object, 9 fields, **one index per call** | no |
| `index-since-inception` | yes | **yes** | no | 25 rows × 7 fields | **yes — CASE30 + CASE30USD, complete** |
| `egx30-weights` | yes | **yes** | no | `items` 31 × 5 fields | no |
| `egx30-usd-now` | yes | **yes** | no | object, 6 fields | no |
| `financial-statements-filter` | yes | **yes** | no | 14 rows × 11 fields | no |
| `price-volume-points` | yes | **partial** | no | 6 fields, from a truncated body | no |
| `financial-statements-paged` | yes | **no** | **yes** | unknown | no |
| `global-search` | yes | **no** | not tested | unknown | no |
| `global-autocomplete` | yes | **no** | not tested | unknown | no |
| `news-detail` | yes | **no** | not tested | unknown | no |

```
18 confirmed endpoints
        ├── 13 complete JSON captures
        ├──  1 partial JSON capture      (price-volume-points)
        ├──  1 blocked by the appliance  (financial-statements-paged)
        └──  3 never called at all       (global-search, global-autocomplete, news-detail)
```

## The negative list — the five without a complete JSON capture

**This list matters more than the matrix.** Every claim about these five is
weaker than it looks.

### 1. `price-volume-points` — **complete as of 2026-10-09** (history below)

**Superseded status.** A complete body was captured on 2026-10-09:
`?isin=<ISIN>&date=<days>` returns one unpaginated JSON document with the full
envelope (`data`, `success`, `message`, `totalCount`; paging fields null).
`date=12000` reaches **2005-07-10** for COMI (5,097 sessions). Close and
volume only, **raw / unadjusted** (ADR 0045). Collected by
`warehouse.price_history` under ADR 0046.

Measured behaviour worth knowing:

* **The window rule (measured 2026-10-29, 25 requests): for a young security,
  `Server Error: 500` means the window reaches back before its first trading
  day.** It is not a ban. GOUR (first session 2026-02-10) and KORA
  (2026-06-11) are confirmed by press reports of their debuts. It is not the
  whole story: AIFI (listed since 2012) and GPIM (listed since 2011, renamed
  from EIUD in 2025) also refuse long windows, for reasons not found, and KRDI
  answers 3,650 days with a first row five years later. The collector
  therefore steps the window down rather than trusting a listing date
  (`warehouse.price_history.WINDOW_LADDER`).
* Each run was refused after roughly 25 requests at 3-second pacing — a
  timeout, then an HTML page in place of JSON. Under ADR 0046 the run stops
  there and the refusal body is kept as evidence. **Confirmed 2026-10-29: the
  27th request of the day met F5's "Request Rejected" page** (the 26 before it
  were answered). On 2026-10-26/27 the first request was rejected; by 10-29
  plain requests were answered again, same `OMIE-egxdata` identity. So the
  appliance has a daily tolerance of about 25 requests, below OMIE's
  `DAILY_REQUEST_BUDGET` (40), and a rejection lifts within days. The Eye's
  backfill stops the day at 22 combined (`tools/omie_eye.py`, `EGX_TOLERATED`).

**Window probe, 2026-10-29** (`success` / rows / first session returned):

| Security | Window (days) | Result |
|---|---|---|
| GOUR | 180, 225, 247, 258, 264 | ok; at 264 the first row is **2026-02-10**, its first session |
| GOUR | 270, 365, 1095, 1500, 3650, whole archive | 500 |
| KORA | 143 | ok, 95 rows, first 2026-06-11 |
| KORA | 256, 482, 935, 1840, 3650, 6000 | 500 |
| AIFI | 4500 | ok, 2,969 rows, from 2014-06-15 |
| AIFI | 6000 | 500 |
| GPIM | 3650 | ok, 2,383 rows, from 2016-10-30 |
| GPIM | 6000 | 500 |
| KRDI | 3650 | ok, 1,132 rows, from 2022-01-25 |
| COMI | 400 | ok (control) |

* Slack: a window starting 4 days before the first session answered (GOUR 264
  d); one starting 10 days before did not (GOUR 270 d). The exact tolerance
  was not measured.
* Listing dates: GOUR 2026-02-10 (Enterprise, Business Today Egypt) and KORA
  2026-06-11 (Amwal Al Ghad) match. AIFI and GPIM are long-listed, so for them
  the 500 has another cause, not yet known.
* A window that works returns the whole history when its first row falls
  clearly after the window start (the security is younger than the window).
* GOUR's "+40% jump" on 2026-02-10 is its first EGX session, so no earlier
  history exists anywhere; OMIE already held all 172 sessions.

The original audit note follows.

#### Original note: partial, and the correction to the earlier audit

The earlier audit recorded this as having **no** response body. That is
wrong. `egx_chart_probe/responses.json` holds a real `200` response for
`?isin=EGS60121C018&date=180`, stored as a **5,000-character
`body_preview`** — a prefix, not the document. It does not parse as JSON
because it stops mid-string.

What the prefix does prove, from 24 complete row objects:

| field | type | note |
|---|---|---|
| `isinCode` | string | the key — **ISIN, not ticker** |
| `name` | string | English security name, repeated on every row |
| `nameAr` | string | Arabic name, repeated on every row |
| `tradeDate` | string | `2026-03-24T00:00:00` — ISO-8601, no timezone, midnight |
| `closePrice` | number | EGP |
| `tradeVolume` | integer | shares |

Rows in the prefix run 2026-03-24 → 2026-04-28, consistent with `date=180`
being a days-back window ending at the capture date.

**What is still unknown:** the envelope tail (`success`, `message`,
`totalCount`), the total row count, whether the series is sorted, whether a
non-trading day is omitted or emitted as a null, and whether any field appears
later in the document that is absent from the first 24 rows. Do not write a
collector against this schema without capturing a complete body first.

### 2. `financial-statements-paged` — blocked

Rejected at the **path** level by the F5 appliance, `HTTP 200` carrying a
`Request Rejected` page and a support ID, from inside a browser session that
had successfully called `financial-statements-filter` moments earlier.

**Evidence grade: recorded, not retained.** The support ID and response are
quoted in `FINANCIAL_STATEMENTS_DISCOVERY.md` from the live probe; the raw
body was not saved to a file. The finding stands on that record alone.

### 3–5. `global-search`, `global-autocomplete`, `news-detail` — never called

Each appears in a JS bundle with its parameter list. **No request to any of
them was ever made**, so there is no response, no status code, and no basis
for saying whether they work. They are not "untested because blocked" — they
are untested.

## The response envelope — not uniform

The previous write-up implied one envelope everywhere. **There are two.**

### Envelope A — twelve endpoints

```
{ data, success, message, totalCount, pageNumber, pageSize, totalPages }
```

### Envelope B — `index-since-inception` alone

```
{ data, success, message, totalCount, page, pageSize, totalPages,
  hasNextPage, hasPreviousPage }
```

It uses **`page`, not `pageNumber`**, and adds two booleans no other endpoint
has. This is the direct cause of the paging trap in `EGX_PAGINATION.md`: the
one endpoint with a different envelope is also the one whose paging metadata
lies. Requests must match its casing exactly — `pageNumber`/`pageSize` in the
POST **body**; `Page`/`PageSize` capitalised returns `400`.

On unpaged endpoints `pageNumber`, `pageSize` and `totalPages` are **`null`,
not `0`**. `totalCount` still carries a number, but it does not always mean
rows: it is `1` on the single-object endpoints (`market-status`,
`index-data`, `indices-summary`, `investor-statistics`, `egx30-usd-now`),
where it means "one object"; and a true row count elsewhere (`egx30-weights`
31, `market-summaries` 8, `gold-market-watch` 5, `silver-market-watch` 3).
A collector that reads `totalCount` as a row count is wrong on five of
thirteen endpoints.

`success` was `true` in every capture; **no capture shows `success: false`**,
so its failure behaviour is unobserved. `message` embeds server latency
(`"Retrieved 25 records out of 221 in 226ms"`), so it is nondeterministic and
must never be used as a cache key or compared between runs.

### Payload shape — four distinct shapes

| shape | endpoints |
|---|---|
| `data[]` — array of rows | `news-search`, `gold-market-watch`, `silver-market-watch`, `financial-statements-filter`, `index-since-inception` |
| `data{}` — one flat object | `market-status`, `indices-summary`, `egx30-usd-now` |
| `data{}` — named members | `index-data` (`liveIndex`, `dailyIndex`, `intervalIndex`), `investor-statistics` (`investorsType`, `invsetorsStatistics`), `market-summaries` (`marketCap`, `records`), `egx30-weights` (`items`) |
| `data.data[]` — **double-nested** | `market-watch` **only** |

`market-watch`'s outer `data` object carries nothing but a verbatim duplicate
of the four pagination integers already present at the top level.

### Three naming traps that will break a naive parser

1. **`invsetorsStatistics`** — EGX's own misspelling of "investors", in
   `investor-statistics`. Spelled correctly it does not exist.
2. **`indeX_DAY`, `indeX_OPEN`, `indeX_CLOSE`, `changE_PER`, `ytD_PERCENT`**
   — `egx30-usd-now` only. A case transform applied to `INDEX_DAY` has left
   the capital on the wrong letter.
3. **`"Finanical Statements"`** — the `section` literal in
   `financial-statements-filter`, misspelled and space-padded.

None of these is a transcription error in this document. They are what the
server sends.

### `index-data` — the series is not where its name suggests

`dailyIndex` is the **intraday** series: 61 points at 5-minute spacing,
09:58 → 14:55 on the capture date. `intervalIndex` was **empty** for
`interval=1`. `liveIndex` holds the session summary (8 fields:
`indexDay`, `indexOpen`, `indexClose`, `high`, `low`, `change`, `changePer`,
`ytdPercent`).

## RESOLVED 2026-09-29: `lastTradeDate` lags one session; the prices are current

**The open question below is answered.** An independent provider settles it:
Yahoo's daily bars match the EGX snapshot **exactly** — but for the session
*after* the date `lastTradeDate` prints.

Confirmed twice, on different dates, with no shared upstream:

| EGX capture | `lastTradeDate` says | Yahoo session with identical H/L/C/volume |
|---|---|---|
| writeTime 202609201534 | 2026-09-17 | **2026-09-20** — high, low, close and volume identical |
| writeTime 202609271534 | 2026-09-24 | **2026-09-27** — open, high, low, close and volume identical |

Volume matches to the individual share in both. EGX's `prevClose` also equals
Yahoo's *open* for the true session, which is what a correct previous close
would be.

*Figures withheld: raw EGX values are kept privately (`egx_data/evidence/`, gitignored) under ADR 0046 condition 2.*

**So the earlier weighted-constituent test was inconclusive for the right
reason** — it was asking whether the prices were the 17th's or the 20th's,
and the answer is the 20th: the figures are current as at `writeTime`, and
only the `lastTradeDate` *label* is stale by one trading session.

**For an ingester:** trust `writeTime` for recency, treat `lastTradeDate` as
unreliable, and do **not** stamp rows with it. The field remains constant
across all securities in a snapshot, so it was never a per-security last-trade
date either — that part of the finding stands.

## Original finding (retained): `lastTradeDate` is not a per-security date

**Status: the field is proven not to mean what its name says. What it does
mean is not yet settled.** Do not replace it with `writeTime`.

### What the captures show

Across **11 capture files and 31 distinct securities**, `lastTradeDate` is
`2026-09-17T00:00:00` — **the same value on every row of every capture**,
while `writeTime` is `"202609201534"` on every row.

| observation | evidence |
|---|---|
| `lastTradeDate` never varies by security | 31 of 31 securities, single distinct value |
| `writeTime` is **row-level**, and a **string** `yyyyMMddHHmm` | not an envelope field; `"202609201534"` = 2026-09-20 15:34 |
| the index feed had already rolled to 2026-09-20 | `index-data.liveIndex.indexDay = 2026-09-20`, 61 intraday points 09:58 → 14:55 |
| the market was closed when captured | `market-status`: `Closed`, `2026-09-20T20:50:48` |
| the gap is exactly one session | 2026-09-18 Friday, 2026-09-19 Saturday — EGX trades Sunday–Thursday |
| CASE30 has a full 2026-09-20 session | `indexClose` and `changePer` present for that session; and no rows for the 18th or 19th |

A genuine per-security last-trade date would vary: a thinly traded security
would carry an older date than CIB. It does not vary at all. The field is a
**snapshot-level date replicated onto every row**.

### What is not settled

Whether the *prices* in the snapshot belong to the 2026-09-17 session (so
`lastTradeDate` is truthful and the whole snapshot lags one session) or to the
2026-09-20 session (so `lastTradeDate` alone is stale).

A weighted test was run and **did not settle it**. Applying `egx30-weights`
to the `chgPer` of the constituents present gives an implied index move that
sits **between** CASE30's actual moves on 09-17 and 09-20, on **57.4% weight
coverage** from 12 of 31
constituents, drawn from a `SortBy=value` top-25 page that is biased toward
actives. The test is too weak to decide.

The independent check that would have decided it is unavailable: the EODHD
bitemporal store ends at **2026-08-26**, three weeks before the disputed
dates.

### What settles it

One browser capture: `market-watch` and `price-volume-points` for the same
ISIN in the same session, with the PVP series read to completion. PVP reports
a dated daily close per ISIN, so comparing the snapshot's `lastPrice` and
`prevClose` against PVP's closes for 2026-09-17 and 2026-09-20 identifies the
session directly.

### Until then

- Store `lastTradeDate` and `writeTime` **both**, unaltered.
- Do **not** stamp `market-watch` rows with the capture date.
- Do **not** treat `market-watch` as a source of daily bars.
- Treat the disagreement between `lastTradeDate` and the index feed's session
  date as a **flag on the record**, not as something to reconcile silently.

## The PDF attachment is not reachable *by an automated client*

> **Update 2026-09-21:** the operator obtained `344385_1.pdf` directly and it
> has been through `pdf_reader` — see
> [`EGX_FINANCIAL_PDF_TEST.md`](EGX_FINANCIAL_PDF_TEST.md). The attachment
> link is confirmed genuine (the file size matches the advertised 2,167 KB
> exactly). Everything below still holds for automated access.

`financial-statements-filter` rows reference their PDFs by an `href` inside
the `content` HTML. Following that href — verbatim, never constructed —
was attempted on 2026-09-21 for `/downloads/Bulletins/344385_1.pdf`:

| host | client | result |
|---|---|---|
| `beta.egx.com.eg` | curl, descriptive UA | `404`, Next.js HTML |
| `beta.egx.com.eg` | real browser, live session, cookies | `404`, Next.js HTML |
| `www.egx.com.eg` | curl, descriptive UA | **connection reset** |
| `www.egx.com.eg` | real browser (Chromium) | **connection reset** |

The bulletins live on the legacy host, which resets this network's
connections — the behaviour already recorded in
`docs/data-sources/egx-webservice.md`, and now confirmed to apply to a real
browser too, not only to command-line clients. The beta host, which does
serve the announcement metadata, does not serve the attachments it links to.

No User-Agent was masked and no attempt was made to get past the reset.
**The Phase 2 blocker is now Arabic OCR, not acquisition** — the one statement
obtained turned out to be a copier scan with no text layer.

## Where the evidence lives

Capture files are **gitignored** — `egx_data/` and `egx_recording/` — because
ADR 0026 records that EGX's terms prohibit redistribution. The paths below
exist on the operator's machine only.

| endpoint | capture |
|---|---|
| `market-watch` | `egx_recording/responses/0044_200_market-watch.txt` (+ 10 more) |
| `market-status` | `egx_recording/responses/0033_200_market-status.txt` |
| `market-summaries` | `egx_recording/responses/0038_200_market-summaries.txt` |
| `index-data` | `egx_recording/responses/0034_200_index-data.txt` |
| `investor-statistics` | `egx_recording/responses/0044_200_investor-statistics.txt` |
| `news-search` | `egx_recording/responses/0041_200_news-search.txt` |
| `gold-market-watch` | `egx_api_7.json` |
| `silver-market-watch` | `egx_2478278458603831319.json` |
| `indices-summary`, `index-since-inception`, `egx30-weights`, `egx30-usd-now` | `egx_new_endpoint_responses.json` |
| `financial-statements-filter` | `egx_recording/financial_statements/{request,response,metadata}.json` |
| `price-volume-points` | `egx_chart_probe/responses.json` — **truncated preview** |

Several `market-watch` captures are **byte-identical duplicates**
(`0044_…` and `0048_…`; `0042_…` and `egx_4919944849063524793.json`;
`0037_…` and `cib_8.json`). Eleven filenames are not eleven independent
observations.

## Re-check of the redesigned frontend — 2026-10-17

Two requests, honest `OMIE-egxdata` User-Agent, 3 s apart:

| request | result |
|---|---|
| `GET /robots.txt` | **`200` carrying the F5 `Request Rejected` page** (support ID 4562065021284900029) — a path-level rejection |
| `GET /en` | `200`, 71,878 bytes, the real page |

Under ADR 0046 the rejection ended the session: the 21 JS bundles the page
references were **not** fetched. Everything below is read from the saved
homepage, which embeds the site's complete English UI dictionary (33
namespaces) — so it says what the site *shows*, not which endpoint serves it.

### New since the 2026-09-21 inventory

| feature | UI evidence | matters because |
|---|---|---|
| **Stock market table with `Bid Vol`, `Bid`, `Ask`, `Ask Vol`, `Last`** | `MarketPage.table.columns` | **Level 1 quotes for equities.** The `market-watch` capture (48 fields, 2026-10-08) has **no** bid/ask field — so another endpoint, not yet identified, serves them. |
| Derivatives watch: index futures and single-stock futures, `Best Bid`, `Bid Quantity`, `Best Ask`, `Ask Quantity`, margin, settlement | `MarketPage` derivatives columns | a market not in the inventory at all |
| Bonds, sukuk, sovereign sukuk, T-bills, ETFs, mutual funds, P/E & dividend yield pages | site routes `/market/bonds/*`, `/market/pe-dy`, `/listed/*` | not in the inventory |
| **Excel export** on Index Since Inception (date range required) | `IndicesSinceInception.exportExcel` | a sanctioned bulk download for index history |
| Gold/silver: 30-day bid/ask history per provider | `GoldPrices.period30Days` | |
| Investors page: top buyer / top seller nationality | `InvestorsPage` | |
| **"EGX Portal" sign-in**: *"Sign in to access EGX market data and analytics."* | `Login` | what an account unlocks, and who may register, is unknown |
| "EXA" AI assistant ("Live Data") | `Common.aiChatWindow` | |

### Still absent from the whole UI dictionary

No Time & Sales, trade log, executed-trade list, aggressor side, or order-book
depth for equities ("Depth levels" belongs to the org chart). The site's own
notice: *"Data is provided for informational purposes and may be delayed."*

### Open

1. Which endpoint serves equity bid/ask — needs the JS bundles (static files,
   no data), in a later session.
2. Whether quotes are live or delayed, and their timestamp field.
3. What an EGX Portal account provides, and on what terms.

### `/en/listed/stocks` → two new endpoints — 2026-10-17

The page's own code (`chunks/68b762d8fb4af755.js`, `d76dd7eea9d414c7.js`)
calls `egxBffGet("stock-categories")` and `egxBffGet("stock-info")`. Each was
called **once** (plain HTTP, `OMIE-egxdata` UA, `x-egx-bff-request: 1`, 3 s
apart); both `200` JSON, envelope A, unpaged. Captures:
`egx_data/raw/discovery/2026-10-17/` (gitignored).

**`stock-info`** — 263 rows × 42 fields, one per listed security.

| field (server casing) | coverage | note |
|---|---|---|
| `isin`, `reuters`, `name`, `namE_A`, `sector`, `sectoR_A`, `seC_ID` | 263 | |
| `listinG_DATE` | 263 | 1958 → 2026; median 2003 — **a listing-date master for survivorship** |
| `listeD_SHARES` | 263 | shares outstanding as listed |
| `paR_VALUE` | 263 | |
| `lasT_TRADE_DATE`, `lasT_CP`, `lasT_VAL`, `lasT_VOL` | 237–263 | **per security** (unlike `market-watch`); see lag below |
| `markeT_CAP` | 263 | equals `listeD_SHARES × lasT_CP` exactly for 245/263 |
| `pe` | 206 | |
| `yield` | 75 | |
| `coupoN_COUNT`, `coupoN_VALUE`, `paY_DATE` | 191 | **meaning unverified** (count of distributions and last amount, probably) |
| `schedule` | 263 | 257 stocks, 2 funds, 2 rights issues, 1 ETF, 1 foreign stock |
| `curr` | 263 | 246 EGP, **17 USD** |
| index flags `casE30`, `egX30_CAP`, `egX50`, `egX70`, `egX100`, `egX20`, `egX_SP`, `djeG20`, `shariah`, `tamayouz`, `volatility`, `egx_Nilex`, `nile`, `cwpc`, `intraday`, `witH_HISTORY` | | `"Y"` or null |

**Lag — measured.** Called Saturday 2026-10-17, after the 2026-10-15 session.
221 rows carry `lasT_TRADE_DATE` 2026-10-14, and COMI's `lasT_CP` and
`lasT_VOL` match ESTHMR's **14 Oct** session to the share, not 15 Oct's
(values withheld; kept privately). So this feed is **one session behind, and its date is
truthful** — the opposite of `market-watch`, whose label lags but whose prices
are current.

**`stock-categories`** — membership lists `{symboL_CODE (an ISIN), name, namE_A}`:
`categoryA` 102 (most active; T+0, T+1, margin), `categoryB` 115, `categoryC`
0, `categoryD` 21 (inactive), `shortSelling` 32 (securities lending &
borrowing), `sme` 21.

Neither endpoint carries quotes, trades or depth. Both are **snapshots**:
history exists only if captured daily.

### Bid/ask labels — no data call found (2026-10-17, later)

`/en/market/market-watch` and its four page-only chunks were read. The page's
data calls are `market-watch` (with `Page`, `PageSize`, `Search`, `SortBy`,
`SortDescending`, `IsinList`) and `price-volume-points`; **neither the page
nor the stocks page uses the `Bid Vol / Bid / Ask / Ask Vol` labels**, and
`market-watch` has no bid/ask field. The labels may belong to a homepage
widget or be unused.

**Resolved the same day: no equity bid/ask exists in the frontend code.** The
homepage's 21 chunks were then read (owner-approved; plain HTTP, `OMIE-egxdata`
UA, 5 s apart, all `200`, no refusal — 35 EGX requests that day in total).
Across all 29 first-party chunks read, every bid/ask field belongs to the
**gold/silver board** (`gold`, `gold-market-watch`, `silver-market-watch`):
`bidPrice`, `askPrice`, `highBidPrice`, `highAskPrice`, `lowBidPrice`,
`lowAskPrice`, `lastUpdatedDate`, per provider, plus a 30-day bid/ask history.
No chunk maps an equity bid, ask or size; the `MarketPage.table` labels
(`Bid Vol`, `Bid`, `Ask`, `Ask Vol`) are referenced by no code read. The data
calls found on the homepage are `market-watch`, `market-status`,
`market-summaries`, `index-data`, `gold`, `gold-market-watch` and
`silver-market-watch` — all already inventoried except `gold`.

Not read: the derivatives page (its UI text names `Best Bid`/`Best Ask` with
quantities for **futures** contracts, not equities). **Conclusion: EGX's beta
site publishes no equity Level 1 quotes that OMIE has found.**

`stock-info` and `stock-categories` were added to the daily capture on
2026-10-17 (first scheduled run 2026-10-18), as reference sources.
