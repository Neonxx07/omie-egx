> **Amended 2026-10-27:** the "never BUY / SELL" rule below now governs research outputs only; evidenced trading signals are in scope for the `trader` product ([ADR 0048](docs/adr/0048-recommendations-and-signals-are-in-scope.md)).

# OMIE — Open Market Intelligence Engine
## v0.1 Build Brief

> Paste this into Claude Code as the opening instruction. Also commit it as `docs/BRIEF.md`.

---

## 0. WHAT THIS IS

An open-source, modular market **research** platform. **Not a trading bot.**

**Core thesis:** measure divergence between four *independently estimated* quantities —
market price, fundamental value, market expectation, and observed behaviour.
The system's output is **evidence and divergence**, never "BUY" / "SELL".

**Status:** Greenfield. No repository exists. Scaffold from scratch.

**First markets:** Egyptian Exchange (EGX) + Gold.
**Designed to extend to:** other MENA equity markets first, then other asset classes.

---

## 1. SCOPE — THIS IS A CEILING, NOT A WISHLIST

Build exactly these five things, **fully, with tests**:

1. Bitemporal point-in-time data store
2. Leakage test suite — **written before the data loader**
3. Event study engine
4. Gold macro-state valuation model
5. Minimal Streamlit UI showing one asset's research state

### NOT in v0.1 — do not scaffold, stub, or create directories for:

backtesting · historical analogue matching · sentiment scoring · SESTM ·
portfolio optimization · risk / position sizing · live or paper trading ·
multi-agent debate · crypto · US equities · factor models · equity DCF ·
technical indicator libraries beyond a basic set · web deployment · auth

**If you believe something not on the list is needed: STOP AND ASK.**
Do not add it. Do not create a placeholder. Do not "leave room for it."

The failure mode for this project is not building the wrong thing —
it is building nine things to 30%.

---

## 2. BUILD ORDER — STRICT, SEQUENTIAL

### Phase 0 — Repo scaffold + fixture dataset

- Apache-2.0. `uv` for packaging, monorepo workspace layout.
- pytest + Hypothesis. `mypy --strict` on `packages/core/`.
- GitHub Actions CI: lint, typecheck, unit, **leakage suite**, and a
  **license gate that FAILS the build on any GPL or AGPL dependency**.
- `docs/adr/` — write an ADR for every non-obvious decision.

**Commit a fixture dataset.** ~500 rows of synthetic or public EOD data for
5 EGX tickers + gold, plus 20 hand-entered disclosure records.

> **This is the most important instruction in Phase 0.** Everything downstream
> must be developable and testable against fixtures alone. Real data acquisition
> is a **separate, parallel workstream** and must never block the pipeline.
> The EGX data problem is this project's single largest risk; fixtures are how
> we stop it from being a blocker.

### Phase 1 — Core types + bitemporal schema

Every fact carries **`effective_date`** (what it describes) **and
`knowledge_date`** (when it became public).

- All reads go through **one** `asof`-parameterized query API.
  Raw table access is never exposed to callers.
- Universe table: `listed_from` / `delisted_at` / `delisting_reason` /
  `delisting_return`. Reconstruct membership as of any date.
  (EGX listings dropped 595 → 435 in one enforcement cycle — survivorship
  bias here is not hypothetical.)
- Corporate actions table (source: MCDR — see §3).
- Structural breaks table (seed data in §5).
- **`halt_flag` and `limit_hit` as first-class fields per bar.** A limit-locked
  day is a censored observation, not a return. This is the most commonly
  missed EGX-specific correctness failure.
- **Returns carry their numeraire.** EGP and USD, always both, never implicit.
- Financials stored **as-first-reported**. A restatement is a new row with a
  later `knowledge_date`, never an overwrite.

**The `Evidence` type — every engine output uses it:**

```python
@dataclass(frozen=True)
class Evidence:
    asof: date                     # point-in-time, enforced
    entity: EntityRef
    engine: str
    model_id: str
    value: float
    uncertainty: Interval          # REQUIRED — never optional
    numeraire: Currency | None
    provenance: list[SourceRef]    # traceable to source documents
    assumptions: dict[str, Any]    # machine-readable judgement calls
    n_observations: int | None     # REQUIRED — honest about sample size
```

