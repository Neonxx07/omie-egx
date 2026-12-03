# Design record — Fundamental Quality Engine (v0.2)

**Status: design record only. Not built, not scheduled, not scaffolded.**

No code, directories, stubs or types corresponding to this document exist,
and none may be created until the prerequisites in §5 are met and the owner
agrees to the scope (`GOVERNANCE.md` §6). This is written down so the
thinking is not lost, not as permission to start.

`docs/BRIEF.md` §1 scopes v0.1 to five things and warns that the project's
failure mode is "building nine things to 30%". This would be a sixth.

---

## 1. The design

Three types, separated so that the separation is enforced by the compiler
rather than by discipline.

### `RawMetric` — computed from statements, no judgement

`net_margin`, `roe`, `roic`, `interest_coverage`, `fcf`, `cash_conversion`,
`dilution`, `leverage`, …

A number and its definition. Carries no opinion and, critically, no
implication that any value of it is good or bad.

### `ContextualMetric` — the same value positioned against a referent

`company_history_mean` (with explicit `n_periods`), `sector_median`,
`sector_percentile`, `trend_direction`, `volatility`.

Carries **which referent was used, the peer set or period it came from, and
how many observations that referent rests on**. A referent without its
sample size is not a referent.

### `Interpretation` — a sentence, derived from `ContextualMetric` only

Carries the rule that produced it and the `n_observations` of the underlying
peer or history sample.

## 2. The two rules

> **RULE 1.** An `Interpretation` may not be produced where the
> `ContextualMetric` is unavailable. "4.45% net margin" alone yields **no**
> interpretation — not a cautious one, not a hedged one. None. A margin is
> meaningless without a referent.

> **RULE 2.** Thresholds are never hard-coded. "Low margin" is defined
> relative to sector and own history, never as an absolute number.

Rule 1 is the important one. The failure it prevents is the system
generating plausible-sounding commentary about a number it has no basis to
judge — which is exactly how a research tool becomes a confident-sounding
nonsense generator.

There is direct precedent in the existing codebase:
`core.interpretation.read_divergence` already refuses a directional reading
when the referent (the uncertainty interval) cannot support one, returning
"evidence is inconclusive" rather than a hedged verdict. Rule 1 is that
principle generalised, and `Evidence` already carries the
`n_observations` / `provenance` / `assumptions` fields `Interpretation`
would need.

## 3. Objections and corrections to the original sketch

### 3.1 The 5y/2y contradiction — resolved

The original sketch listed `company_5y_mean` as a referent while listing
"~2y point-in-time financials" as the prerequisite. Two years of history
cannot produce a five-year mean.

**Resolution: `company_history_mean` with an explicit `n_periods` field.**
The referent reports how much history it actually had rather than asserting
a fixed window it may not possess. A mean over 8 quarters and a mean over 20
quarters are then structurally distinguishable at the point of use, exactly
as `Evidence.n_observations` makes a 12-event study distinguishable from a
400-event one.

### 3.2 Peer sets on EGX are probably too small for percentiles

EGX is roughly 300 names. Split by sector, typical peer sets land somewhere
around 5–15 companies. A `sector_percentile` computed on n=8 is close to
meaningless, and `Interpretation` — correctly — forces that n to be
published beside it, which will make the weakness visible rather than
hiding it.

