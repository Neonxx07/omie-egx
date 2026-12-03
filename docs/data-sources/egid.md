# EGID — Egypt for Information Dissemination

**Used for:** nothing. Investigated 2026-09-20; **no adapter built.** See
ADR 0038.

**Access verdict: REGISTRATION REQUIRED, and the anonymous subset is
ACCESS UNCLEAR.** Every market-data endpoint returns `401 Unauthorized`
without a token. A small number of endpoints return `200` anonymously, but
EGID's own OpenAPI document declares Bearer security globally, so those
responses contradict the operator's stated intent and are treated as
misconfiguration rather than as an offer.

## Who EGID is

From `egidegypt.com` (fetched 2026-09-20):

> EGID is a fully owned subsidiary of the Egyptian Exchange (EGX), has over
> the past 25 years acted as the **sole authorized data provider** for EGX
> market data.

This matters more than any technical finding below. EGID is not a third party
who happens to carry EGX data — it is EGX's own commercial data arm, selling
feeds to brokerages, data vendors, custodians and institutional investors.
The posture ADR 0026 records toward EGX's terms is therefore the governing
one here, not a separate question.

## What was tested, and how

Starting point: `https://ticker.egidegypt.com/index.html`, which is a Swagger
UI page. Its inline configuration names one spec, `/swagger/v1/swagger.json`
— a linked file, so enumerating the API is reading published documentation
rather than guessing endpoints.

Requests identified themselves with a named User-Agent and were spaced three
seconds apart. No authentication was attempted, no credentials were guessed,
no rate limit or access control was probed for weaknesses. A `401` was
accepted as the answer and not investigated further.

`robots.txt` returns `404`, so no crawl directives exist to respect or
violate. Absence of a `robots.txt` is not permission.

## The API surface

`swagger.json` (56,771 bytes) declares **119 paths** across four families:
`/api/Feed/` (real-time), `/api/DelayedFeed/`, `/api/GlobalMarket/`, and
`/api/Settings/`.

**Security is declared globally:**

```json
"security": [{ "Bearer": [] }]
"securitySchemes": { "Bearer": { "type": "apiKey", "name": "Authorization", "in": "header" } }
```

Not one path overrides it. **EGID's own document says every endpoint requires
a token.**

`POST /api/Settings/GetToken` takes `AuthenticationParameterReqDto`:
`{ "Username": string, "Password": string }`. A username and password, issued
by EGID — not a self-service API key. Nothing on `egidegypt.com` offers
public registration; the site's calls to action are "CONTACT US" and a ticket
form, and it carries a `go-pricing` stylesheet. This is a B2B sales process.

## Empirical results, 2026-09-20

Anonymous requests, no `Authorization` header.

| endpoint | HTTP | bytes | content |
|---|---|---|---|
| `DelayedFeed/getAllMarketWatchNames` | **200** | 82,816 | 319 symbols: `SYMBOL_CODE` (ISIN), Arabic + English names, Reuters code |
| `DelayedFeed/getTickerInfo` | **200** | 346,587 | **233 symbols × 63 fields** — full OHLCV snapshot, see below |
| `GlobalMarket/getGDRChanges` | **200** | 802 | 7 GDR lines (CBKD, TEEG, EFGD, OIH…), all values `0.0` |
| `GlobalMarket/getExchangeRate` | **200** | 1,965 | FX buy/sell with `Last_Refreshed` timestamps |
| `Settings/getMyIP` | **200** | 15 | the caller's public IP |
| `DelayedFeed/getMarketStatus` | **401** | — | — |
| `DelayedFeed/getTodayMarketWatch` | **401** | — | — |
| `DelayedFeed/getMarketWatchForSymbol` | **401** | — | — |
| `DelayedFeed/getTodaySymbolTrades` | **401** | — | — |
| `DelayedFeed/getMarketDepth` | **401** | — | — |
| `DelayedFeed/GetSymbolHistories` | **401** | — | — |
| `DelayedFeed/GetSymbolStatistics` | **401** | — | — |
| `DelayedFeed/getSymbolGraphData` | **401** | — | — |
| `DelayedFeed/GetEGXINDICESDETAILS` | **401** | — | — |
| `DelayedFeed/getIndexHistory` | **401** | — | — |
| `Feed/GetMarketStatus` | **401** | — | — |

Of the seven endpoints an adapter was requested for, **one**
(`getAllMarketWatchNames`) responds anonymously. The other six do not.

Raw responses and status codes were captured to a scratchpad directory during
the investigation and are **deliberately not committed**. EGID asserts
copyright over this content; committing payloads would be the redistribution
`docs/BRIEF.md` §3 forbids. The table above records status, size and shape,
which is what a later reader needs.

