# Extending the provider layer for fundamentals — audit before code

**Phases 1 and 2 only.** This note records what the existing OMIE code already
provides, what it does not, and what the three external projects are actually
worth. **No production code, model or table was changed.** It exists so the
Mubasher work starts from measured facts rather than from an assumed gap.

Verified at the time of writing, on `b514494`: **855 tests pass, mypy clean
across 33 source files, licence gate PASSED** (98 packages, allowlist,
fail-closed).

---

# Part 1 — Where a fundamentals provider fits in OMIE

## 1.1 The existing provider contract is bars-only, and that is a feature

`egxdata.providers.base` defines exactly one protocol:

```python
@runtime_checkable
class DailyBarProvider(Protocol):
    name: str
    @property
    def configured(self) -> bool: ...
    def fetch_daily(self, canonical: str, start: date, end: date) -> ProviderResult: ...
```

`ProviderResult` carries `tuple[DailyQuote, ...]`. There is no statement, no
fundamental, no document in this contract, and `DailyQuote` is a fixed OHLCV
record.

**Mubasher must not be bolted onto this.** A `fetch_daily` that returns
financial statements would either widen `DailyQuote` into a union of unrelated
things, or smuggle statements through `detail`. The right move is a **second
protocol beside the first**, sharing the parts that are genuinely general:

| reuse unchanged | define new |
|---|---|
| `ProviderStatus` | `FinancialStatementProvider` protocol |
| `now_utc()` | a statement-shaped result type |
| the `configured` / `fetch` split | period enumeration |
| `ProviderRegistry`'s ask-everyone discipline | — |

A provider class may satisfy both protocols. `ProviderRegistry` is typed to
`DailyBarProvider` and will need either a sibling registry or a generic
parameter — that is a real decision for Phase 4, flagged here, not taken now.

## 1.2 `ProviderStatus` already models every Mubasher outcome

This is the single largest piece of luck in the audit. The enum was written
for price vendors and fits an authenticated web provider exactly:

| Mubasher situation | existing status | why it already fits |
|---|---|---|
| not logged in | `NOT_CONFIGURED` | "No credential. Expected and not an error" |
| API returns 403 | `NOT_PERMITTED` | "Blocked by terms or by an access control. **Retrying is pointless and the fix is not technical.**" |
| company not on Mubasher | `SYMBOL_UNSUPPORTED` | a *verified absence*, worth recording |
| some periods only | `INCOMPLETE` | returned **with** the rows, never discarded |
| session expired mid-run | `TRANSPORT_ERROR` | — |

§22 of the brief says a 401/403 must be treated as evidence of an access
requirement and never circumvented. `NOT_PERMITTED` is that rule already
expressed as a type, with the docstring already saying so. **Nothing new is
needed here.**

## 1.3 The bitemporal fundamentals layer already exists — and has no provenance

`core.domain.FinancialStatement` and `BitemporalStore.seed_financials` /
`financials_asof` / `all_versions` / `as_first_reported` are built and tested.
Restatements are already append-only with a later `knowledge_date`, and
`as_first_reported` already exists to avoid look-ahead bias. **§12's
effective/knowledge split is done.**

What is *not* done is everything else in §12:

```python
@dataclass(frozen=True)
class FinancialStatement:
    entity: EntityRef
    fiscal_period: str
    effective_date: date
    knowledge_date: datetime
    currency: Currency
    line_items: dict[str, float]      # <-- bare floats
```

and the table behind it:

```sql
CREATE TABLE IF NOT EXISTS financials (
    ticker, venue, fiscal_period, effective_date,
    knowledge_date, currency, line_items, ingest_seq
);
```

**There is no `source` column.** Nothing records which provider a statement
came from, what URL it was read at, when it was retrieved, what scale the
numbers were on, or what the source called the line. `sources_for()` exists
for bars; financials have nothing equivalent. Measured against §12:

| §12 requirement | present today |
|---|---|
| company_id / canonical_symbol | ✅ `EntityRef` |
| period_start / period_end | ⚠️ only `fiscal_period` string + `effective_date` |
| publication date | ✅ `knowledge_date` |
| metric | ✅ `line_items` key |
| **raw_value vs normalized_value** | ❌ one bare float |
| currency | ✅ |
| **unit / scale** | ❌ |
| **source** | ❌ |
| **source_url** | ❌ |
| **retrieval_timestamp** | ❌ |
| **source_record_identifier** | ❌ |
| **data_version / hash** | ❌ |

