# 39. A verified symbol registry, instead of an EGX WebService adapter or a borsa catalog import

Date: 2026-09-20

## Status

Accepted.

## Context

Two sources were to be investigated and, if usable, built into adapters: the
EGX WebService at `www.egx.com.eg/WebService.asmx`, and the MIT-licensed
`7ashraf/borsa`, for its EGX symbol catalog, ticker normalisation, provider
abstraction, fallback strategy and caching.

## Decisions

### 1. No EGX WebService adapter — the host is behind a WAF

The WSDL could not be retrieved. TLS completes and verifies against a valid
EGX certificate, the HTTP request is delivered in full, and the F5 BigIP
appliance then resets the connection. Six of six attempts. Details and
evidence in `docs/data-sources/egx-webservice.md`.

Getting past that means impersonating a browser. That is bypassing a WAF,
which the task forbade and which ADR 0026 already disqualified the `egx` PyPI
package for doing. No operation could be enumerated, so
`getIndexChartData` and `GetGoldCompaniesData` are **untested**, and every
downstream question about schemas, depth, delay and rate limits is
unestablished.

The block is against automated clients. A person opening that URL in a
browser will probably see the operation list, and that reading is permitted.
The analysis can resume from a pasted operation list — though ADR 0026's
prohibition on storing EGX content in an electronic retrieval system would
still stand between that and an adapter.

### 2. No borsa catalog import — it is a stale survivor-only snapshot

`src/borsa/data/symbols.py` states its own provenance:

> Active EGX equities from StockAnalysis' Egyptian Stock Exchange list,
> fetched on 2026-05-24.

Three disqualifying properties, in increasing order of severity. It is
third-party (StockAnalysis, not EGX or a licensed vendor). It is four months
stale. And it is **"active" equities** — a survivor-only snapshot, which is
the precise bias `docs/BRIEF.md` forbids and which Gap C2 of
`path-to-first-signal.md` records as the project's hardest unsolved problem.
Importing it as a universe would not narrow that gap; it would disguise it.

Measured against the licensed EODHD EGX symbol list on 2026-09-20: EODHD
lists **276**, borsa holds **222**, **218** overlap. Borsa is missing 58
symbols EODHD carries and holds 4 EODHD does not (`AIHC`, `DCCC`, `MMAT`,
`POCO`). Neither is a superset of the other, so borsa adds no coverage while
adding an unlicensed dependency and a four-month lag.

One observation worth recording without overclaiming: those 4 borsa-only
tickers are securities a third party listed as active in May that our vendor
does not list in September. Comparing two vintages of survivor-only lists
produces *delisting candidates*. Four names from one stale snapshot is not a
universe and not evidence, but the technique — diffing dated vintages of a
listings snapshot — is the same one that makes the EGX Daily Report archive
valuable, and it is cheap to remember.

### 3. Borsa's fallback strategy is rejected, with evidence

`provider_formats(symbol, provider)` returns several candidate tickers to try
per vendor — for Alpha Vantage, `[COMI, COMI.EGX, COMI.CA, COMI.EG, COMI]` —
and the caller takes whichever responds.

That is sensible for a convenience API and wrong here, because **something
usually responds**. Alpha Vantage's `SYMBOL_SEARCH` for `COMI`, probed
2026-09-20, returns `COMIX` (a US commodity index fund) and `CMLEF` (a
Canadian REIT). A try-until-something-answers resolver binds CIB to a
Canadian REIT and reports success. Every downstream number would be real,
well-formed, provenanced, and about the wrong company.

### 4. What was built instead: `egxdata.symbols`

The genuinely transferable idea from borsa is that per-vendor ticker mapping
deserves to be a named concern rather than constants scattered across call
sites. It was scattered here: `YAHOO_SYMBOL` and `EODHD_SYMBOL` in `fx.py`,
`BENCHMARK_TICKER` and the suffixes in `adapters/eodhd.py`,
`BENCHMARK_SYMBOL` in `research/catalog.py`, literals in `research/lanes.py`.
Each was correct and none was checkable.

The registry inverts borsa's design on every point that matters:

- **One verified ticker per (security, vendor)**, never a candidate list.
- **Every mapping carries `verified_on`, `method` and `evidence`**, enforced
  in `__post_init__` — an unverified mapping cannot be constructed.
- **Verified absence is a first-class record.** `ticker is None` means
  somebody checked and the vendor does not carry it, which is different from
  no record at all, and worth storing so the same negative is not
  rediscovered. Alpha Vantage's non-coverage of COMI is stored this way, with
  the search results that established it.
- **`require()` raises rather than falling back.** The error names who
  checked, when, and what they found.
- **Depositary receipts are separate securities.** `CIBEY` and `CBKD.LON` are
  registered in their own right with `related_to="COMI"`, so no lookup of
  COMI can return one. A test asserts a related security never shares both
  venue and currency with its underlying, because a relation that did would
  be an alias, and aliases are how substitutions pass unnoticed.

It holds six securities. That is the point: a mapping enters once somebody
has verified it. A test fails if it ever exceeds fifty names, on the grounds
that a registry that large is a listings dump, and a listings dump is today's
survivors.

## Consequences

**It found a real inconsistency immediately.** `eodhd.py` keeps ticker and
exchange suffix apart (`EGX30` + `INDX`) because the request needs both,
while the registry stores what the vendor is actually asked for
(`EGX30.INDX`). Both representations are right; nothing had ever asserted
they agree. Tests now compose one and compare it to the other, so a change to
either is caught.

**It is identity, not membership, and says so in three places** — module
docstring, `registered()`'s docstring, and a test. The distinction is easy to
erode: a lookup table of securities looks like a universe, and the moment it
is treated as one, survivorship bias is back with provenance attached.

**Nothing was persisted from either investigated source**, so no
provenance, bitemporal, licensing or quality gate was engaged. No raw
payloads were committed; the borsa comparison above records counts and four
ticker names, not the catalogue.

**The ISIN for COMI (`EGS60121C018`) is recorded with a caveat.** It was
observed in EGID's `getAllMarketWatchNames` on 2026-09-20, and ADR 0038
leaves EGID's access unresolved. An ISIN is a public standard identifier
rather than market data, so recording it is defensible, but the registry note
says to confirm it independently before relying on it.

## Alternatives rejected

**Bypass the WAF with a browser User-Agent.** It would very likely work. It
is the exact technique ADR 0026 disqualified another package for, and doing
it here would make that ADR a statement about other people's code.

**Import borsa's catalogue as reference data with a "not authoritative"
comment.** A comment does not stop the next contributor from iterating it as
a universe — and it would be the most complete-looking list of EGX equities
in the repository, which is precisely what makes it dangerous. The store's
universe table is deliberately empty; adding a survivor-only list next to it
would undo that decision by convenience.

**Port borsa's caching and provider abstraction.** No current need. There are
two price vendors and each has one adapter; an abstraction over two
implementations is speculative, and `docs/BRIEF.md` §10 warns against
scaffolding ahead of the phase that defines it.
