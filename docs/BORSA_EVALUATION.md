# Borsa — concepts adopted, code not copied

Full assessment in **ADR 0039**; this is the summary and the pointer.

## Not copied, and why

`7ashraf/borsa` is MIT and could have been vendored wholesale. It was not.

**Its catalogue is a stale survivor-only snapshot.** The file says so itself:
*"Active EGX equities from StockAnalysis' Egyptian Stock Exchange list,
fetched on 2026-05-24."* Third-party, four months old, and **active**
companies only — the exact survivorship bias `path-to-first-signal.md` records
as the project's hardest unsolved problem.

Measured against the licensed EODHD symbol list on 2026-09-20: EODHD 276,
borsa 222, 218 overlapping. Borsa is missing 58 that EODHD carries and holds
4 it does not. Neither is a superset, so it adds no coverage while adding an
unlicensed dependency and a four-month lag.

**Its fallback strategy is unsafe here.** `provider_formats` returns candidate
tickers and takes whichever answers. Alpha Vantage's `SYMBOL_SEARCH` for
`COMI` returns `COMIX` (a US commodity index fund) and `CMLEF` (a Canadian
REIT) — so try-until-something-answers binds CIB to a Canadian REIT and
reports success.

**Its FastAPI server is not needed.** OMIE has no external REST consumer.

## Concepts adopted

| concept | where |
|---|---|
| provider protocol | `warehouse.providers.MarketDataProvider`, `egxdata.providers.base` |
| normalized response models | `SecurityRecord`, `DailyQuote` |
| provider attribution | every row carries `source`; reconciliation keeps all contributors |
| symbol normalization | `egxdata.symbols.resolve` — **verified mappings only, no fuzzy tier** |
| health checks | `ProviderHealth` with an explicit `NOT_ATTEMPTED` state |
| priority / fallback | `ProviderRegistry`, with EGX BFF at priority 0 |

The inversion that matters: borsa's resolver *constructs* candidate symbols;
OMIE's *refuses* anything not verified for that provider. Same concept,
opposite failure mode.

## Status

Supplemental reference architecture. Not a dependency, not a data source.
