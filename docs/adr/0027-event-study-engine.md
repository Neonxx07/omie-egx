# 27. The event study engine

Date: 2026-08-16

## Status

Accepted. Phase 4b.

## Context

`docs/BRIEF.md` §4 specifies an event study with a Dimson or
Scholes-Williams thin-trading beta correction, estimation window t−250..t−31,
event window t−10..t+30, AR → CAR → CAAR, parametric *and* non-parametric
tests, bootstrap bands, and `n_observations` reported prominently. §1 warns
that forward-filling stale prices "silently invalidates everything".

`docs/design/v2-scope.md` §3 added a further requirement: build it once. A
market-wide macro event moves the local benchmark, so a market-model
abnormal return against that benchmark is mechanically ~zero. If the engine
hardcodes "market model against the local index", macro studies cannot use
it and it gets rebuilt.

## Decisions

### A new package, `omie-eventstudy`

The engine is venue- and asset-agnostic and needs numpy/scipy. Putting it in
`core` would give every package a numerical dependency; putting it in
`egxdata` would tie a general engine to one venue.

### The trading-day grid comes from the benchmark's observed bars

Not from a Sunday–Thursday rule. The benchmark trades on every session the
market is open, so its bars *define* the grid — including holidays, which a
weekday rule silently gets wrong. This is not hypothetical: the real
12-month EGX pull contained **18 Sunday–Thursday dates with no trading**
(`docs/data-sources/eodhd.md` §4a). A calendar rule would have treated all
18 as sessions and shifted every window by up to 18 days.

Window offsets are therefore positions in that grid — trading days, never
calendar days.

### Strict no-fill, and its cost stated

A return exists for grid day *t* only when the security has a usable price
at *t* **and** at the immediately preceding grid day. Anything else is an
exclusion with a recorded reason. Three cases are distinguished: censored
(halt or limit), no trade, and no usable predecessor.

The third deserves note. If a security trades today but not yesterday, its
move spans multiple sessions; pairing that with a one-session market return
would misstate beta. The honest answer is no observation.

This is deliberately lossy. A name trading 40% of sessions keeps well under
half the observations a liquid one does — verified in
`test_thin_trading_shows_up_as_a_smaller_sample_not_a_confident_estimate`.
That loss is the point: it appears as a smaller `n_observations` rather than
as a confident estimate built on fabricated zeros, which would bias beta
toward zero — the exact pathology Dimson corrects.

### Dimson and Scholes-Williams, with the intercept recomputed

Dimson: regress on market returns at t−k..t+k simultaneously and **sum** the
slopes. Rows lacking a full set of leads and lags are dropped, never
zero-padded — padding would inject fabricated market returns.

One subtlety worth recording: the multi-term regression's own intercept is
not consistent with the *aggregated* slope. Alpha is therefore recomputed as
`mean(R_i) − beta_agg · mean(R_m)` over the estimation window, so the
normal-return line passes through the estimation means. Using the raw
intercept beside a summed slope would be internally inconsistent.

Scholes-Williams combines three univariate betas divided by `1 + 2·rho_1`,
where `rho_1` is the market's own first-order autocorrelation.

Both are verified against a constructed world where the response is
deliberately split half today, half tomorrow: OLS recovers ~0.6, Dimson
~1.2, which is the true total exposure.

### Non-parametric tests are primary — and the suite does **not** prove they should be

Corrado's rank test and Cowan's generalized sign test are flagged
`primary=True`; the t-test is reported with `primary=False` and a note
saying why.

**Honest qualification.** Experiments run while building this found that the
synthetic worlds here do *not* demonstrate non-parametric superiority:

- Under a normal null, all three tests hold roughly nominal size.
- Under a **fat-tailed** null (Student-t, df 2.5), all three still hold
  size — averaging 20 CARs invokes the central limit theorem, so the
  cross-sectional t-test is not the fragile thing intuition suggests.
- With one contaminated event (+60% on a single security), the t-test became
  *conservative*, not liberal: the outlier inflates the cross-sectional
  standard deviation more than the mean, shrinking the statistic.

