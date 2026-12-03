# Design record — v2 scope

**Status: design record only. Nothing here is scheduled, and nothing here
should begin before v0.1 closes.** No code, packages, directories or stubs
corresponding to this document exist.

This responds to a v2 scoping request covering an asset/venue registry, a
country-agnostic macro layer, macro event studies, Bitcoin as a second
asset, a QA layer, a common page structure, sequencing and risks. Where the
premise looks wrong, this document says so instead of designing around it —
there are three such places, flagged inline and summarised below.

---

## 0. Verdict first

**This expansion should not begin before v0.1 closes.** The reasoning is in
§8, but it belongs at the top rather than at the bottom of a long document.

State of v0.1's five items:

| # | v0.1 item | State |
|---|---|---|
| 1 | Bitemporal point-in-time store | Done |
| 2 | Leakage test suite | Done |
| 3 | **Event study engine** | **Not started** |
| 4 | Gold macro-state valuation model | Done |
| 5 | Minimal Streamlit UI | Done |

Two Definition-of-Done items also remain open: *"the event study reproduces
a known result on fixture data"* (blocked on item 3) and *"returns reported
in both EGP and USD"* (no FX series is wired up anywhere — ADR 0007).

And the critical path is blocked on a **decision, not on work**: Phase 4a
needs either someone who can reach `egx.com.eg` to read its terms, or a
vendor subscription (`docs/data-sources/egx.md`). Opening six new
workstreams while a cheap decision blocks the existing one is the specific
failure `docs/BRIEF.md` §1 names: *"The failure mode for this project is not
building the wrong thing — it is building nine things to 30%."*

### Where this document disagrees with the request

1. **Bitcoin should not be the second real asset** (§4). A small set of US
   equities is the better choice, because it builds the engines EGX actually
   needs rather than a third engine that transfers nowhere.
2. **"Country-agnostic" cannot mean "equally capable"** (§2). The bitemporal
   guarantee itself degrades for PDF-first sources without vintage
   metadata — this is a difference in kind, not only in effort.
3. **Macro events are a weaker dataset than corporate events, not a
   stronger one** (§3), and the Egyptian macro events that matter most have
   n ≈ 5. Framing macro reaction as "the core claim of the expansion" puts
   the most weight on the least supportable inference.

---

## 1. Asset / venue registry

### The problem

`packages/research` currently holds a hardcoded tuple of assets and a
hardcoded dict of builders, and imports `gold` by name. Adding an asset
class means editing it. That was the right call for two assets (ADR 0025);
it does not extend.

### Proposed shape

`docs/BRIEF.md` §6 already specifies the mechanism: *"Adapters discovered
via Python entry points."* Extend that to asset providers.

Each asset-class package declares an entry point:

```toml
[project.entry-points."omie.asset_providers"]
gold = "gold.provider:PROVIDER"
```

A provider exposes: the asset descriptors it covers, a `build_view(symbol)`
returning the existing `AssetResearchView`, and its own declarations of
which engines apply — meaning **each package supplies its own `Unavailable`
reasons** rather than `packages/research` knowing that gold has no
fundamentals or that COMI has no valuation model. That knowledge belongs
with the asset class.

`packages/research` then becomes a *discovery and ordering* layer with no
per-asset knowledge, and neither it nor the UI ever names an asset class.

### Venue registry, kept separate

Venue is a different axis from asset class, and `docs/BRIEF.md` §6 calls the
market/venue seam **the priority seam**. A venue record should expose:
trading calendar, session times, currency, and halt/limit semantics.

This currently exists only implicitly — the Sunday–Thursday EGX calendar
lives in the fixture generator, not in any queryable place. Any second venue
forces it out.

### Three things that will break, worth stating now

- **24/7 venues have no trading day.** If BTC or any crypto venue is added,
  "the previous trading day" stops being defined. `Bar` assumes a daily
  bar; a 24/7 market needs an explicit session convention (UTC midnight
  close, say) chosen and recorded, not inherited by accident.
- **Halt and limit semantics are venue properties, not universal ones.**
  `Bar.halt_flag` / `limit_hit` are EGX-shaped. A crypto venue has exchange
  outages (a halt analogue) and no price limits at all. The venue record
  should say which of these fields are meaningful, so a model does not
  silently interpret "no limit hits ever" as a fact about the asset rather
  than about the venue.