`n_observations` is required so that a result built on 12 events is
structurally distinguishable from one built on 400. The system must not be
able to silently hide statistical weakness.

**Experiment log — add now, not later.** Every research or backtest run appends
to an immutable log (run id, timestamp, model_id, parameters, git sha, result).
Nothing reads it yet. Retrofitting it later means early experiments go
uncounted, which defeats its entire purpose (multiple-testing correction).

### Phase 2 — `tests/leakage/` — write BEFORE any loader

- Property-based tests (Hypothesis) asserting **no query ever returns a fact
  where `knowledge_date > asof`**.
- Synthetic datasets with **planted future information** the pipeline must
  not surface.
- Tests that a restatement is invisible before its own `knowledge_date`.

Write these first so the loader is written to pass them. This suite is the
project's reputation — no other open-source quant framework has one.

### Phase 3 — GOLD end-to-end (before EGX)

Gold data is free, reliable, and API-accessible. Build the complete pipeline
here — schema → engine → Evidence → UI — while EGX acquisition is still
unsolved. This proves the architecture works.

- Adapters: FRED (real yields, DXY, CPI), LBMA reference price,
  World Gold Council (central-bank purchases).
- **Macro-state valuation model, NOT a DCF.** Gold is a positioning /
  substitution asset with no cash flow. Drivers: real yields (dominant in most
  regimes), USD, inflation/liquidity conditions, central-bank net purchases,
  macro regime, trend.
- Output: an `Evidence` bundle plus a divergence estimate with driver
  attribution — *which input moves the answer, and by how much*.
- Render in the UI. **Phase 3 is not done until a user can see it.**

### Phase 4 — EGX prices + event study

**Data acquisition (see §3 for named sources):**
- Evaluate `egxpy` on PyPI **first**, before writing any scraper.
- Read `egx.com.eg/robots.txt` and the Terms of Use — both Arabic and English.
  Document findings in `docs/data-sources/`. Never scrape behind auth.
  Rate-limit conservatively with a descriptive User-Agent.
- **Ingest from two independent sources and reconcile.** Log every discrepancy.
  This is the only automated error detector available for a market with no
  authoritative free API.

**Event study engine:**
- Market model with **Dimson (1979) or Scholes-Williams (1977) thin-trading
  beta correction**. EGX has many names that don't trade daily; naive OLS betas
  on non-synchronous data are severely biased. **Never forward-fill stale prices
  into a market model** — it silently invalidates everything.
- Exclude non-trading days from the estimation window rather than filling.
- Estimation window t−250..t−31; event window t−10..t+30 (configurable).
- AR → CAR → CAAR, with **both parametric and non-parametric tests**
  (rank test, generalized sign test). Thin trading makes normality untenable.
- Bootstrap confidence bands.
- **Report `n_observations` prominently in every output and chart.**

### Phase 5 — Minimal UI

Search an asset → one page:

```
price │ fair value range │ evidence (fundamental / technical / event) │
historical event reactions │ divergence score │ RISKS │
WHAT WOULD INVALIDATE THIS THESIS
```

- Every number links to its source.
- Never "BUY" / "SELL". Phrase as:
  *"Potentially undervalued — here is why, here is the evidence,
  here is what could prove us wrong."*
- **Extremely simple. Minimal. No overwhelming dashboards.**
  A non-technical user must understand it without a manual.
- Polish beats feature count. One page done well.

---

## 3. NAMED DATA SOURCES

| Purpose | Source |
|---|---|
| EGX prices | `egx.com.eg` (official, free). **Evaluate `egxpy` on PyPI first** |
| Cross-check | EODHD (`eodhd.com/exchange/EGX`) or Twelve Data (MIC: **XCAI**, hours Su–Th 10:00–14:15 EET) |
| **Corporate actions** | **MCDR** (Misr for Central Clearing, Depository & Registry). **REQUIRED** — without it the adjusted price series is wrong and every event study built on it is invalid |
| Disclosures | EGX + FRA (quarterly statements filed to both) |
| Macro / FX | CBE (rates, EGP FX), CAPMAS (CPI — needed for real-terms deflation) |
| Gold | FRED (real yields, DXY, CPI), LBMA reference price, World Gold Council |

