# DirectFN Egypt — what the public site actually serves

**Headline: the public "delayed" EGX table is a frozen snapshot of
2025-12-31. On 2026-09-28 that made it 271 days old, served under the heading
"Today Traded" with a note reading "All data are 15 minutes late during
market session."**

The numbers are *accurate* — they reconcile exactly against an independent
source for their true date. They are simply not current, and the site
publishes nothing that would let a consumer discover that.

## How the date was established

Two independent confirmations, neither relying on the other.

**1. COMI's row against a stored EODHD bar.** All five available fields
match, including volume to the individual share:

| field | DirectFN "Today Traded" | EODHD 2025-12-31 |
|---|---|---|
| open | *withheld* | identical |
| high | *withheld* | identical |
| low | *withheld* | identical |
| last / close | *withheld* | identical |
| volume | *withheld* | identical, to the share |

*Figures withheld: raw EGX values are kept privately (`egx_data/evidence/`, gitignored) under ADR 0046 condition 2.*

**2. The EGX30 figure on `/Default.aspx` against our CASE30 history:**

| field | DirectFN | CASE30 2025-12-31 |
|---|---|---|
| index close | *withheld* | identical, to the cent |
| change | *withheld* | identical |
| change % | *withheld* | identical |

**Stability:** two fetches six seconds apart were byte-identical — 251 of 251
symbols unchanged. This is a static file, not a slow feed.

For contrast, EGX's own BFF at the same moment had COMI materially higher,
with a `lastTradeDate` of 2026-09-24.

## The public request

```
GET https://www.directfn.com.eg/tradingData.aspx
Accept: text/html,application/xhtml+xml
User-Agent: OMIE-egxdata/0.1 (…; contact: set OMIE_CONTACT)
```

| property | value |
|---|---|
| method | `GET`, no body, no parameters |
| authentication | **none** — and none was attempted |
| response | `200`, `text/html; charset=utf-8`, ~237 KB uncompressed |
| structure | one server-rendered `<table>`, 251 data rows |
| pagination | none |
| timestamp | **none anywhere on the page** |

Raw captures: `egx_data/raw/marketdata/directfn/*.html` with a sibling
`*.request.json` recording `"authenticated": false`.

### Is the data client-rendered?

No. The table is in the served HTML. `delayed.aspx` additionally carries a
251-symbol marquee (symbol, price, change %) in the same markup, at the same
vintage. No AJAX call, no JSON endpoint, no GraphQL — a plain `GET` returns
everything.

Playwright was therefore **not** used. §6 asks for a browser only if the data
is genuinely client-rendered; it is not.

## Response schema — what actually arrives

Ten columns:

| column | mapped to |
|---|---|
| Company Name | `provider_name_raw` |
| Symbol | `provider_symbol` |
| Open | `open` |
| Last | `last` |
| High | `high` |
| Low | `low` |
| Change | `change` |
| Change % | `change_percent` |
| Volume | `volume` |
| Turnover | `turnover` |

Market identifier: **none** — the site is Egypt-only, so EGX is implicit.
Symbols are bare EGX trading codes (`COMI`, `AIFI`, `TMGH`). **No ISIN
anywhere**, so identity binds on symbol + printed company name, and the ISIN
comes from OMIE's registry.

## Documented vs actually public (§8)

DirectFN's literature lists fifteen fields for the delayed EGX feed. Nine
arrive.

| field | classification |
|---|---|
| symbol, open, high, low, last, change, change %, volume, turnover | **ACTUALLY_CAPTURED** |
| best_bid_price, best_bid_quantity | **NOT_PUBLIC** |
| best_ask_price, best_ask_quantity | **NOT_PUBLIC** |
| last_trade_quantity | **NOT_PUBLIC** |
| vwap | **NOT_PUBLIC** |

No empty column was created for the six absent fields. They are `None` with
the reason recorded, and `DirectFNProvider.documented_field_availability()`
returns this table so the gap stays checkable rather than remembered.

## Other public pages

| page | content | vintage |
|---|---|---|
| `/tradingData.aspx` | the 251-row table | 2025-12-31 |
| `/delayed.aspx` | product description + marquee | 2025-12-31 |
| `/Default.aspx` | gainers, decliners, most active, 33 sector indices, EGX30 / EGX30 Capped / EGX30 TR | 2025-12-31 |
| `/Announcements.aspx` | **timed out** on 2026-09-28 (40 s, 0 bytes); not retried hard |
| `/dfnWeb.aspx` | product page; carries a login and a subscribe link |