- **Entry-point discovery fails silently.** A plugin that raises on import
  disappears from the asset list, which is worse than crashing: the page
  looks correct and is incomplete. Discovery must record failures and
  surface them as an explicit error, not an absence. This is the same
  principle as `Unavailable` — a missing thing must say it is missing.

### Recommendation

**Do not build this until a third asset exists.** The refactor changes
working, tested code for a benefit that only materialises at asset three.
Before that it is speculative generality, and `docs/BRIEF.md` §10 is
explicit: *"Implement incrementally. Do not scaffold ahead."*

---

## 2. Macro / official-source layer

### The abstraction already exists

`MacroObservation` (`series_id, source, effective_date, knowledge_date,
value, unit`) is already country-agnostic. It was built generic on purpose
(ADR 0018), and the release-date-versus-reference-period split the request
asks for is exactly what `knowledge_date` versus `effective_date` already
is. FRED populates `knowledge_date` from the series' own `realtime_start`,
so revisions are new rows and never overwrites.

**No new type is needed.** What is needed is a `MacroSource` adapter
protocol (fetch a series over a date range, return `MacroObservation`s) and
one adapter per source — the shape `FredAdapter` already has.

### The asymmetry, stated plainly

The request asks for equal treatment in principle. In principle, yes: one
type, one store, one licensing discipline. **In practice the two families
are not comparable, and designing as if they were would guarantee the
Egyptian half is under-resourced and over-promised.**

| | US sources | Egyptian sources |
|---|---|---|
| Access | Documented REST/JSON APIs | Expected PDF-first; APIs not known to exist |
| Auth | Free keys, or none | Unknown; possible access restrictions |
| Language | English | Arabic-primary, some bilingual |
| Vintages | **Native** (FRED `realtime_start`) | **Expected absent** |
| Effort per adapter | ~1 day | Weeks, with uncertain outcome |

US: FRED (already built), Treasury FiscalData, BLS, BEA, Census, SEC EDGAR.
All documented, machine-readable, stable. SEC EDGAR notably *requires* a
descriptive User-Agent with contact details, which matches
`RESEARCH_ETHICS.md` §6 rather than conflicting with it.

Egypt: CBE, CAPMAS, Ministry of Finance, FRA, EGX.

> **Unverified.** The characterisation of Egyptian sources above is
> inference — from `docs/BRIEF.md`'s own framing, and from what Phase 4a
> actually found at `egx.com.eg` (connection reset, terms unreadable). None
> of CBE, CAPMAS, MoF or FRA has been probed. **Each needs the same
> investigation Phase 4a performed for EGX before any of it is planned**,
> and that investigation may return the same answer. Treating these as
> "adapters to write" rather than "sources to investigate" would repeat the
> mistake Phase 4a exists to have avoided.

### The part that is a difference in kind, not degree

A source that publishes a PDF which silently replaces an earlier PDF **has
no vintages**. You cannot reconstruct what was known on a past date, because
the source itself does not record it.

That is not a gap in our adapter. It is a ceiling on the bitemporal
guarantee for that source. FRED can tell you the value as first published;
a replaced PDF cannot. For such sources `knowledge_date` degrades to *the
date we observed the document*, which is an upper bound on when it became
public, not the fact itself.

**This must be recorded per observation, not assumed away.** The cleanest
form is a provenance qualifier on the observation distinguishing a
source-asserted publication date from an observer-imputed one. Without it,
a future backtest would treat a PDF-derived series as having the same
point-in-time integrity as FRED, and `tests/leakage/` would not catch it —
the leakage suite verifies that the *store* respects `knowledge_date`, and
it does; it cannot verify that the `knowledge_date` was true.

That is the single most important finding in this section.

### Arabic PDF extraction

`docs/BRIEF.md` §7 already sanctions the only acceptable route: LLM
structured extraction, validated against the source, **rejected — not warned
about** — when a number cannot be found in the source text. Financial
statements additionally must pass accounting identities before entering the
database. Nothing here needs new policy; it needs the existing policy
applied, plus the Arabic normalisation (alef/hamza/taa-marbuta, diacritics)
and the human-curated alias table §6 already requires.

---

## 3. Macro event → market reaction

### It depends entirely on Phase 4b, which does not exist

Nothing in this section can be built, prototyped or validated until the
event study engine exists. This section's only present-tense value is
specifying what 4b must expose so it is built once.

### What Phase 4b must expose

The risk is that 4b is built narrowly for EGX corporate disclosures and then
has to be rebuilt for macro events. Four requirements prevent that:

1. **An abstract event, not a corporate disclosure.** An event is
   `(timestamp, event_type, scheduled: bool, target, metadata)` where
   `target` may be a single issuer *or* a market/cross-section. Hardcoding
   "event = a disclosure by an issuer" is the mistake to avoid.
2. **A configurable benchmark, including none.** See below — this is the
   requirement most likely to be missed.
3. **A surprise/metadata channel.** Macro events are studied against the
   *unexpected* component (actual minus expected policy rate), not the event
   itself. The engine must accept a per-event numeric covariate and support
   regressing reactions on it, not only averaging CARs.
4. **`n_observations` and the non-parametric tests already required by
   §4** exposed per result, since macro samples are small enough that
   normality is untenable.

### The technical trap: market-wide events break the market model

A standard event study computes `AR = R_i − (α + β·R_m)`. For a
**market-wide** event, the event moves `R_m` too, so the abnormal return is
mechanically near zero. The method silently returns "no effect" for events
that moved everything.

So macro events need one of:

- **Cross-sectional dispersion** — who reacts *more or less* than beta
  predicts. Valid with the market model, because heterogeneity is the object
  of study, not the level.
- **An external benchmark** — regress the local market on a regional or
  global index, so the local reaction is measured against something the
  local event did not move.
- **Surprise regression** — market return on policy surprise, which is not a
  CAR study at all.

**If 4b hardcodes "market model against the local index", macro events
cannot use it and it gets built twice.** That is the concrete cost of
ignoring this section while building 4b.

### Statistical power — honestly

The request asks for an honest assessment. Here it is, and it is not
encouraging.

**The decisive point is independence.** A corporate event study with N
events draws on N *approximately independent* observations: different firms,
different dates, largely idiosyncratic reactions. A macro event study with N
events has N observations **full stop** — every security experiences the
same shock simultaneously, so the cross-section within one event is one
observation, not many. Sampling 300 EGX names on FOMC day does not give 300
data points; it gives one, measured 300 ways.

This inverts the usual intuition that macro data is "big". It is the
smallest dataset in the project.

| Macro event type | ~Count over 15y | Supports inference? |
|---|---|---|
| US CPI releases | ~180 | **Yes**, for aggregate effects |
| US payrolls | ~180 | **Yes**, for aggregate effects |
| FOMC decisions | ~120 | **Yes**, aggregate only |
| CBE MPC decisions | ~120 nominal | **Marginal** — see below |
| Egypt sovereign rating actions | ~15–25 | **No** — descriptive only |
| Egypt annual budget | ~15 | **No** |
| EGP devaluations / float | **5** | **No. Not an event study.** |
| IMF programme announcements | ~4–5 | **No** |

Two aggravating factors:

- **Conditioning destroys power.** 120 FOMC events can plausibly detect
  whether decisions move markets on average. Split by surprise direction,
  then by regime (as the gold model already does, and must), and you are at
  20–40 per cell. Nothing subtle survives that.
- **CBE's 120 decisions do not pool.** `docs/BRIEF.md` §5 lists a market
  closure, a float and four devaluations. Nominal EGP is not comparable
  across those boundaries, so CBE decisions must be split by regime — and
  the regimes are short. The nominal count of 120 overstates the usable
  sample substantially.

**The events that matter most in Egypt are the ones with n ≈ 5.** A
devaluation study on four devaluations is a case study, and should be
labelled a case study — narrative evidence with `n_observations = 4` shown
prominently — never a statistical result. The existing `Evidence` contract
already forces that disclosure, which is exactly why it exists.

Compared against EGX corporate events: after the 595→435 enforcement cycle
and thin-trading exclusion, a realistic usable issuer set is perhaps 50–100
names. Common event types (dividends) then yield hundreds to low thousands
of *approximately independent* events; rare types (state divestment, CEO
resignation) yield tens. So the corporate path — even on a market
`docs/BRIEF.md` calls too small — remains a **larger and better-conditioned
dataset than the macro path** for everything except aggregate index effects.

---

## 4. Bitcoin as the second real asset

### Recommendation: no. A small US equity set is the better second asset.

The case for BTC is real and I do not dispute its premises: free reliable
data, no licensing blocker, no language barrier, no dependency on anything
blocked. All true, and all genuinely attractive after Phase 4a.

But those criteria select for *unblocked*, not for *useful*. The binding
constraint on this project is not a shortage of asset classes. It is that
**there is no equity valuation engine, no financial-statement ingestion and
no event study — and all three are what EGX needs.**