So the "primary" designation rests on `docs/BRIEF.md` §4 and the
thin-trading literature, **not** on evidence produced here. Demonstrating it
would need the pathologies real thin trading produces — event-induced
variance changes, cross-sectional dependence from clustered event dates,
long runs of zero returns — none of which the current generator models.
`test_the_suite_does_not_demonstrate_nonparametric_superiority` asserts this
state of affairs so it cannot be quietly forgotten, and says to update this
ADR if it ever reverses.

> **Updated 2026-08-17 (ADR 0031).** It has partially reversed. Modelling
> the missing pathology — cross-sectional dependence from clustered event
> dates — produced the first evidence here that a non-parametric test beats
> the t-test. Under clustering with a true effect of zero, Corrado's rank
> test false-positived in 3 of 7 worlds against 6 of 7 for both the
> generalized sign test and the t-test.
>
> The claim is narrower than "non-parametric wins", though: the **sign test
> is also non-parametric and failed as badly as the t-test.** What resists
> is the rank test's bounded transformation specifically. And all three
> remain far above their nominal 5%, so this is a difference of degree, not
> a safe test. The "primary" designation is now supported on one axis
> (robustness to dependence) while still resting on the literature for the
> others.

### A long window legitimately dilutes a short effect

The rank statistic averages standardised ranks across the event window. A
one-day effect spread over the default 41-day window is genuinely weaker
evidence of a *sustained* abnormal return than the same effect over three
days. Measured: rank p ≈ 0.098 over t−10..t+30 versus p < 0.001 over
t−1..t+1, for the same planted effect. This is the test answering the
question it was asked, and is pinned by
`test_a_long_window_dilutes_a_single_day_effect` so it is not later mistaken
for a defect.

### Exclusions are reported, never silently dropped

An engine that quietly discards events it cannot handle reports a CAAR over
a self-selected sample. Every exclusion carries a reason, the count reaches
`Evidence.assumptions`, and `NoUsableEvents` carries the reasons when
nothing survives — because "why is N zero" is the entire question at that
point.

Incomplete windows are refused rather than truncated: an event whose t+30
has not happened yet would otherwise contribute a shorter CAR alongside full
ones.

### Built once for macro events

`Event` carries an **optional** entity (`None` = market-wide), a `scheduled`
flag, and a `metadata` channel for surprise covariates. The benchmark is a
parameter of the study. A market-wide event supplied without an external
benchmark is excluded with an explanation rather than returning a
mechanically-zero abnormal return.

The surprise-regression design macro studies need is **not** implemented —
only the shape that permits it without a rewrite.

### A fourth specification, added later and deliberately dangerous

`BetaMethod.MEAN_ADJUSTED` was added in ADR 0031. It needs no benchmark and
is the right choice for genuinely non-clustered events — and under
clustering it reports significant abnormal returns where the true effect is
zero, because the market component is common across clustered events and
accumulates in the CAAR instead of averaging out. See ADR 0031 before using
it; the limitation is that specification's headline property.

## What the engine can and cannot claim

**Can:** recover a planted abnormal return (+5% recovered as 4.5–5.0% across
configurations); report nothing when nothing is there; hold test size under
normal and fat-tailed nulls; correct thin-trading beta bias; refuse
underpowered or incomplete configurations; keep every window strictly behind
its `asof`.

**Cannot yet:** produce any result on the committed EGX fixture. That
fixture has **no market index** and only **84 trading days** against a
250-day estimation requirement. Verification is against purpose-built
synthetic worlds with known planted answers — which is the only way to check
an event study's correctness anyway, but it is not the same as a result on
real data.

**Blocked on, before any real EGX result:** multi-year price history (the
EODHD free tier's rolling year yields 242 trading days, below the 250 the
estimation window needs), and **MCDR corporate actions** — a single
unadjusted 10% bonus issue in the one real window pulled so far puts a
spurious double-digit one-day "return" in the raw series
(`docs/data-sources/eodhd.md` §4a). Feeding that to this engine would
produce a large, entirely artificial abnormal return.