This is the real work of Phase 4, and it is a **schema change to a stored
table** — which the brief explicitly defers until discovery proves the access
pattern. Correct sequencing; noted and not started.

## 1.4 `ExtractedFact` has the provenance, but is document-shaped

`core.domain.ExtractedFact` already carries almost exactly what §12 asks for:
`source`, `document_url`, `document_sha256`, `page`, `label` (verbatim and
untranslated), `value`, `unit`, `entity`, **three** dates
(`effective`/`knowledge`/`retrieval`), `extraction_method`, and a mandatory
`confidence`.

It is the natural home for a Mubasher line item — except that `document_url`,
`document_sha256` and `page` are **required and document-centric**. An HTML
page or a JSON payload has a URL and can be hashed, but "page" is meaningless.

Three options, to be decided in Phase 4 on discovery evidence:

1. widen `ExtractedFact.page` to optional (touches the government-document
   pipeline and ADR 0009 — invasive);
2. a sibling `ReportedFigure` type for non-paginated sources, sharing the
   provenance fields;
3. carry provenance on the statement and keep `ExtractedFact` for PDFs.

**Recommendation: (2).** It leaves ADR 0009's evidence unit untouched, and the
PDF work already established that EGX statements and Mubasher pages are
genuinely different evidence — one is a scan requiring OCR confidence, the
other is markup with a retrieval timestamp.

## 1.5 Credentials and redaction are already solved

`core.credentials` resolves in order **OS keyring → environment → prompt**,
under `KEYRING_SERVICE = "omie"`, returning a `Secret` wrapper, and ships
`redact(text, secret)`.

§4 asks for `MUBASHER_USERNAME` / `MUBASHER_PASSWORD` from env or an existing
keyring mechanism — that is `resolve_secret("MUBASHER_PASSWORD")` with no new
code. §7's sanitisation requirement has `redact()` as its primitive.
**Nothing new to build; just use it, and never log a `Secret`.**

## 1.6 The symbol registry already anticipated borsa, and already rejects it

`egxdata.symbols` holds, per security, **one verified vendor ticker or a
recorded absence** — with no candidate list and no fuzzy tier. Its module
docstring names `7ashraf/borsa` directly and explains why:

> The obvious design — and the one `7ashraf/borsa` uses in `provider_formats`
> — returns several formats to try per vendor and takes whichever answers.
> That is convenient and wrong here, because **something usually answers.**

with the evidence: Alpha Vantage's search for `COMI` returns `COMIX`, a US
commodity index fund, and `CMLEF`, a Canadian REIT.

So §13's "canonical symbol → provider mapping → adapter" is **already built**,
and built more strictly than the reference. What Mubasher needs is only:

- a `MUBASHER = "mubasher"` vendor constant;
- a verified `VendorTicker` per company;
- **`AIFI` registered**, which it currently is not (see §3.1).

## 1.7 Conventions the new code must follow

| concern | existing convention |
|---|---|
| CLI | `argparse` sub-parsers in `egxdata/cli.py`; entry point `omie-data` |
| HTTP identity | `govdata.http` sets a **descriptive** User-Agent and rate-limits; ADR 0026 disqualified a package for spoofing |
| tests | hand-written `Fake*` classes injected via constructor (`FakeSession`, `FakeTicker`, `FakeResponse`) — **no cassettes, no network** |
| recordings | `egx_recording/` and `egx_data/`, both gitignored under ADR 0026 |
| statuses | never raise for an expected condition; return a status |

The test convention matters for §19: Mubasher fixtures should be saved HTML/JSON
plus a `FakePage`/`FakeSession`, so CI never needs credentials — which is
exactly what §19 requires.

## 1.8 Existing Mubasher code

`tools/mubasher_discovery/crawl.py` (16 KB) already exists: an async
Playwright crawler with a dedicated persistent profile
(`.mubasher_chromium_profile`), writing to
`egx_recording/mubasher_discovery/`, with `FINANCIAL_MARKERS` including
`FinancialStatementController`.