- **US equities exercise the same seams and build the needed engines.** SEC
  EDGAR is free, documented, API-accessible and explicitly welcomes
  identified automated access; free daily price data exists. Building
  statement ingestion, accounting-identity validation, an equity valuation
  model and a corporate event study there produces engines that **transfer
  directly to EGX the day data unblocks**. The ingestion adapter changes;
  the engines do not.
- **BTC exercises the seams and builds an engine that transfers nowhere.**
  A network-activity model for BTC informs no other asset in this project's
  stated roadmap (MENA equities).
- BTC also does the *least* to de-risk the actual blocker. If EGX data never
  unblocks, a project with a working equity engine can pivot to another
  venue; a project with gold and BTC models cannot.

`docs/BRIEF.md` §1 excludes both crypto and US equities from v0.1, so this
is genuinely a v2 choice either way — the exclusion does not settle it.

**If the goal is specifically to stress the venue seam**, BTC does that
harder than anything else (24/7, no halts, no limits, multiple venues with
genuinely different prices). That is a legitimate reason to choose it — but
it is a reason about testing our abstractions, not about research output,
and it should be argued on those terms rather than as "the second real
asset".

### What a BTC model would be, if built

Specified as requested. **Not a DCF** (no cash flows) and **not the gold
model reused**.

Candidate drivers, grouped:

- **Supply** — the programmatic issuance schedule and halvings. Genuinely
  exogenous and known years in advance, which is rare and valuable: unlike
  almost any other input in this project, it cannot be caused by price.
- **Network activity** — active addresses, transaction count, fee revenue,
  hash rate as security spend.
- **Flows** — exchange net flows, spot ETF flows (post-2024), realised cap
  and its relation to market cap.
- **Liquidity and risk conditions** — global liquidity proxies, DXY, real
  yields *as a risk-appetite input rather than the dominant driver*.
- **Regime** — an adoption-phase state alongside a risk-appetite state.

### Why the gold model does not transfer

In the same spirit as the COMI page's explanation of why gold's model is not
reused for a bank:

- **Supply elasticity is opposite.** Gold's mine supply responds to price
  over years; Bitcoin's issuance is fixed by protocol and completely
  price-insensitive. A model that treats supply as a market-clearing
  response is wrong for one of them by construction.
- **Gold's dominant driver is not Bitcoin's.** Gold is priced substantially
  off real yields — the opportunity cost of holding a non-yielding store of
  value. Bitcoin has historically traded far more like a high-beta risk
  asset than a rates-sensitive hedge. Importing a real-yields-dominant
  regime classifier would impose gold's causal story on an asset that has
  not behaved that way.
- **Central-bank demand has no analogue.** The WGC official-sector driver
  is central to gold and simply does not exist for Bitcoin.
- **Observability is inverted.** Gold has essentially no daily demand data;
  Bitcoin has an entire public ledger. A model that ignores on-chain data
  discards Bitcoin's main advantage, and gold's model has no place to put it.
- **The decisive one: adoption trend.** Bitcoin's history is dominated by an
  adoption S-curve with no analogue in a 5,000-year-old monetary metal. A
  levels regression on macro drivers would attribute adoption growth to
  whatever macro variable happened to trend over the same window. Given ADR
  0023 already records that gold's levels regression is near-unit-root and
  potentially spurious, **the same construction applied to Bitcoin would be
  materially worse**, and shipping it without differencing or cointegration
  testing would not be defensible.

### The methodological risk that would need solving first

On-chain activity is **endogenous to price**. Rising prices attract
attention, which raises active addresses and transaction counts, which then
appear to "predict" price. Any BTC model built on network metrics without
addressing that reflexivity will produce impressive in-sample fits and no
information. This is the central obstacle, and it should be resolved in
design before any adapter is written — not discovered afterwards.

---

## 5. QA / research-quality layer

### Inventory first: most of this is already enforced

Verified against the current codebase, not recalled:

