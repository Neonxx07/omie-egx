> **Historical snapshot (provider/filing phase).** The verified current state is [`STATE_OF_PLAY.md`](../STATE_OF_PLAY.md); the plan is [`ROADMAP.md`](../ROADMAP.md).

# State of play — end of the provider/filing phase

**2026-09-29.** One page to orient from. Everything here is measured, and
every claim points at the document that measures it.

Gate: **1,364 tests passing · mypy clean across 117 source files · licence
gate PASSED.** (2026-10-09)

## The one-line answer to "where does OMIE get fundamentals?"

**Primary-source filings, parsed from their text layer.** Not OCR, not a
vendor. The vendors are corroboration.

## What is now proven

### Cross-provider agreement is exact where periods align

| comparison | result | evidence |
|---|---|---|
| CIB filing vs Mubasher, FY2024 balance sheet | **4/4 exact** | `MUBASHER_PROVIDER.md` |
| CIB filing 9M + Mubasher Q4 = Mubasher FY | **4/4 exact** (incl. net income once NCI is used) | same |
| CIB Arabic Q1-2021 filing vs Mubasher | **7/7 exact** | `OCR_FREE_FILING_PATH.md` |
| COMI prices, 2025-12-31: Yahoo = EODHD = DirectFN | **identical on all 5 fields** | this document |
| COMI prices, 2026-08-26: Yahoo = EODHD | identical | this document |

**18 of 18 fundamental figures matched** across two documents, two languages,
two years, and both Western and Arabic-Indic numerals.

### Two "defects" turned out to be label semantics

Mubasher's numbers were never wrong. What was wrong was my reading of its
column labels:

* `annual budget` = **the full year, in EGP thousands** — the filing's own scale.
* `Fourth Quarter` = **the standalone Q4 quarter, in absolute EGP**.

The 1,000× gap is two columns in different **units**, and interim columns are
**standalone, not cumulative** — proved arithmetically, since 9M + Q4 lands
exactly on the year.

**Caveat that matters: the convention is per-issuer.** AIFI shows the
*opposite* pattern. It must be established per company against a filing.

### The `lastTradeDate` anomaly is closed

EGX BFF's `lastTradeDate` **lags one trading session; the prices are current.**
Confirmed twice against Yahoo, volume matching to the individual share:

| EGX capture | label says | actually is |
|---|---|---|
| writeTime 202609201534 | 2026-09-17 | **2026-09-20** |
| writeTime 202609271534 | 2026-09-24 | **2026-09-27** |

For ingestion: trust `writeTime`, never stamp rows with `lastTradeDate`.

## The provider register

| provider | role | verdict |
|---|---|---|
| **EGX filings (PDF)** | primary source | **the fundamentals route** — text-native for large caps |
| **EGX BFF** | prices, indices, disclosures, flows | primary for EGX market data |
| **EODHD** | daily bars | primary for history; **fundamentals need a paid plan (403)** |
| **Yahoo** | daily bars | working, agrees exactly with EODHD |
| **Mubasher** | 10 aggregate lines, 5 yr | **corroboration only** — no revenue/COGS/EPS at any tier |
| **DirectFN** | market snapshot | **research only** — undated, a 2025-12-31 freeze |
| **AskBorsa** | — | **INSUFFICIENT** — no self-serve API; B2B $500–2,000/mo |

Full detail: `PROVIDERS.md`.

## What was built

**Three provider protocols, deliberately separate** — a test asserts each
implementation satisfies only its own:

```
DailyBarProvider            dated OHLCV window      Yahoo, EODHD, …
FinancialStatementProvider  figures over a period   Mubasher
MarketSnapshotProvider      current traded state    DirectFN
```

**`packages/filings`** — deterministic interpretation of filing text:
`numerals` (Arabic-Indic, separators, negatives, **refuses ambiguity**),
`units` (scale never defaulted), `periods` (flow vs instant). 149 tests.

**Warehouse**: `silver_financial_observations` (750 rows) and
`silver_market_observations`, both Parquet → DuckDB.

**Commands**:
```bash
omie-warehouse collect mubasher-financials COMI AIFI TMGH
omie-warehouse collect directfn-snapshot
omie-data mubasher login | status | forget
scripts/mubasher-fetch --from-registry
```

## The principles the code enforces

These are not style preferences; each exists because something went wrong.

* **Nothing is inferred that a source did not state.** Unstated unit →
  `None` + reason. Unstated date → `UNDATED`. The dataclasses *raise* if you
  try to leave the reason blank.
