# EGX BFF — what was discovered, and how it is known

A permanent record of the EGX beta frontend's backend-for-frontend service.
Everything below is evidenced by a file in the repository; nothing is
inferred from a name appearing in a bundle.

**For what is actually *captured* per endpoint — and what merely has a
request URL in a log — see
[`EGX_ENDPOINT_INVENTORY.md`](EGX_ENDPOINT_INVENTORY.md).** That file is
authoritative on evidence state; this one describes the transport and how the
endpoints were found.

## Transport

The frontend calls its own BFF at:

```
/api/bff/egx/{endpoint}
```

| method | headers |
|---|---|
| GET | `Accept: application/json`, `x-egx-bff-request: 1` |
| POST | `Accept: application/json`, `Content-Type: application/json`, `x-egx-bff-request: 1` |

**The browser context matters.** EGX sits behind an F5 appliance that rejects
non-browser clients, in two forms observed on 2026-09-20: a TCP reset after
the request is delivered, and an HTTP 200 carrying a `Request Rejected` page
with a support ID. The second is the dangerous one — the status code says
nothing, so a naive client reads a block as an empty result.

**This project does not attempt to get past that.** No browser User-Agent
spoofing, no TLS fingerprint matching, no replaying captured session state,
no varying a request until one is permitted. ADR 0026 disqualified another
package for the first of those. The working pattern is the one that produced
the index history: the operator obtains a response, and OMIE normalizes it
locally.

## Confirmed endpoints

**18 confirmed.** Two candidates were rejected as artifacts of string
scanning — `${encodeURIComponent(e)}${n(a)}` and `${encodeURIComponent(e)}${u}`
are unresolved template literals, not endpoints.

### Static — extracted from the frontend JS bundles

Parameters are those named in the calling code.

| endpoint | method | parameters | source bundle |
|---|---|---|---|
| `financial-statements-filter` | POST | `dateFrom` (+ `dateTo`, `interval`, `pageNumber`, `pageSize`, `searchText`) | `0017_…5d5e79be.js` |
| `financial-statements-paged` | POST | `items` | `0017_…5d5e79be.js` |
| `global-autocomplete` | POST | `q`, `types`, `limit`, `locale`, `W` | `0021_…dce45cc5.js` |
| `global-search` | POST | `q`, `types`, `page`, `pageSize`, `locale`, `W` | `0021_…dce45cc5.js` |
| `index-data` | GET | `indexName`, `interval` | `0022_…1f424340.js` |
| `investor-statistics` | GET | `name`, `label`, `value`, `fill` | `0022_…1f424340.js` |
| `market-status` | GET | — | `0021_…dce45cc5.js` |
| `market-summaries` | GET | — | `0022_…1f424340.js` |
| `market-watch` | GET | `Page`, `PageSize`, `SortBy`, `SortDescending`, `Search`, `IsinList` | `0019_…4ae84aa6.js` |
| `news-detail` | POST | `id`, `marketSessionNews` | `0022_…1f424340.js` |
| `news-search` | POST | `pageNumber`, `pageSize`, `count`, `interval`, `secIds`, `marketSessionNews` | `0017_…5d5e79be.js` |
| `price-volume-points` | GET | `isin`, `date` | `0023_…b8bb0ee1.js` |

### Runtime — observed as actual calls

| endpoint | method | observed call | evidence |
|---|---|---|---|
| `indices-summary` | GET | `?indexName=CASE30` | `egx_discovered_api_calls.json` |
| `index-since-inception` | POST | `?indexName=CASE30` + paged body | `egx_discovered_api_calls.json` |
| `egx30-weights` | GET | — | `egx_discovered_api_calls.json` |
| `egx30-usd-now` | GET | — | `egx_discovered_api_calls.json` |
| `gold-market-watch` | GET | — | `egx_discovered_api_calls.json` |
| `silver-market-watch` | GET | — | `egx_discovered_api_calls.json` |

Several static endpoints were *also* seen at runtime, which is stronger
evidence than either alone: `market-watch`
(`Page=1&PageSize=10&SortBy=Volume&SortDescending=true`), `index-data`
(`interval=1&indexName=CASE30`), `price-volume-points`
(`isin=EGS60121C018&date=180`), plus `market-status`, `market-summaries`,
`investor-statistics` and `news-search`.

Note `price-volume-points` keys on **ISIN**, not ticker — which is why
OMIE's security identity is ISIN-first.

## Collection status

| endpoint | collected | notes |
|---|---|---|
| `index-since-inception` | **fully, for CASE30 and CASE30USD** | 6,997 and 6,991 rows, 1998-01-01 → 2026-09-20 |
| everything else | **not collected** | a captured response is not a dataset — 13 endpoints have a verified schema and no collected rows |

Note `price-volume-points` keys on **ISIN**, not ticker — confirmed by its
captured rows, whose key field is `isinCode`. This is why OMIE's security
identity is ISIN-first.

## Known limitations

1. **Response shapes are now known for 13 of the 18 endpoints**, each from a
   complete captured body. Five are not: `price-volume-points` has only a
   truncated body, `financial-statements-paged` is blocked, and
   `global-search`, `global-autocomplete` and `news-detail` were never
   called. The per-endpoint evidence state is
   [`EGX_ENDPOINT_INVENTORY.md`](EGX_ENDPOINT_INVENTORY.md), which is
   authoritative where this file disagrees.
2. **The envelope is not uniform.** Twelve endpoints share one shape;
   `index-since-inception` has its own, using `page` rather than `pageNumber`
   and adding `hasNextPage`/`hasPreviousPage`. Four distinct payload shapes
   exist, of which `market-watch`'s double nesting is one. See the inventory.
3. **Pagination metadata is unreliable.** See `EGX_PAGINATION.md`.
4. **No endpoint is reachable from a shell on this machine.** All collection
   to date went through a browser context.
5. **The PDF attachments referenced by `financial-statements-filter` are not
   reachable at all.** They live on the legacy host, which resets this
   network's connections — from a real browser as well as from curl. This is
   the current Phase 2 blocker; see the inventory.
6. **`market-watch`'s `lastTradeDate` does not mean what it says.** It is
   constant across every security and every capture, and disagrees by one
   trading session with the index feed captured alongside it. Recorded as an
   open finding in the inventory; do not substitute `writeTime` for it.