| Guarantee | Where enforced |
|---|---|
| Uncertainty interval required on every result | `Evidence.uncertainty` (required field) |
| Interval bounds must be ordered | `Interval.__post_init__` raises |
| `n_observations` required (explicit, never defaulted) | `Evidence.n_observations` |
| Monetary/return results must carry a currency | `Evidence.__post_init__` raises (ADR 0009) |
| Provenance on every result | `Evidence.provenance` |
| Model caveats travel with the number | `Evidence.assumptions` (ADR 0023) |
| No future data can be read | `tests/leakage/` — 4 files, property-based, planted-future, revision chains |
| Interval crossing zero ⇒ "inconclusive" | `core.interpretation.read_divergence` |
| No BUY/SELL language | `find_verdict_language`, word-boundary, tested against rendered page |
| No blank/zero where an answer is missing | `Unavailable` + 3 `UnavailableReason` cases |
| Every computation logged | `run_adapter` / `run_valuation` chokepoints; failures deliberately unlogged |
| Autocorrelation-aware standard errors | Newey-West HAC (ADR 0023) |
| Single asof query API, append-only, no raw table access | `BitemporalStore` |
| UI contains no logic | `tests/test_ui_architecture.py` |
| No copyleft dependencies | CI license gate |

**Nothing above should be respecified, and no second enforcement layer
should be added.** These are enforced at construction; a parallel validator
would drift from them and produce contradictory verdicts.

### The genuine gaps — three, all narrow

1. **No single surface reads them per result.** The information exists but is
   scattered across `Evidence` fields, `assumptions` keys and the run log.
   There is no way to ask "how good is this specific result?" and get one
   structured answer. This is the real gap.

2. **The experiment log is written and never read.** It was built for
   multiple-testing correction (`docs/BRIEF.md` §1) and ADR 0015 recorded
   that nothing consumes it. Nothing still does. The number of prior runs of
   the same `model_id` is exactly the multiple-testing exposure a reader
   needs, and it is sitting in the store unused.

3. **Staleness is per-driver, never aggregated.** `DriverAttribution`
   carries `staleness_days`; nothing reports "the oldest input behind this
   number is 210 days old", which is the form a reader can act on.

### What to build: a reader, not a rulebook

A read-only reporter that, given an `Evidence` or `ValuationResult`, emits a
structured quality record: sample size; interval width relative to the
estimate; whether the interval crosses zero; maximum and mean input
staleness; which caveats are attached; whether provenance is complete; and
prior-run count for the same `model_id`.

It computes no research quantity, enforces no new invariant, and can reject
nothing. It reads what is already true and presents it in one place. Scoped
that way it is small, additive, and cannot drift from the invariants it
reports — because it does not restate them.

---

## 6. Common research-page structure

### The requested narrative maps onto what exists

| Narrative section | Current field |
|---|---|
| What is happening | `price`, `data_source` |
| Why | `valuation.result.attributions` |
| What history says | `valuation.result.sample`, `regime`, `regime_plain` |
| What is unusual | `valuation.result.divergence`, `reading` |
| What would invalidate | `invalidations` |
| What data is missing | *(distributed across the `Unavailable` sections)* |

Only the last needs work, and only as **presentation**: the information is
already present in each `Unavailable`, but a reader must scan the whole page
to assemble it. A summary block listing every unavailable section with its
reason would answer "what is missing here?" in one place. No type change.

### Does `Value | Unavailable` extend to BTC and macro?

**BTC: yes, unchanged.** `price` works (with the 24/7 caveat from §1),
`valuation` holds a BTC model, `fundamental_evidence` is `NOT_APPLICABLE`
(no issuer, no statements — network metrics are model *drivers* and appear
in attribution, not accounting evidence), `event_evidence` is
`ENGINE_NOT_BUILT` until 4b. The three reasons cover it.

**Macro: no, and it should not be forced.** A CPI release is not an asset
and has no price, no fair value and no divergence. Rendering it through
`AssetResearchView` would produce a page that is `Unavailable` in almost
every field for reasons that are category errors rather than gaps —
precisely the confusion `UnavailableReason` was introduced to prevent.

Two coherent options:

- **(a) Macro as evidence, not as a page.** Macro series are inputs to asset
  models and appear in attribution and provenance, as FRED data already
  does. No new page type. **Recommended for v2.**
- **(b) A separate event page type** — what happened, what was expected, how
  markets reacted, over what history — sharing `Unavailable`, `DataSource`
  and `ProvenanceItem` but not `AssetResearchView`. Only worth building once
  4b exists and macro reactions can actually be computed.

### Does `UnavailableReason` need a fourth case?

The candidate is something like `ACCESS_BLOCKED` — data exists but is not
legally or commercially reachable, which is exactly EGX's situation and is
currently expressed as `DATA_UNAVAILABLE` plus a `blocked_by` string.

