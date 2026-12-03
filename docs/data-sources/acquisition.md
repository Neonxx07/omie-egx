# EGX market-data acquisition

How price data enters OMIE, from several providers, without any of them being
trusted absolutely.

## Architecture

```
  EGX reference service          third-party providers         EGID (authenticated)
  SearchSecurities_ENG            Yahoo · AlphaVantage          GetToken -> Feed/*
  (identity only, no prices)      Finnhub                       (interface only)
            │                            │                            │
            └──────────────┬─────────────┴────────────────────────────┘
                           ▼
                  egxdata.symbols  — verified ticker per (security, vendor)
                           ▼
                  ProviderRegistry.fetch_all   — every provider, none short-circuits
                           ▼
                  reconcile.validate           — OHLC order, duplicates, signs, dates
                           ▼
                  reconcile.reconcile          — provenance kept, disputes flagged
                           ▼
                  MarketDataService            — resumable backfill, incremental update
                           ▼
                  BitemporalStore              — append-only, asof, immutable run log
```

Three categories, deliberately never blended:

| | what it is | what it gives |
|---|---|---|
| **Official EGX reference service** | `www.egx.com.eg/WebService.asmx` | security *identity* — ISIN and English name. **No prices.** |
| **Third-party providers** | Yahoo, Alpha Vantage, Finnhub | daily OHLCV, with varying coverage and terms |
| **Authenticated EGID feed** | `ticker.egidegypt.com` | EGX's own subsidiary. Interface present, **disabled without credentials** |

## Providers

| provider | key | status | notes |
|---|---|---|---|
| Yahoo | none | **working** | widest EGX coverage; no turnover or trade count; weakest terms (`yahoo.md`) |
| Alpha Vantage | `ALPHAVANTAGE_API_KEY` | optional | **does not cover EGX** — verified 2026-09-20, recorded as a verified absence. 25 req/day |
| Finnhub | `FINNHUB_API_KEY` | optional | no verified EGX mapping yet, so it reports `SYMBOL_UNSUPPORTED` |
| EGX reference | none | **blocked from some networks** | F5 resets non-browser clients; `--from-file` fallback provided |
| EGID | `EGID_USERNAME`, `EGID_PASSWORD` | **interface only** | never authenticates without credentials, never guesses them |

No key is ever passed as a CLI argument, so none lands in shell history.
None is committed; `.env` is gitignored.

## Symbol resolution

`symbols.resolve()` accepts any **recorded** spelling and returns one security:

```
COMI · comi · COMI.CA · COMI.EGX · COMI:EGX · EGS60121C018
· "Commercial International Bank (Egypt) S.A.E."
· "Commercial International Bank-Egypt (CIB)"   (EGX's own spelling, linked by ISIN)
```

**There is no fuzzy tier.** `"Commercial International"` — a prefix of the real
name — resolves to nothing, because prefixes match several companies. An
alias requires `linked_by` evidence; the CIB alias is linked by ISIN, not by
the names looking alike.

A provider only requests a ticker verified *for that provider*. Unverified is
`SYMBOL_UNSUPPORTED`, never an attempt at a constructed format — ADR 0039
records why: Alpha Vantage's search for `COMI` returns a US commodity index
fund and a Canadian REIT.

## Reconciliation and data quality

Every configured provider is asked; **the chain does not stop at the first
success**, because providers that never disagree can never corroborate.

Validation flags and excludes, never repairs: `low <= open,close <= high`,
positive prices, non-negative volume, finite values, a close present, no
weekend dates, no future dates, no duplicate `(symbol, date, source)`.

Reconciliation produces one row per `(symbol, date)` carrying:

- `presented_source` — whose values are shown, by priority
- `sources` — everyone who contributed
- `contributions` — each source's close and its relative difference
- `validation_status` — `confirmed` (≥2 agree within 50bp), `single_source`, `disputed`
- `confidence` — the *share of sources agreeing*, a measurement rather than a feeling

**Priority decides presentation, never truth.** A disputed row keeps every
value. Fields the presented source lacks are not backfilled from another
provider: mixing Yahoo's close with Finnhub's volume produces a row no source
reported, which nothing can then check.

## Storage

The existing `BitemporalStore`, not a new Parquet tree. It already provides
append-only writes, `knowledge_date` separate from `effective_date`, an
`asof` query API, the leakage suite and the immutable run log — all of which
a parallel analytical layer would duplicate and be exempt from.

**The store is the backfill checkpoint.** Resumability comes from querying
what is already stored, so there is no progress file to corrupt.

## Commands

```bash
omie-data status                    # providers configured, bars held. No network.
omie-data symbols                   # the verified security master
omie-data search Commercial         # EGX's own service
omie-data search --from-file s.xml  # parse a response you saved from a browser
omie-data backfill --symbol COMI --start 2024-01-01 --end 2026-09-20
omie-data backfill --all
omie-data update                    # only what is missing since the last stored date
omie-data validate --symbol COMI    # re-check stored bars
```

Backfill skips dates already stored unless `--force`. Update re-requests a
short lookback either side of the boundary, so a provider correction appears
as a *dispute* rather than silently replacing what is held.

## Known limitations

1. **The security master holds one EGX security.** A mapping enters once
   somebody has verified it. This, not the pipeline, is the binding
   constraint on `--all`.
2. **Alpha Vantage does not cover EGX.** Verified, recorded, not retried.
3. **Finnhub has no verified EGX mapping.** It will report unsupported until
   one exists.
4. **EGID is an interface.** No EGID endpoint has ever been called
   successfully, so request and response shapes are unverified and were not
   guessed.
5. **The EGX reference service blocks non-browser clients from some
   networks.** Two forms observed on 2026-09-20: a TCP reset, and an
   **HTTP 200 carrying an F5 "Request Rejected" page with a support ID**.
   The second is the dangerous one — the status code says nothing, so a
   naive client reads a block as an empty result. `waf_rejection()` detects
   it and reports `NOT_PERMITTED` with the support ID. The client never
   impersonates a browser; use `--from-file`, or `--save-raw` to capture
   exactly what came back.
6. **There is no EGX trading calendar.** `exchange_calendars` has no XCAI, so
   weekday gaps are used to decide what to *request* and never to assert a
   session existed.
7. **Turnover and trade counts are unpopulated** by every working provider.
   The fields exist because the EGX Daily Report carries both.
8. **`knowledge_date` equals `effective_date`** for acquired bars. Vendors do
   not publish revision vintages, so a restatement is currently
   indistinguishable from an original print.
