# EGX.news ("EGX Live" on RapidAPI) — evaluated 2026-10-17, not activated

**Question:** can EGX.news supply EGX trade prints, aggressor side and Level 2
depth that OMIE may use?

**Answer: not on present evidence.** It *claims* real-time "execution prints"
and "Level 2 order book queues", but names no upstream source, shows no EGX or
EGID licence, has an anonymous operator, and its API documentation could not
be read. Its public sample file is 1-minute bars, not trades. It is registered
in `microstructure.capability` as `Access.UNVERIFIED`, which can never
unlock a feature.

**Method.** Public pages only: robots.txt read first (disallows `/api//` and
`/cdn-cgi/` only); no sign-up, no key, no API call. Quotes below came through
a summarising fetch tool (≈125-character excerpts) and should be spot-checked
in a browser before being relied on.

## What it claims (egx.news/en/our-data)

| claim | wording |
|---|---|
| live feed | "live bids, asks, execution prints, turnover, and cumulative Level 2 order book queues" |
| Level 2 | "Cumulative Level 2 Order Book Stacks" |
| daily history | "$1.00 USD per stock (complete daily history for all 276 stocks since IPO / dating back to 1994)" |
| intraday | 1-minute bars; 1-minute index series "available 2026-08-17 to 2026-10-15" at $0.10 per index-day |
| tick data | "institutional tick datasets" — enterprise only, by email, no public price |
| API | links `rapidapi.com/manwilbahaa/api/egx-live`, "Free developer tier included" |

## What could not be verified

| item | status |
|---|---|
| upstream source; EGX/EGID licence | **not stated** on /our-data, /about, /terms, /privacy, /disclaimer. /about: "independent … not officially affiliated with regulatory stock exchanges" |
| operator | anonymous: "© 2026 EGX News", support@egx.news, RapidAPI account `manwilbahaa` |
| API endpoints, fields, free-tier quota, rate limits, API terms | **unreadable** — the RapidAPI listing renders by JavaScript; only its title was retrievable |
| trade-print schema, aggressor side, depth levels, snapshot vs update | **not stated** |
| timestamps | "09:00–15:30 CLT" (CLT undefined); real-time claimed, delay not stated |

**The public sample contradicts the description.** `sample-data/COMI_2026-08-10.csv`
has `Date,Time,Open,High,Low,Close,Volume` — no value column, no time zone —
with duplicate minutes (09:00, 11:47) and gaps (10:46, 11:25, 13:14–13:25).

**Its own terms** forbid users to "Use automated bots, scrapers, or tools to
extract data without explicit permission" and to "Redistribute or resell
platform data commercially without authorization", and say data is provided
"'as is' without warranty of timeliness or complete accuracy".

## Comparison

| source | trades | aggressor | Level 2 | OMIE may use? | cost |
|---|---|---|---|---|---|
| **EGID** (egidegypt.com — EGX's subsidiary, "sole authorized data provider for EGX market data") | not stated | not stated | **yes** — "Level 2 … includes the full market depth (order book)" | only under a licence (direct or via a licensed vendor) | no public price; contact form |
| **EGX.news** | claimed | not stated | claimed | **no** — provenance unverified | from $1/stock daily; API tiers unread |
| **Mubasher Trade Egypt** | not listed | not listed | "market depth" listed | view only, with a brokerage account (`mubasher-orderflow.md`) | brokerage account |
| **EGX beta BFF** | no | no | no — bid/ask fields in its code are gold/silver only (29 chunks read, 2026-10-17) | yes, privately (ADR 0046) | free |

## What would change the answer

1. The RapidAPI listing read in a browser by the owner: endpoint list,
   response fields (time, price, size, side; depth levels), free-tier quota,
   and the API's own terms.
2. A written answer from support@egx.news naming the upstream source and the
   EGID licence under which it redistributes EGX data. Without a licence,
   using its data would carry the redistribution problem EGX's terms create.
3. Only then a free-tier trial, on the owner's account, with the key held in
   the OS keyring — never pasted in chat.

The licensed route to depth is EGID. Its price is unknown; per the owner's
no-paid-data rule it is not being pursued without an explicit decision.

## Sources

egx.news/robots.txt, /en/our-data, /sample-data/COMI_2026-08-10.csv, /terms,
/about, /disclaimer, /privacy; rapidapi.com/manwilbahaa/api/egx-live (+
/pricing, /details — title only); egidegypt.com, /our-services.html,
/market-data.html. `egid.com.eg` does not resolve.