### Market summary (§9)

`/Default.aspx` provides gainers, decliners, most active and sector indices —
but **no market-wide totals**: no active date, no total volume, no turnover,
no trade count, no counts of advancing/declining issues. EGX's own BFF
`market-summaries` provides all of those. **Not normalised**, because the
DirectFN side of the comparison does not exist.

### Index data (§10)

EGX30 (close, change and change % — values withheld), plus EGX30 Capped and EGX30 TR, plus 33
sector indices. No high, low, open, volume, turnover or timestamp. Compared
against CASE30 above: an exact match on the three available fields, for
2025-12-31.

### Announcements (§12)

`Announcements.aspx` did not respond. **UNKNOWN** — one attempt, not retried.

### Market depth and time & sales (§13)

**NOT PUBLIC.** No public page exposes Level II, best bid/offer or time and
sales, and no demo was found. `/dfnWeb.aspx` and the `pro9` / `pro10` /
`pro10Plus` pages are product descriptions carrying a login and a subscribe
link. Classification: **SUBSCRIPTION_REQUIRED**. Nothing behind the login was
touched.

### Historical data (§14)

**NOT PUBLIC.** No public interface offers a date range, a history query or a
download. The single table is one session, and even that is undated.

## Data quality

The feed's own internal consistency, as flagged by the collector:

| security | flag |
|---|---|
| AIFI | `low <x> is above another price on the row` — the low exceeds the open |
| TMGH | `low <x> is above another price on the row` — the low exceeds the open |
| COMI | none |

Two of three rows are internally inconsistent. **The rows are kept and
flagged, not dropped** — a provider's own inconsistency is a true fact about
that provider.

COMI's turnover ÷ volume gives an implied VWAP inside the day's range, so
the row is self-consistent.

*Prices in the flag messages and the implied VWAP are withheld for the same
reason as the figures above.*

## Reconciliation (§17)

**Against EGX BFF, live:**

| field | DirectFN | EGX BFF (2026-09-24) | result |
|---|---|---|---|
| open | *withheld* | *withheld* | `UNCOMPARABLE` |
| high | *withheld* | *withheld* | `UNCOMPARABLE` |
| low | *withheld* | *withheld* | `UNCOMPARABLE` |
| last | *withheld* | *withheld* | `UNCOMPARABLE` |
| volume | *withheld* | *withheld* | `UNCOMPARABLE` |
| turnover | *withheld* | *withheld* | `UNCOMPARABLE` |
| vwap | — | — | `UNCOMPARABLE` |

`UNCOMPARABLE`, not `MISMATCH`: DirectFN states no date, so it cannot be
established that these describe the same session. **Date before price** is
enforced in code — the price arithmetic is never reached.

**Against EODHD at the snapshot's true date**, after dating it externally:

| field | DirectFN | EODHD 2025-12-31 | result |
|---|---|---|---|
| open / high / low / last | *withheld* | identical | `MATCH` |
| volume | *withheld* | identical | `MATCH` |
| turnover | *withheld* | — | `MISSING` |

Overall `MATCH`. This is the useful half of the finding: **DirectFN's
arithmetic is sound; only its freshness is broken.**

## Access and terms

| item | finding |
|---|---|
| `robots.txt` | **404** — no crawl directives exist. Absence is not permission; the collector paces at 5 s regardless |
| authentication | none used, none attempted |
| rate | one request per collection, sequential |
| terms of use | **not read** — gates any scaling, exactly as for Mubasher |

`/privacy_policy.aspx` exists and was not read. No terms-of-use page was
located from the navigation; this should be resolved before any wider use.

## Verdict

**Research-only.** Not primary, not secondary, not supplemental for live or
recent market data.

The blocking defect is not accuracy — it is that a source publishing no
timestamp, while asserting a 15-minute delay, cannot be used for anything
time-sensitive. A consumer has no way to know the data is nine months old
without an external reference, and if an external reference is required to
date it, the reference is the better source.

It would become interesting if DirectFN's page starts updating, or if a
licensed feed with genuine timestamps becomes available. The adapter,
freshness model and reconciliation built here would serve either without
change.
