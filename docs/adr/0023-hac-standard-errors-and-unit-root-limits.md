# 23. HAC standard errors, and stating the near-unit-root limitation

Date: 2026-08-16

## Status

Accepted.

## Context

The Phase 3b model reported plain OLS standard errors. Two problems:

1. **Serial correlation.** Daily macro drivers are strongly autocorrelated —
   yesterday's real yield tells you most of what today's does. OLS standard
   errors under positive serial correlation are not merely imprecise, they
   are systematically *too narrow*. The model was advertising confidence the
   data does not contain.
2. **Near-unit-root regressors.** Real yields, the USD index, the CPI level
   and gold itself are all highly persistent, close to random walks over
   samples of this length. A levels regression of one such series on others
   is the textbook spurious-regression setup: strong-looking fit, precise-
   looking coefficients, no stable underlying relationship.

Neither was stated anywhere a reader of the output would see.

## Decision

**Newey-West HAC standard errors** (Bartlett kernel, bandwidth
`4(n/100)^(2/9)`, giving 3 lags at these sample sizes) replace the OLS
sandwich for the coefficient covariance. The fair-value interval uses
`x0' V_HAC x0`; the divergence prediction interval uses
`sigma^2 + x0' V_HAC x0`. On the current fixture this widens the 2022
fair-value interval from 3.01% to 3.80% of fair value — the correction is
material, not cosmetic.

**Three limitations are recorded in `Evidence.assumptions`**, so they travel
with every number the model emits and surface in the UI's risk list rather
than living only in a docstring:

- `coefficient_interpretation` — the coefficients are **not structurally
  interpretable**. They are within-regime correlations between persistent
  series, not elasticities. They must not be quoted as "the effect of real
  yields on gold", used for scenario analysis, or compared across regimes.
  The attribution decomposition stays arithmetically exact — it describes
  what moved *this model's* answer — but that is a statement about the
  model, not about gold.
- `interval_caveat` — the reported intervals are a **lower bound on true
  uncertainty**. HAC corrects for serial correlation and heteroskedasticity
  but assumes a stationarity that near-unit-root regressors violate; under a
  genuine unit root the conventional t reference is not right at all. The
  intervals are wider and more honest than OLS, and still narrower than the
  truth.
- `known_limitation_unit_root` — differencing, or cointegration testing with
  an error-correction model, is the correct fix and is **deferred to v0.2**.

Deferring rather than attempting it now is deliberate: docs/BRIEF.md §1
scopes v0.1 to five things done fully and warns that the project's failure
mode is "building nine things to 30%". Doing cointegration properly also
needs materially more history than three regime windows provide.

## An honest note on the HAC implementation

The estimation sample skips days whose drivers were missing or stale, so
"lag 1" means the next *included* observation, not necessarily the next
calendar day. The Bartlett weights therefore approximate a slightly
irregular series. This is recorded in `newey_west_covariance`'s docstring
and is one more reason the intervals are a floor rather than an exact
statement.

## Testing

HAC is tested directly on constructed data with known autocorrelation
rather than by rebuilding the model's design matrix inside a test —
duplicating model internals in a test makes it fragile and proves less:

- With AR(1) errors (ρ = 0.8) and a persistent regressor, HAC standard
  errors must exceed OLS.
- With independent errors, HAC must stay close to OLS (within 25%),
  confirming the correction is not simply inflating everything.
- The model must report the lag count it actually used.
- Every emitted `Evidence` must carry all three caveats.