**Verify before designing around it:** `egxapi.com` claims free-forever
real-time EGX data and a paper-trading API. If true this changes the data plan
entirely. Check FRA licensing status, data provenance, redistribution rights,
and actual historical depth. Document in `docs/data-sources/`. **Do not build
on it until verified.**

**Read as reference, not dependencies:** `patrickboules/egx-mcp` (EGX access
via egxpy) · `tradingview-mcp` (see its `egx_service.py`) ·
`HussienElSawy/EGX.com-Scanner`.

**Data licensing rule — non-negotiable:**

```
Ship code that acquires data. Never ship data.
Users supply their own credentials and run acquisition locally.
Derived research statistics (CAAR curves, divergence scores) are
publishable — they are original analysis. Raw and vendor data are not.
```

Every adapter PR must add or update `docs/data-sources/<source>.md` stating
what the source permits, forbids, and whether output may be redistributed.

---

## 4. EVENT TAXONOMY

Base schema from **TradeTheEvent / EDT** (Zhou, Ma & Liu, Findings of ACL 2021),
11 types:

```
acquisition · guidance_increase · new_contract · stock_repurchase ·
stock_split · reverse_split · regular_dividend · special_dividend ·
dividend_increase · dividend_cut · clinical_trial
```

Extend with EGX-specific:

```
capital_increase · debt_restructuring · ceo_resignation ·
regulatory_approval · free_float_change · fra_halt_or_suspension ·
related_party_transaction · state_divestment
```

**Design rule:** separate **scheduled** events (earnings, AGM) from
**unscheduled**. Scheduled events have pre-announcement information-leakage
windows — those are anomaly-detection targets, not signal candidates.
Two different research programmes, two different modules.

---

## 5. STRUCTURAL BREAKS — SEED DATA

Ship as committed seed rows. Every time-series model must be able to declare
a break.

| Date | Event |
|---|---|
| 2011-01-27 → 2011-03-23 | **EGX closed ~8 weeks** (uprising); fell sharply on reopening. **Do NOT interpolate across this gap** |
| 2016-11 | EGP float |
| 2022-03, 2022-10 | EGP devaluations |
| 2023-01 | EGP devaluation |
| 2024-03 | EGP devaluation |

**Why this matters:** Egyptian inflation and repeated devaluation mean nominal
EGP figures are not comparable across these boundaries. Model in **real terms
or USD, never nominal EGP.** Make the numeraire an explicit required parameter
everywhere.

---

## 6. ARCHITECTURE CONSTRAINTS

**Stack:** Python 3.11+ · DuckDB + Parquet · Polars primary (pandas at interop
boundaries only) · Streamlit + Plotly · statsmodels + numpy/scipy.

**Storage:** DuckDB over partitioned Parquet for analytics. Bitemporal registry
in DuckDB or Postgres — pick one and write an ADR. **Do not use a dedicated
time-series database.** At ~1.5M rows it is pure operational burden.

**Licensing:** Apache-2.0 core. **Zero copyleft dependencies in `packages/`.**
Any GPL/AGPL integration lives in `contrib/` under its own license as an
optional install. CI enforces this.

**Two extensibility seams, kept deliberately separate:**

- **(a) MARKET / VENUE — the priority seam.** The abstraction must accommodate
  Tadawul, ADX, DFM, QSE **without refactor**. Trading calendars, currencies,
  disclosure regimes, and tickers are all per-venue. This matters because EGX
  alone (~300 names) will not yield enough events for reliable inference —
  pooling across MENA is how we get statistical power. Build it general from
  the first commit.
- **(b) ASSET CLASS.** A `ValuationModel` protocol with per-class
  implementations. Equity ≠ gold ≠ crypto. **Never force a DCF onto an asset
  that has no cash flows.**

Adapters discovered via Python entry points.

**Arabic is a first-class requirement**, not a later addition:
- Text normalization: alef/hamza/taa-marbuta unification, diacritic stripping.
- A **human-curated entity alias table** mapping Arabic company names →
  tickers. The table is the source of truth; an LLM may only *propose*
  additions for human review. Arabic transliteration variance is severe.