It is a **broad crawler** (`MAX_PAGES = 40`, PDF regex, `interesting()` URL
filter). The brief asks for the opposite: 2–3 companies, deep, with period
enumeration. It is a starting point for the browser plumbing, not for the
discovery logic, and it lives in `tools/` — outside the tested packages.

---

# Part 2 — The three external projects

## 2.1 `Bhidy/financehub-pro` — does not exist

```
git clone https://github.com/Bhidy/financehub-pro.git
  remote: Repository not found.
GET https://api.github.com/repos/Bhidy/financehub-pro   -> 404
GET https://api.github.com/users/Bhidy                  -> 200
```

The **user exists; the repository does not** — it is private, renamed or
deleted. All 14 of that account's public repositories were listed and none is
it. Two were checked because they looked plausible:

- `Bhidy/auto-trading` (Python, updated 2026-09-22) — a trading-bot/dashboard
  project, no EGX or TradingView ingestion;
- `Bhidy/Mubasher-Stock-Game` (JavaScript) — despite the name, it contains
  only Mubasher **news article URLs and images**; no API endpoints, no
  financial-statement handling.

A GitHub-wide search for `financehub-pro` returns 12 unrelated repositories
(personal-finance apps, a Java backend), none EGX-related.

**Therefore §15 cannot be executed as written, and `docs/CANONICAL_STATE.md`
cannot be read.** Everything the brief attributes to that repository —
TradingView as primary EGX source, a 20-year statement dataset, the
`symbol_map` / `egx_technicals` / `egx_estimates` / `egx_news` /
`egx_financials` / `egx_dividends` separation — is **unverified**, and this
note does not treat it as evidence.

The good news: the *table-separation idea* is independently observable in
`investor-egx` (§2.3), so §15's architectural point survives without it. If
you have access to the repository, a local copy or a URL would let this
section be completed.

## 2.2 `7ashraf/borsa` — MIT, and mostly a contrast

Licence: **MIT** (`Copyright (c) 2024 Borsa Contributors`) — reuse is legally
fine with attribution.

Its contract is one method:

```python
@runtime_checkable
class Fetcher(Protocol):
    name: str
    async def fetch_quote(self, symbol: str) -> QuoteData | None: ...
```

### The decisive difference: borsa stops at the first answer

```python
for fetcher in self._fetchers:
    result = await fetcher.fetch_quote(symbol)
    if result is not None:
        return result          # <-- short-circuit
```

OMIE's `ProviderRegistry.fetch_all` deliberately does the opposite, and says
why:

> Deliberately not short-circuiting on the first success: the point of holding
> several providers is corroboration, and **a fallback chain that stops at the
> first answer can never disagree with itself.**

These are different goals — borsa optimises **availability**, OMIE optimises
**corroboration**. §18's source-consistency experiment is impossible under
borsa's design. Do not adopt it.

### What to take

| idea | verdict |
|---|---|
| per-provider counters (`requests` / `successes` / `failures`) | **take** — cheap, and `omie-data status` has nothing like it |
| `_bulk_failure_until` — per-symbol failure backoff so a dead symbol is skipped for one TTL | **take the idea** for multi-company sweeps |
| `Fetcher` returning `None` for "no data" | **reject** — OMIE's typed `ProviderStatus` is strictly better; `None` cannot distinguish rate-limited from unsupported |
| `provider_formats()` candidate lists | **reject** — already rejected by name in `symbols.py`, with evidence |
| `EGX_SYMBOLS` (223 names scraped from StockAnalysis, 2026-05-24) | **reject as a universe** — ADR 0039; it is a catalogue, not point-in-time membership |
| `TTLCacheService` | **not needed** — OMIE's cache boundary is the Parquet/bronze layer |

## 2.3 `labib2002/investor-egx` — **no licence file**

```
$ ls LICENSE*
NO LICENSE FILE
```

**No licence means all rights reserved.** Read it for ideas — facts, APIs and
architecture are not copyrightable — but **copy no code, not even a helper.**
This is the same discipline ADR 0039 applied to borsa, and it is stricter here
because borsa at least grants permission.

### What is genuinely useful

**The TradingView access mechanism**, which is the concrete thing the brief
wants for Phase 5:

```python
from tradingview_screener import Query
Query().set_markets("egypt").select(...).get_scanner_data()

from tradingview_ta import TA_Handler
TA_Handler(exchange="EGX", screener="egypt", ...)
```

Its own README records: **343 EGX tickers (289 via TradingView scanner, 55 via
Yahoo ISIN search)**, fundamentals rich for TradingView-covered names and
sparse for micro-caps, `tradingview-ta` **archived upstream**, and
Investing.com's endpoints **dead (403)**.

**Retry/rate-limit plumbing** (`http_utils.py`): `urllib3.Retry` with
`status_forcelist=(429, 500, 502, 503, 504)` and a backoff factor, plus a
thread-safe `RateLimiter` with a minimum interval and jitter. Sound design,
worth reimplementing; note that OMIE must keep its **descriptive** User-Agent
rather than the generic browser string this passes in.

**Table separation** — the six tables are `tickers` (identity), `fundamentals`,
`technicals_sentiment`, `price_daily`, `price_intraday`, `pipeline_runs`. This
substantiates §15's "don't put it all in one giant stock table" without
needing financehub-pro.

### Three anti-patterns to write tests against

These are the most valuable thing in the repository, because each is a test
OMIE should have.

**1. Per-field coalescing silently blends providers.**

```python
"pe_ratio": tv_payload.get("pe_ratio") or yahoo_payload.get("pe_ratio"),
"eps":      tv_payload.get("eps")      or yahoo_payload.get("eps"),
```

One row, fields from different providers, **no record of which won which**.
Worse, `or` treats a legitimate `0.0` as missing. §18 forbids exactly this:
"Do not silently choose one value if the sources disagree." OMIE's
`reconcile()` already keeps every `SourceValue` and marks rows disputed — the
test should prove a blended row cannot be constructed.

**2. The merge key can collide across cohorts.**

```python
key = row.get("isin") or row.get("egx_symbol")     # ticker_universe.py
...
isin = yahoo_symbol.split(".")[0]                   # "EGS60121C018.CA" -> ISIN
record = {"egx_symbol": isin, "isin": isin, ...}    # symbol field holds an ISIN
```

Yahoo-derived rows put an **ISIN into the symbol field**, then merge on a key
that falls back from ISIN to symbol. That is the cross-ticker contamination
§14 warns about, visible in the code. OMIE's answer is `symbols.resolve()`,
which has no fuzzy tier and raises rather than guessing — §19's "ticker
isolation" test should assert that a resolution failure **yields nothing**
rather than the neighbouring record.

**3. Silent exception swallowing.** Its own README: *"Source adapters swallow
exceptions and return empty results; a failing source looks identical to an
empty market. There is no logging and there are no tests."* This is precisely
what `ProviderStatus` exists to prevent — `NOT_PERMITTED` and `OK` with zero
rows are different answers.

---

# Part 3 — Decisions this audit supports

## 3.1 Target companies

| # | symbol | basis | status |
|---|---|---|---|
| 1 | **COMI** | CIB; already in the symbol registry; bars in the store; the §18 reconciliation target | registered |
| 2 | **AIFI** | Atlas for Investment & Food Industries | **not registered** |
| 3 | **TMGH** *(recommended)* | real-estate developer | **not registered** |

**AIFI is evidence-derived, not guessed.** The captured
`financial-statements-filter` row for the statement already analysed gives
both identifiers in EGX's own words:

```
heading : "Atlas for Investment & Food Industries (AIFI.CA) Reports 6 Months Standalone Results"
content : ISIN Code : EGS071L1C018
```

That is Reuters `AIFI.CA` → EGX symbol `AIFI`, ISIN `EGS071L1C018`, and it is
the company whose 31-page statement is already on disk — so it is the **only
candidate with existing ground truth** for §9 reconciliation.

**Third company.** §6 asks for a materially different reporting profile. COMI
is a bank (banking presentation, no gross profit), AIFI is an industrial with
a standard presentation. The missing profile is a **real-estate developer**,
where revenue recognition under EAS 48 is the live question — the very issue
the Atlas auditor qualified. `TMGH` is the natural pick: it is the
second-largest EGX30 constituent in the captured `egx30-weights`,
with ISIN `EGS691S1C011` in the `market-watch` capture, so it too can be
registered from evidence rather than assumption. **Confirm before Phase 3** —
this is a recommendation, not a decision taken.

