# Providers — who supplies what, and how far each is trusted

OMIE holds several sources and reconciles them. It does not pick one and hope.
A provider that disagrees with another is information; a pipeline that
silently resolves the disagreement destroys it.

Three protocols, deliberately separate, because the observations are different
kinds of thing:

| protocol | shape | who implements it |
|---|---|---|
| `DailyBarProvider` | a dated OHLCV window | Yahoo, Alpha Vantage, Finnhub, EGID |
| `FinancialStatementProvider` | a figure covering a *period* | Mubasher |
| `MarketSnapshotProvider` | the market's current traded state | DirectFN |

Widening one to cover another's job would make every field optional and every
consumer defensive. A test asserts each provider satisfies only its own.

## The register

| provider | role | auth | freshness | verdict |
|---|---|---|---|---|
| **EGX BFF** | prices, indices, disclosures, flows | none (browser context) | live / EOD, timestamped | **primary for EGX** |
| **EODHD** | daily bars | API key | EOD | **primary for history** |
| **Yahoo** | daily bars | none | EOD | working; weakest terms |
| **Mubasher** | financial statements | none | 5-year window, no unit stated | **corroboration only** |
| **DirectFN** | market snapshot | none | **undated; a 2025-12-31 freeze** | **research only** |
| **EGID** | EGX's own data arm | credentials required | — | interface only, ADR 0038 |
| **Alpha Vantage** | daily bars | API key | — | **verified absent for EGX** |
| **Finnhub** | daily bars | API key | — | no verified EGX mapping |
| **EGX filings (PDF)** | primary-source statements | none | as filed | ground truth, blocked on Arabic OCR |

### EGX BFF

Eighteen endpoints, thirteen with captured responses. The source of record for
EGX prices, indices, investor flows and disclosures. Its `index-since-inception`
supplied the 13,988-row CASE30 / CASE30USD history. Non-browser clients are
WAF-rejected; collection runs through a browser context.
See [`EGX_ENDPOINT_INVENTORY.md`](EGX_ENDPOINT_INVENTORY.md).

### Mubasher — corroboration

Four balance-sheet totals, net income, sometimes gross profit, the cash-flow
lines. **No revenue, cost of sales, operating income or EPS at any access
tier**, and no stated unit — the scale differs between periods of one company.
Useful to cross-check figures obtained elsewhere; unsuitable as the thing
being checked. Authenticated access was tested and returns byte-identical
data. See [`MUBASHER_PROVIDER.md`](MUBASHER_PROVIDER.md).

### DirectFN — research only

Nine of fifteen advertised fields arrive; the microstructure fields are not
public. The arithmetic is sound — it reconciles exactly against EODHD for its
true date — but the page publishes **no timestamp** while claiming a
15-minute delay, and on 2026-09-28 was serving a **271-day-old** frozen
snapshot. Two of three rows are internally inconsistent (low above open).
See [`DIRECTFN_DISCOVERY.md`](DIRECTFN_DISCOVERY.md).

## Rules every provider obeys

**A provider never raises for an expected condition.** No credential, a rate
limit, an unsupported symbol, a refusal: each is a status on a result.

| status | meaning | retried? |
|---|---|---|
| `OK` / `INCOMPLETE` | usable | — |
| `NOT_CONFIGURED` | no credential; expected, not an error | no |
| `NOT_PERMITTED` | answered and refused — subscription or terms | **never** |
| `SYMBOL_UNSUPPORTED` | a *verified absence* | no |
| `RATE_LIMITED` | back off | bounded |
| `TIMEOUT` / `TRANSPORT_ERROR` | did not complete | bounded |
| `INVALID_RESPONSE` | arrived, and is not what this provider serves | no |
| `SCHEMA_ERROR` | parsed, and the shape changed — re-read the source | no |

**Identity is ISIN-first and exact.** `egxdata.symbols` holds one *verified*
vendor ticker per security, or a recorded absence. No candidate lists, no
fuzzy tier — Alpha Vantage's search for `COMI` returns a Canadian REIT, and a
try-until-something-answers resolver would bind CIB to it. A provider that
cannot resolve a symbol **skips it** rather than inventing a security.

**Nothing is inferred that a source did not state.** Unstated unit → `None`
plus a reason. Unstated date → `None` plus a `delay_class` of `UNDATED`.
Unstated consolidation basis → `UNKNOWN`. Each is enforced by the dataclass,
so silence cannot be expressed as a default.

**Zero is not missing.** `value or fallback` is banned by construction:
observations carry an explicit presence, and a value contradicting it raises.

**Providers are never blended.** No field anywhere holds
`a or b`. Reconciliation returns a verdict with arithmetic and no chosen
value — `Comparison` has `left_value` and `right_value` and no `value`.

**Date before price.** Two observations are compared only once both sessions
are established. An undated side is `UNCOMPARABLE`, never `MISMATCH`.

**Pacing and terms.** A descriptive User-Agent naming the project, a minimum
interval (5 s for Mubasher, matching its `Crawl-delay`; 5 s for DirectFN,
which publishes no `robots.txt`), sequential collection, bounded retries. A refusal is recorded as evidence of an access
requirement.

## Not adopted, and why

| candidate | status |
|---|---|
| **TradingView** | research reference only; programmatic-use terms unreviewed |
| **borsa** (MIT) | architectural reference; its first-success fallback chain is rejected — it can never disagree with itself |
| **investor-egx** | **no licence file** — read for ideas, no code copied |
| **financehub-pro** | repository does not exist (404) |
| Kafka / Spark / HDFS / Airflow | not needed; Parquet + DuckDB is the right scale |

## Terms — the open item across the board

`robots.txt` is a crawling directive, not a licence. **Neither Mubasher's nor
DirectFN's terms of use have been read.** Both gate any scaling beyond the
current three-security set. EGX's terms *have* been read and prohibit
redistribution — see [`data-sources/egx.md`](data-sources/egx.md).
