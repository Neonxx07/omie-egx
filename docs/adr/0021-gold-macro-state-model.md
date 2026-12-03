# 21. The gold macro-state model: regime rule, staleness, vintage, attribution

Date: 2026-08-16

## Status

Accepted.

## Context

`docs/BRIEF.md` §2 (Phase 3) requires a macro-state valuation model for
gold, explicitly **not a DCF** ("Gold is a positioning / substitution asset
with no cash flow"), with drivers real yields, USD, inflation/liquidity,
central-bank purchases, macro regime and trend; output an `Evidence` bundle
plus a divergence estimate with driver attribution. §6 requires it to
implement a `ValuationModel` protocol (the asset-class seam).

Several design choices were not determined by the brief and needed
deciding.

## Decisions

### The model shape

Log gold price regressed on the driver set, estimated by OLS **within the
current macro regime**, then evaluated at the current driver values.
Divergence is observed price versus that fitted value. No discounting, no
terminal value, no cash-flow assumption anywhere — the type system helps
here, since `ValuationResult` has no field that would tempt one.

### Regime classification: a stated rule, not a fitted latent state

Regimes are classified from the real-yield **level** (below zero) and
**trailing 60-observation direction** (a rise of ≥0.50pp), giving
`NEGATIVE_REAL_YIELDS`, `RISING_REAL_YIELDS`,
`POSITIVE_STABLE_REAL_YIELDS`. The brief names real yields "dominant in most
regimes", so keying the label on them is faithful to the stated model.

An HMM or clustering approach was rejected: with the history available it
would fit noise, and it would produce a regime label no user could
interrogate. A two-line rule is auditable; a latent state is not. This is
also why the thresholds are module constants rather than fitted — they are
judgement calls, and they should look like judgement calls.

The classifier reads only asof-visible data, so a regime label is itself
point-in-time.

### Estimation sample: regime-restricted, not pooled

The sample is the observations sharing the current regime label, not all
history. This is the direct consequence of regime-dependence being the
model's premise — pooling would assume the relationship is stable across
regimes, which is the thing being denied.

The cost is a small `n_observations` (58–93 on the current fixture). That
cost is the point: `Evidence.n_observations` is required precisely so a
60-observation estimate is structurally distinguishable from a
400-observation one, and this model cannot hide behind a large pooled
sample.

`InsufficientEvidence` is raised rather than returning a number when the
sample cannot support the coefficient count (fewer than 3 observations per
coefficient). A number with a meaningless interval is worse than no number.

### Vintage selection: latest visible

For each `effective_date`, the model uses the latest vintage published on or
before `asof`. Point-in-time correctness comes from the store's
`knowledge_date <= asof` filter, which has already discarded anything
published later; among what remains, the latest vintage is exactly what a
researcher standing at `asof` would have had.

> **Superseded.** An earlier version of this ADR claimed a backtest of this
> model "would need as-first-reported and would need its own selector".
> That was wrong, and is corrected in ADR 0022: latest-known-at-`asof` is
> the correct default for macro research *including* backtesting.
> `as_first_reported` answers a different question (reaction to an initial
> announcement), not a stricter version of the same one.

### Staleness tolerance lives on the model, not on `MacroObservation`

Each driver declares `max_staleness_days` in its `DriverSpec`. This was not
added as a schema field because the store's job is recording what was known
and when; how old a CPI print may be before it stops informing an estimate
is a modelling opinion, and two models can reasonably disagree.

Forward-filling a driver *level* within tolerance is correct point-in-time
behaviour — the last published CPI genuinely is the current known CPI — and
is **not** the forward-fill the brief forbids (§1: "Never forward-fill stale
prices into a market model"). That prohibition is about fabricating a price
observation on a day an instrument did not trade, which invents a return
that never happened. No driver here is a traded price. The distinction is
stated in `_StepSeries.value_at` because it is exactly the kind of thing a
future reader would otherwise flag as a violation.

### Central-bank purchases: optional and low-frequency by construction

WGC data is quarterly and manually supplied. Three consequences, all
deliberate:

1. `required=False` — the model must produce a valuation when nobody has
   loaded a WGC file, degrading rather than failing.
2. A 250-day staleness tolerance, versus 10 days for daily FRED series.
3. Dropped from the fit, with a reason recorded in
   `assumptions["omitted_drivers"]`, when it is constant across the regime
   sample — which is the *normal* case, since a quarterly series often has
   one value inside a three-month window. Regressing on a constant column
   would produce a coefficient that reads as a finding and is an artefact.

This is what "must not assume responsive or high-frequency data" means
operationally.

### Attribution: decomposition around the regime's own average conditions

`contribution_log = coefficient × (current_value − regime_sample_mean)`, so
`sample.mean_log_price + Σ contributions == fitted log fair value` exactly.
Each contribution reads as "what this driver being where it is, rather than
at its regime average, does to fair value", and `contribution_pct` expresses
it as a percentage a human can read.

`EstimationSample` (in `core.valuation`) reports the sample's size, span,
mean log price and per-driver means. It exists so the attribution can be
checked against the reference point it claims to be measured from. Without
it the obvious test — derive the baseline from the answer, then confirm the
answer — is tautological and cannot fail; that mistake was made and caught
during this phase.

### Two different intervals, deliberately

- `fair_value` carries a **conditional-mean** interval: uncertainty in the
  estimate of fair value.
- `divergence` carries a **prediction** interval: estimation error *plus*
  residual variance, which is what judging an observed price against the
  model requires.

Conflating them would overstate confidence in the divergence — the number a
reader is most likely to act on. `scipy.stats.t` supplies the quantile;
substituting a normal quantile would understate intervals at exactly the
sample sizes this model produces.

## Consequences

- Fitted coefficients on the current fixture are describing a seeded random
  walk and carry no economic meaning. The tests assert machinery properties
  (decomposition exactness, regime restriction, leakage, staleness
  handling), never coefficient signs, which would be asserting facts about
  the RNG.
- The model is USD-only. `docs/BRIEF.md` §1 wants both EGP and USD, but no
  CBE FX series is wired up in any phase built so far (ADR 0007), so an EGP
  figure would be invented. `assumptions["numeraire_note"]` states this on
  every result rather than leaving the omission silent.
- `trend` from the brief's driver list is not fitted as a separate term.
  Within a single regime window the sample is short and a time trend is
  close to collinear with the drifting macro levels; adding it would consume
  a degree of freedom to fit a slope that duplicates them. Revisit if
  regime samples ever get long enough to identify both.
- Every valuation goes through `gold.valuation.value_gold` →
  `run_valuation`, which logs an `ExperimentRun`. Failed computations are
  deliberately not logged: the log counts computations that produced a
  result, and inflating it with exceptions would corrupt the
  multiple-testing count it exists to support.