This is structurally the same problem the brief identifies for event studies
(§6a: "EGX alone (~300 names) will not yield enough events for reliable
inference — pooling across MENA is how we get statistical power").

### 3.3 But MENA pooling does not rescue sector percentiles — and this is a general limit

**This is the most important correction in this document, and it constrains
the pooling strategy well beyond the quality engine.**

Pooling across MENA venues plausibly rescues *event studies*: an abnormal
return around an earnings announcement is a return, measured in a common
way, and — with returns computed in a common numeraire — a Tadawul event and
an EGX event are broadly commensurable observations of the same phenomenon.

Pooling does **not** rescue *sector percentiles built from fundamentals*.
Margins, ROE and leverage are not comparable across:

- **Currency regimes.** Egyptian nominal figures span repeated devaluations
  (`docs/BRIEF.md` §5). A margin computed through a devaluation is not
  comparable to a Saudi margin, and often not to the same Egyptian company's
  own margin two years earlier.
- **Tax treatment.** Effective tax rates differ enough between MENA
  jurisdictions to move net margin and ROE materially, for reasons that have
  nothing to do with business quality.
- **Subsidy and price-control structures.** Energy, fuel and food subsidies
  — and administered prices — flow straight into cost of sales. A subsidised
  Egyptian industrial and an unsubsidised Gulf peer can show very different
  margins while operating identically.
- **Accounting and disclosure regimes.** Standards, consolidation practice
  and disclosure granularity differ by venue.

**Recorded as a general limit:** the venue abstraction buys pooling for
*market-based, return-like* quantities. It does not buy pooling for
*accounting-based level* quantities. Anything downstream that assumes "the
venue seam means we can pool" must state which of the two it is relying on.
This belongs in the MENA-pooling decision tracked in `GOVERNANCE.md` §5, not
only in this document.

### 3.4 Therefore: own-history is the primary referent

Given 3.2 and 3.3:

- **`company_history_mean` is the primary referent.** A company compared
  against its own past holds currency regime, tax treatment, subsidy
  structure and accounting policy roughly constant — the confounds that make
  cross-venue comparison invalid. Structural breaks (`docs/BRIEF.md` §5)
  still have to be declared, and a history spanning a devaluation must be
  handled in real or USD terms, never nominal EGP.
- **Sector-relative is secondary, and unavailable in thin sectors.** Where
  the peer set is too small to support a percentile, the correct behaviour
  is to produce **no sector-relative `ContextualMetric` at all** — which by
  Rule 1 means no sector-relative `Interpretation`. Not a wide interval, not
  a caveat: absence. The threshold for "too thin" is itself a decision to
  record when this is built.

This inverts the emphasis of the original sketch, which led with
`sector_median` / `sector_percentile`.

### 3.5 Sector classification must be bitemporal

A peer median computed with *today's* sector map and applied to a 2023
`asof` is precisely the leak `tests/leakage/` exists to catch. Companies are
reclassified; EGX listings went 595 → 435 in one enforcement cycle, so the
peer set itself changes through time.

Sector classification therefore needs the same treatment as
`UniverseMembership`: **full-state snapshots, not partial patches** (ADR
0011), with `knowledge_date`, resolved latest-known-at-`asof` (ADR 0022),
and leakage coverage added in the same change that adds the table (ADR 0020).

Two consequences that will be easy to get wrong:

- Reconstructing a peer set as of a past date must use the sector map *and*
  the universe *as known then* — including companies later delisted, or
  survivorship bias re-enters through the peer set even though
  `universe_asof` is correct.
- Which vintage of the underlying financials feeds a peer median is already
  settled by ADR 0022's reasoning: latest-known-at-`asof`, not
  as-first-reported. `as_first_reported` answers a different question
  (reaction to the initial print).

## 4. Position on the gold model's hard-coded thresholds

Rule 2 forbids hard-coded thresholds. The gold regime classifier
(`gold/regime.py`) uses two: real yield `< 0`, and a trailing change of
`>= 0.50pp`. Is that an inconsistency?

**Position: a principled exception for the first, a genuine inconsistency
for the second.**

- **`real_yield < 0` is principled.** Zero is not a tuned parameter; it is
  the economically meaningful boundary at which the opportunity cost of
  holding a non-yielding asset changes sign. It would be the same number in
  any dataset, and it is not a judgement about whether a value is "good".
- **`>= 0.50pp` is a tuned constant and Rule 2 does apply to it.** It was
  chosen to separate the fixture's regimes and has no external
  justification. The Rule 2-consistent form is a quantile of the series'
  own trailing-change distribution — the "relative to own history"
  construction Rule 2 demands — which would also make the classifier
  transportable to another asset without re-tuning.

Recorded rather than fixed: changing it now would alter research methodology
outside the current phase's scope, and it is documented in ADR 0021 as a
judgement call. It should be revisited when Rule 2 is adopted project-wide,
and this section is the reason not to let the two rules quietly diverge.

## 5. Prerequisites — none of which exist

1. **Financial statement ingestion from EGX/FRA filings.** Not started. The
   brief calls EGX data acquisition the project's single largest risk.
2. **Sector classification for the EGX universe**, bitemporal per §3.5. No
   source identified.
3. **Point-in-time financials across a meaningful peer set**, with enough
   history for `company_history_mean` to have a usable `n_periods`.
4. **A documented peer-set definition.** Given §3.3, the axes are at least
   sector × size band, and *not* venue — cross-venue fundamentals are the
   thing that does not pool. This needs writing down before any peer code
   exists.

Additionally, from `docs/BRIEF.md` §7: financial statement extractions must
pass accounting identities (assets = liabilities + equity; cash flow ties to
balance-sheet delta) **before entering the database**, rejected on failure,
not warned about. That belongs to the ingestion prerequisite, not to this
engine, but this engine is unusable without it.

## 6. Open questions for whoever builds this

- What is the minimum peer-set size below which no sector-relative metric is
  produced at all? (§3.4)
- Real terms or USD for `company_history_mean` across a devaluation, and how
  is a declared structural break reflected in the referent?
- Does `Interpretation` carry a machine-readable rule identifier, so that the
  experiment log can record which rules fired?
- Do `RawMetric` and `ContextualMetric` reuse `Evidence`, or sit beside it?
  They share the `n_observations` / `provenance` / `asof` requirements, and
  duplicating those is how the two drift apart.