Registering AIFI and TMGH is a prerequisite for Phase 3, and under the
registry's own rules each needs a *verified* Mubasher ticker, which discovery
supplies. Until then they are recorded absences, not guesses.

## 3.2 What Phase 3 should build, and where

| piece | home | why there |
|---|---|---|
| authenticated browser session, manual login/OTP pause | `tools/mubasher_discovery/` | discovery is an operator tool, not library code; keeps Playwright out of the tested packages |
| first-party allowlist + request sanitiser | same, but **the redaction helper** from `core.credentials` | one redaction implementation, already tested |
| discovery artifacts | `egx_recording/mubasher_authenticated/` | already gitignored |
| discovery report (`.json` + `.md`) | `docs/` for the narrative, artifact dir for the machine copy | matches how the BFF discovery was recorded |

**Not yet:** `MubasherProvider`, the capability flags of §11, the statement
schema change of §12, and any table migration. All of those are Phase 4 and
all depend on what discovery finds. The brief's §8 is explicit that the
HTML-vs-JSON-vs-XHR question must be answered with evidence, and §24 puts the
data-model change after that.

## 3.3 The security incident (§5) had not been contained — fixed

The audit looked for the §5 exposure as a hypothetical and **found it live in
the working tree.** Three items were untracked but fully stageable — one
`git add -A` from being committed:

| item | size | contents |
|---|---|---|
| `.mubasher_chromium_profile/` | **71 MB** | `Cookies`, `Default/Login Data`, `Local State` — the crawler's own persistent profile |
| `mubasher_discovery.zip` | **21 MB, 987 files** | `egx_recording/mubasher_discovery/browser_profile/` with `Cookies` (2), `Login Data` (4), `Local State`, `Session Storage`, and IndexedDB for `community-en.mubasher.info` — **this is the §5 incident artifact itself, still on disk** |
| `egx.cookies` | 131 B | libcurl cookie jar (header only, no cookie lines) |

`git log --all` confirms **none was ever committed**. The exposure was
prospective, not historical.

Why `.gitignore` missed them: it covered `egx_recording/`,
`storage_state*.json` and `*_trace.zip`, but all three of these sit at the
**repository root**, outside the ignored tree — and the zip is an *export of*
`egx_recording/`, so ignoring the source directory never protected the
archive.

**Fixed in this change** by appending two blocks to `.gitignore`:
`.mubasher_chromium_profile/`, `browser_profile/`, `chromium_profile/`,
`*_chromium_profile/`, `*_browser_profile/`, `storage_state/`, `cookies/`,
`auth/`, `secrets/`, `*.session`, `mubasher_discovery.zip`,
`*_discovery.zip`, `discovery_artifacts*.zip`, `*.cookies`. Each verified
with `git check-ignore`; nothing sensitive remains stageable.

**Still outstanding — an operator decision, not taken here.** The 21 MB zip
and the 71 MB profile are still on disk and still hold live session material
for whatever account was used. Ignoring them stops them reaching git; it does
not delete them. **Recommendation: delete both, and re-authenticate.** They
were not removed automatically because deleting 92 MB of someone's artifacts
is not a call this audit should make.

A `.gitignore` entry is also not the real control. Phase 3 should add a
**pre-export check** — a function, with a test — that refuses to produce a
discovery archive containing any of the patterns above, because the failure
mode here was an *export*, and `.gitignore` has no jurisdiction over `zip`.

---

# Open questions

1. **`financehub-pro` is unavailable.** §15 is unexecuted. Supply a URL or a
   local copy, or accept the `investor-egx` evidence for table separation.
2. **Registry vs. two protocols.** `ProviderRegistry` is typed to
   `DailyBarProvider`; a statement provider needs a sibling or a generic.
   Decide in Phase 4 with the discovery result in hand.
3. **`ExtractedFact` vs a new `ReportedFigure`.** Recommendation above is (2),
   but this touches ADR 0009 and deserves its own ADR.
4. **`financials` needs a `source` column** — an append-only table with a
   schema change, so it needs a migration story, not an `ALTER`.
5. **Third company** — `TMGH` recommended, not decided.