* **Zero is not missing.** `value or fallback` is unrepresentable — presence
  is explicit and a contradicting value raises.
* **Providers are never blended.** `Comparison` has `left_value` and
  `right_value` and no `value` field.
* **Date before price.** An undated side is `UNCOMPARABLE`, never `MISMATCH`.
* **Identity is ISIN-first and exact.** No fuzzy matching — Alpha Vantage's
  search for `COMI` returns a Canadian REIT.
* **A refusal is evidence, not an obstacle.** 403s, WAF blocks and sign-in
  walls are recorded as statuses, never worked around.

## 2026-10-09 — data at scale, and the first cross-sectional result

**The research aim, stated plainly:** measure what moves *before* an event
(information leakage, informed trading), with false positives controlled.
See `research/LEAKAGE_PILOT_COMI.md` and `research/OPEN_SOURCE_SURVEY.md`.

**Data now held** (private, gitignored, under ADR 0046's conditions):

| | |
|---|---|
| universe | 223 securities observed (222 equities), sectors, index flags — `silver_securities` |
| daily prices | **43 securities, 143,711 rows, back to 2005** — raw, `silver_daily_prices` |
| corporate actions | 426 rows; **81 of 102** splits/bonuses confirmed against EGX's own price step, 11 rejected and not applied — `silver_corporate_actions` |
| adjusted prices | 31 securities with checked actions — `gold_adjusted_prices` |

The backfill stopped itself at 43/222 when EGX refused a request (~25
requests per run). That is ADR 0046 working, not a fault.

**Method:** the FCA's market-cleanliness test (2006, revised Nov 2024), built
as `eventstudy.cleanliness` and tested on planted leaks — including the case
it exists for: a market-wide move that fools the own-history test but not
the market comparison.

**Results so far — both null, both pre-registered:**

| test | events | result |
|---|---|---|
| COMI results, pilot | 31 | no leakage; drift direction a coin flip |
| 10 mid-caps' results, FCA test (`research/PREREG_FCA_RESULTS_MIDCAPS.md`) | 242 | 7.0% vs 7.7% placebo, p = 0.68 |

Scheduled results are the least likely place for leakage. **Next: a
registered test on unscheduled events** (acquisitions, stake sales, capital
changes, halts).

**Decisions this session:** ADR 0045 (actions: dates primary, ratios
corroborated) · ADR 0046 (owner: private EGX collection on conditions; a block
ends collection).

## Automated collection — running, and measured

The daily capture of perishable EGX data (`investor-statistics`,
`market-summaries`, intraday `market-watch`) runs unattended at **17:30 local
via launchd**, verified end to end: `2026-10-08  8/8 captured, exit 0`.

**It is extremely light, and that is a correctness property, not vanity.** A
job that stresses the machine gets killed, and a killed job loses data that
has no date parameter and can never be re-fetched.

| | ceiling | measured |
|---|---|---|
| peak memory | 64 MB | **33.9 MB** |
| CPU, whole run | 2.0 s | **0.16 s** (0.75% of one core) |
| disk per trading day | 1 MB | **272 KB** |
| resident processes | 0 | **0** |

Three decisions got it there, each measured rather than assumed:

* **No browser.** Phase 0 recorded that EGX rejected plain HTTP. Re-tested
  2026-10-08: 8/8 endpoints return 200 to stdlib `urllib`. Opening and
  closing Chromium alone costs **510 MB and 4.42 s** — 15× the memory and 27×
  the CPU of the entire capture. Kept as `--browser`, no longer the default.
* **Lazy imports.** `cli.py` imported polars, DuckDB and pandera at module
  level, costing every invocation 130 MB it never used. **155.8 MB → 21.6 MB.**
* **Bounded buffers.** No response is read without a ceiling.

**The payoff was unforeseen.** macOS TCC blocks launchd from `~/Documents`
(and a read *hangs* rather than failing). Because the capture path became
stdlib-only, it no longer needs the repo: four files are staged to
`~/Library/Application Support/OMIE` and the job runs from there — no system
setting changed, nothing bypassed. Pull captures in with
`omie-warehouse daily --import-staged`.

Full detail: [`RESOURCE_BUDGET.md`](RESOURCE_BUDGET.md),
[`how-to/run-the-daily-capture.md`](how-to/run-the-daily-capture.md),
[ADR 0044](adr/0044-the-unattended-job-must-be-lighter-than-idle-noise.md).

## Open items, in priority order

1. **Arabic text order.** `pdfplumber` returns the Arabic filing in visual
   order; `normalize_rtl` doesn't fix it (no presentation forms). Reversal
   recovers the currency but the scale word arrives as `بااللف` (doubled
   alif). **The Arabic filing declares the unit the English one omits**, so
   this is on the critical path, not cosmetic.
2. **Table-aware extraction.** `pdfplumber` keeps coordinates. Column
   consensus resolves separator ambiguity that per-cell parsing cannot
   (a cell such as `648.270` — SYNTHETIC — is ambiguous alone; in its column it is not). This is
   what produces `(label, period, value)` triples → `ExtractedFact`.
3. **Terms of use, three sources.** Mubasher, DirectFN and
   `data.feedgfm.com` — all unread, all gating any widening. EGX's *are* read
   and prohibit redistribution (ADR 0026).
4. **Filing coverage survey.** How many EGX issuers file text-native? Two CIB
   documents are one issuer. Atlas proves scans exist; OCR stays the fallback
   for those, not the route.
5. **Confidence dimensions on `ExtractedFact`** — see
   `architecture/filing-intelligence.md` open questions.
6. **Register Yahoo/EODHD mappings for AIFI and TMGH** — cross-provider price
   checks currently work for COMI only.
7. **FIXED 2026-10-29 — price backfill gave up on young securities.** It
   asked for the whole archive, retried once with 3,650 days, then failed;
   EGX answers `Server Error: 500` to a window reaching before a young
   security's first session, so every recent listing was lost, and those 500s
   counted toward the 3-failure stop. Now: the window steps down
   (`WINDOW_LADDER`), a window at the listing edge is bisected to within 4
   days of the first session, a 500 never counts as a refusal, and the budget
   is checked before every request. Cost: 1 request for a security older
   than the archive, about 12 for a young one. **The nightly Eye now fills
   history for every equity without it**, held stocks first, stopping the
   day at 22 EGX requests (EGX's appliance rejected the 27th on 2026-10-29).
   On that day 44 of 225 equities had EGX history.
8. **FIXED 2026-10-29 — KRDI's −38% on 2026-04-08** was a rights issue (0.95
   new per share at EGP 0.10 + 2.5 piasters per 10; ex-right 2026-04-08;
   Arab Finance, Zawya), now in `reference/documented_corporate_actions.csv`.
   Yahoo has no action list for KRDI, so its EGX history stays
   `actions_checked = False`; for a held stock with a vendor file the trader
   now uses that EGX history (documented actions applied, cut at any
   remaining one-day move over 25%, as vendor history is) when it is longer.
   Same day, **AIFI**: its −41% on 2026-01-05 was a rights issue
   Yahoo's split list omits (0.768 new per share at par 0.10, no fee; Arab
   Finance), also documented. Its 200-day reading was barely affected (the
   window began 2025-12-29), but 100-to-250-day windows were mixing
   pre- and post-rights prices.