**UI / logic separation — enforce from commit one:**
All engine logic lives in `packages/`. The Streamlit app is a **thin rendering
layer that only calls those packages.** No business logic in UI files. This is
what makes a future FastAPI + React web version a frontend swap rather than an
untangling exercise. Do not build deployment code in v0.1.

---

## 7. AI USE — HARD INVARIANT

```
No number produced by an LLM may enter a valuation, an event study,
a divergence score, or any computed output. Ever.
```

- LLM output is typed **`LLMExtraction[T]`, never `float`**. Conversion to a
  usable value requires passing an explicit validator. CI fails on any direct
  numeric return from an LLM call site.
- **LLMs do exactly two jobs:**
  1. **Structured extraction** from documents — validated against the source.
     Every extracted number must be findable in the source text or the
     extraction is **rejected, not warned about**.
  2. **Explanation** of numbers computed deterministically elsewhere. The
     explanation layer reads `Evidence` objects only — it never sees raw data,
     so it structurally cannot invent numbers.
- Financial statement extractions must additionally pass **accounting
  identities** (assets = liabilities + equity; cash flow ties to balance sheet
  delta) before entering the database. Reject on failure.

**One adversarial analyst.** Given the evidence bundle, it states what evidence
is missing and **what observation would falsify the thesis**. Its output
populates required schema fields on the research page. **No multi-agent debate**
— five LLMs reading the same numbers produce consensus theatre, and a user
reads five agreements as corroboration when it is one prior counted five times.

**LLM look-ahead contamination.** An LLM with a 2026 cutoff already knows how
2019 turned out. Prefer LLMs for the *live* pipeline (no future to leak) and be
conservative about using them on historical training data. Constrain to
extraction, never judgement, on historical documents.

---

## 8. RESEARCH ETHICS

Any abnormal-activity or pre-announcement analysis is framed as
**information-flow measurement**, never accusation. Name the output
`information_flow_anomaly_score`, not `insider_trading_score` — naming shapes
use. Never name individuals. Never attribute intent. Frame results as "unusual
relative to this security's own history."

Ship `RESEARCH_ETHICS.md` in v0.1. It is not optional.

---

## 9. DEFINITION OF DONE

- [ ] `uv run pytest` green, **including `tests/leakage/`**
- [ ] A user runs **one command**, opens the UI, searches "GOLD" or "COMI",
      and sees a complete research page with sourced evidence and explicit
      invalidation conditions
- [ ] Every displayed number traces to a source
- [ ] The event study reproduces a known result on fixture data
- [ ] `n_observations` visible on every statistical output
- [ ] Returns reported in **both EGP and USD**
- [ ] `docs/adr/` has an entry per significant decision
- [ ] `docs/data-sources/` has an entry per source with license and ToS
- [ ] README states scope honestly and makes **no profitability claim**

---

## 10. WORKING METHOD

- **Implement incrementally. Do not scaffold ahead.** No empty directories for
  future phases.
- Write an ADR for every non-obvious decision, at the time you make it.
- **After each phase: stop.** Summarize what works, what is fixture-only, and
  what you had to assume.
- **If a phase reveals that a later phase's assumption is wrong, say so
  immediately** rather than building around it.
- Prefer a polished, simple, working experience over feature count.
- When in doubt about scope: **ask, don't add.**

---

## 11. OPEN QUESTIONS — NOT CODING DECISIONS, BUT DECIDE SOON

1. **Dataset ownership.** Is the Arabic disclosure corpus proprietary or open?
   This determines whether you need a CLA — far easier to introduce at commit
   zero than at contributor forty. Also: your right to *build* a database from
   public filings is likely fine; your right to call it proprietary and
   restrict it is less clear. Write `GOVERNANCE.md` before the first PR, and
   get an Egyptian legal opinion.
2. **MENA pooling.** The venue abstraction buys the option. Decide within a
   month or two whether you will exercise it — it changes what "done" means
   for the data layer.
3. **Public deployment.** A public site redistributing EGX data breaches vendor
   and exchange terms; publishing *derived statistics* does not. A public site
   issuing valuations in Egypt may constitute investment advice under FRA
   rules. Get legal advice before any public launch.

---

*No profitability claim is made or implied. This is a research instrument.
The statistical safeguards specified above exist because the base rate of
false discovery in this field is very high.*