**Recommendation: no, not yet.** `blocked_by` already carries the
distinction in a form a reader understands, and each additional enum case is
a concept every future contributor must learn and every UI must render
distinctly. Add it only if the distinction starts driving genuinely
different treatment — for example, if a page should show a "request access"
path for blocked sources but not for unbuilt engines.

---

## 7. Sequencing

### Independent of both blockers

- QA reporting surface (§5) — reads existing structures only.
- US macro adapters (§2) — Treasury, BLS, BEA follow `FredAdapter`'s shape.
- Investigation (not adapters) of CBE, CAPMAS, MoF, FRA — the Phase 4a
  treatment, which may return the same answer EGX did.
- BTC or US equity *data* adapters, if a second asset is chosen.

### Gated behind Phase 4b (event study)

- Everything in §3, without exception.
- `historical_event_reactions` on any page, for any asset.
- Any "what is unusual" claim that rests on event history.
- Information-flow anomaly work (`RESEARCH_ETHICS.md` §1), which is
  event-window analysis by another name.

### Gated behind the EGX data blocker

- EGX corporate events, and therefore the EGX half of 4b's validation.
- The fundamental quality engine (`docs/design/fundamental-quality-engine.md`),
  which needs statement ingestion.
- Egyptian macro adapters, which face the same access risk and should be
  scheduled only after their investigation returns.

### Recommended order

1. **Close v0.1.** Unblock 4a (a decision, not work), then build 4b — with
   §3's four requirements designed in, so it is built once.
2. **QA reporting surface.** Small, independent, and makes every subsequent
   result more legible.
3. **Choose and build the second asset** (§4 recommends US equities over
   BTC), which validates the equity engine and event study against free
   data.
4. **Registry via entry points** — at asset three, not before.
5. **US macro layer**, then macro event studies once 4b exists.
6. **Egyptian macro layer last** — highest effort, most uncertain outcome.

---

## 8. Risks

### Scope expansion — the dominant risk

v0.1 has five items; one is not started, and two Definition-of-Done criteria
are unmet. This document describes six additional workstreams: a registry
refactor, two macro source families, macro event studies, a third asset
class with its own model, a QA layer and a page restructure.

`docs/BRIEF.md` §1 is unusually direct about this: *"Build exactly these five
things, fully, with tests"*, *"This is a ceiling, not a wishlist"*, and *"If
you believe something not on the list is needed: STOP AND ASK."*

**Assessment: this expansion should not begin before v0.1 closes.** Stated
plainly, as requested. The specific reasons:

- **The critical path is blocked on a decision, not on capacity.** Adding
  work does not unblock it, and makes the blockage less visible.
- **The Egyptian macro layer is unbounded.** PDF-first, Arabic, no known
  APIs, possible access restrictions, and no vintage metadata (§2). It could
  absorb arbitrary effort and return little. Unbounded-effort items are the
  worst possible thing to start while the critical path is stalled.
- **Model count drives maintenance.** Each model needs its own caveats,
  tests, empty-state treatment and page handling. A third model before the
  second engine (equity) exists inverts the priority.
- **The registry refactor is speculative generality.** It changes working,
  tested code for a benefit that arrives at asset three.

### Specific risks within the plan, if it does proceed later

- **4b built twice.** The single highest-cost mistake available. §3's
  benchmark requirement is the one most likely to be missed, and it cannot
  be retrofitted cheaply.
- **Spurious macro-event findings.** Small N, non-independent observations,
  and heavy conditioning. The `Evidence` contract forces `n_observations`
  into the open, which is the main protection — but only if results with
  n ≈ 5 are labelled case studies rather than statistics.
- **Bitemporal integrity quietly degrading.** PDF sources without vintages
  would sit in the same table as FRED data with full vintages, and
  `tests/leakage/` cannot tell them apart — it verifies the store honours
  `knowledge_date`, not that `knowledge_date` was true (§2).
- **BTC reflexivity.** On-chain metrics are caused by price; a model built
  on them without addressing that will fit beautifully and mean nothing.
- **Scope creep into a US equity tool.** The mitigation for §4's
  recommendation: US equities are a *validation venue for engines EGX
  needs*, not a product direction. If US coverage starts acquiring features
  EGX will never use, that boundary has been crossed.

### What should happen instead

Close v0.1. The highest-value action available is not in this document: it
is the Phase 4a data-access decision — reach `egx.com.eg` to read its terms,
or subscribe to a vendor — which is a decision for the repository owner
(`GOVERNANCE.md` §5) and unblocks the only unfinished v0.1 engine.