9. **Narrowed 2026-10-29 — corporate actions for securities Yahoo does not
   cover.** Three nightly steps in the Eye: (a) EODHD's split calendar (free
   tier, full history) for each security with EGX history Yahoo does not
   cover, 10 a night, each event applied only where EGX's raw step confirms
   it; an empty calendar counts as checked. (b) EGX's own "Corporate Actions"
   bulletins state bonus issues as "N Share for each Underlying Share" with
   the ex-date; the Eye records each into the documented ledger (first:
   CANA, 0.5 per share, ex 2026-11-12). (c) Disclosures of rights issues,
   splits and bonus shares not yet recorded, and unexplained jumps in held
   stocks, are listed in the brief. A documented action replaces a calendar
   event within 5 days of it (EODHD files KRDI's rights issue as a 1.68
   split: applying both adjusted twice), and an action not yet traded ex
   waits for its ex-session. **Still open:** rights issues are in no free
   calendar, and EGX's bulletin format for them is not yet seen; actions
   before the disclosure feed began (October 2026) need a manual lookup.
   Arab Finance's robots.txt disallows `/search`, so it is not searched
   automatically. The EGX-versus-EODHD close cross-check (2% tolerance)
   is also nightly.
10. **Open — EGX gives close and volume only**: no open, high or low.

## Deliberately not built

Stock recommendations, trading, portfolio optimisation, LLM ranking,
prediction, TradingView ingestion, whole-universe crawls, an AskBorsa
provider, and any change to `FinancialStatement` / the `financials` table /
silver-gold financials.

## Where to start tomorrow

Open `architecture/filing-intelligence.md` for the design, then item 1 or 2
above. Item 2 is the one that turns the proven extraction into stored
`ExtractedFact`s — the first half of the long-term pipeline.