## What `getTickerInfo` contains

This is the finding that makes the legal question urgent rather than
academic. 233 rows, 63 fields each, including:

- **Prices**: `OPEN_PRICE`, `HIGH_PRICE`, `LOW_PRICE`, `CLOSE_PRICE`,
  `LAST_TRADE_PRICE`, `PREVIOUS_CLOSE`, `REF_PRICE`, `vwap`
- **Volume**: `TOTAL_VOLUME`, `TOTAL_VALUE`, `TOTAL_TRADES`, `AVG_5Day`,
  `AVG_30Day`, `AVG_90Day`
- **Book**: `BID_PRICE`, `BID_VOLUME`, `ASK_PRICE`, `ASK_VOLUME`,
  `TOTAL_BIDS`, `TOTAL_ASKS`
- **Limits and state**: `HIGH_PRICE_LIMIT`, `LOW_PRICE_LIMIT`, `SYMBOL_STATE`
- **Fundamentals**: `EPS`, `PE_RATIO`, `DIVIDEND_YIELD_PERC`, `MARKET_CAP`,
  `LISTED_SHARES`, `PAID_SHARES`, `FACE_VALUE`, `FREE_FLOAT`
- **Classification**: `ENG_DESC` / `sector_id` (sector), `MARKET_ID`,
  `CATEGORY`
- **Index membership**: `EGX_INDEX30`, `EGX_INDEX70`, `EGX_INDEX100`,
  `egx_shariah`

Two of those would matter enormously if they were usable. `sector_id` is the
field the store's universe table lacks. And `EGX_INDEX30` is *index
membership*, which archived daily would accumulate into the point-in-time
constituent series that Gap C2 in `docs/design/path-to-first-signal.md`
calls unpurchasable at any tier.

It is a snapshot of today only. `GetSymbolHistories` — the history endpoint —
is `401`, so nothing anonymous reaches backwards. An archive would begin
empty and fill forward, which does not repair any history already missing.

## Why the 200s are not treated as permission

An endpoint returning data is not the same as an operator offering it. Four
things point the same way:

1. **EGID's own spec declares Bearer security on every path.** The `200`s
   contradict the operator's stated intent. When a service's documentation
   and its behaviour disagree, the documentation is the better evidence of
   what is permitted.
2. **The split is not a coherent public tier.** `getTodayMarketWatch` is
   `401` while `getTickerInfo` returns a superset of the same data. No
   deliberate free tier is shaped like that.
3. **EGID sells this data commercially**, as the sole authorized EGX
   provider. A free anonymous feed of the full market snapshot would
   undercut its own product.
4. **No published Terms of Use.** The site carries "Copyright © 2026 EGID.
   All rights reserved." and no terms page was found.

`docs/BRIEF.md` is explicit: *"If a source's legal/technical access is
unclear, STOP and report it."* It is unclear, so this stops here.

This is the same judgement ADR 0026 applied to the `egx` PyPI package, which
spoofed a browser User-Agent to get past a block. The technique differs — we
would merely be calling an endpoint that answers — but the principle is the
same: **do not build on access the operator did not mean to give.**

## What would change this

One email to EGID via `egidegypt.com`'s contact form, asking two questions:

1. Are the endpoints currently answering anonymously intended to be public,
   and may they be used for private research and archived locally?
2. What does a `GetToken` credential cost for a non-commercial research user,
   and what does it unlock?

Either answer is progress. A "yes" to (1) makes a narrow adapter buildable
immediately and hands the project a sector field and a forward-accumulating
index-membership series. A "no" closes the lead honestly and costs nothing.
An answer to (2) prices the only identified route to EGX history that is not
EODHD.

## Status of specific questions asked

| question | answer |
|---|---|
| Which `DelayedFeed` endpoints work anonymously | `getAllMarketWatchNames`, `getTickerInfo`. All others tested: `401` |
| Which require `GetToken` | Every market-data endpoint, and per the spec, all 119 |
| What `GetToken` requires | `Username` + `Password`, issued by EGID |
| Public registration | **None found.** Contact form and sales process only |
| Historical data anonymously | **No.** `GetSymbolHistories`, `getIndexHistory`, `getSymbolGraphData` all `401` |
| Trades / depth / symbols / intraday | Trades `401`, depth `401`, **symbols `200`**, intraday `401` |
| Rate limits | Not established — too few requests made to observe one, and probing for one would be abuse |
| Timestamps / delay behaviour | Not established for the market feed, which is `401`. `getExchangeRate` carries `Last_Refreshed` with `+03:00` offset (Africa/Cairo) |
| Terms permit research/archive | **No published terms found.** Unresolved, and the reason this stops |
