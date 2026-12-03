# 31. Mean-adjusted returns: a false-positive generator under event clustering

Date: 2026-08-17

## Status

Accepted. The specification is **implemented and available**, with the
limitation below as its headline property rather than a caveat.

## Context

ADR 0030 left the EGX benchmark blocker open: no index symbol works, and a
synthetic index built from today's 219 survivors would be
survivorship-biased by an unquantifiable amount.

The obvious escape is the **mean-adjusted** specification — the normal
return is the estimation-window mean, `AR = R_it − mean(R_i)`, with no
market term. It needs no benchmark. It is a standard textbook alternative to
the market model.

It was not previously implemented; this ADR records adding it **and why it
must not be used as the answer to the missing index.**

## The limitation

**Mean adjustment removes no market movement.** It subtracts a constant.

Whether that matters depends entirely on how events are distributed in
calendar time:

- **Events spread across time.** Each event's window sees a different,
  roughly independent market move. Averaging across events cancels them, and
  the CAAR converges on the stock-specific effect. Mean adjustment is noisy
  but not biased.
- **Events clustered in time.** Every event sees the *same* market move. It
  is common across events, not independent, so **averaging does not cancel
  it — it accumulates in the CAAR.**

Clustering is not an edge case for this project. Earnings arrive in seasons.
Dividends follow the AGM calendar. Regulatory deadlines apply to everyone at
once. `docs/BRIEF.md` §4 separates scheduled from unscheduled events
precisely because scheduled ones cluster, and every one of the first five
hypotheses in `docs/design/strategy-universe.md` involves clustered events.

## What was measured

A synthetic world: 25 events all on the same trading day, market flat
through the estimation window then trending through the event window, β=1.2,
and a **true stock-specific effect of exactly zero.**

| Specification | CAAR | 95% interval | sign test | t-test |
|---|---|---|---|---|
| Market-adjusted (Dimson) | +0.010 | [−0.017, +0.037] | 0.84 | 0.51 |
| **Mean-adjusted** | **+0.114** | **[+0.089, +0.140]** | **0.0000** | **0.0000** |

The market-adjusted result is correct: no effect, interval straddling zero,
nothing significant.

The mean-adjusted result is **an 11% abnormal return, with an interval that
excludes zero, confirmed significant by two of the three tests, on a world
where the true effect is zero.** Every part of that is false.

Across seeds the false CAAR reached **+26%**.

### The mechanism, as an identity

The false CAAR is not noise and not a small bias. It is:

```
CAAR(mean-adjusted) ≈ β × (market return over the event window)
```

Verified across four independent seeds to within 25%. Under clustering, the
mean-adjusted study **is not measuring the securities at all** — it is
measuring the market, scaled by beta, and reporting it as an abnormal
return.

Two consistency checks confirm the mechanism rather than a coincidence:

- Across worlds, the mean-adjusted CAAR correlates with the realized market
  move at **r > 0.95**, while the market-adjusted CAAR stays within ±5% of
  zero. A specification whose answer moves with the benchmark is reporting
  the benchmark.
- A world where the market happened to move only ~2% produces **no** false
  positive — the false CAAR is proportional to the market move, exactly as
  the identity predicts.

### It does not even solve the problem that motivates it

The engine derives its trading-day grid from the benchmark's own observed
bars (ADR 0027 — this is what handles holidays correctly). So a study still
**cannot run without a benchmark**, whatever the specification. Mean
adjustment removes the market from the *model* while still requiring it for
the *calendar*: all of the exposure, none of the correction.

Pinned by
`test_the_specification_still_requires_a_benchmark_so_it_solves_nothing`.

### A side finding: the rank test resists this better

Under clustering with a true effect of zero, across seven worlds:

| Test | False positives |
|---|---|
| Corrado rank | **3 / 7** |
| Generalized sign | 6 / 7 |
| Parametric t | 6 / 7 |

Against a nominal 5%, all three are badly broken — but the rank test fires
roughly half as often. Its ranks are bounded within each event's own window,
so a common drift can elevate them without running away; the sign test
merely counts positive CARs (a common drift makes nearly all positive), and
the t-test divides by a cross-sectional standard deviation that a common
shift leaves small.

This is the **first evidence in this project that a non-parametric test
outperforms the t-test**, and ADR 0027 has been updated, since it explicitly
asked to be. The claim is narrower than "non-parametric wins": the sign test
is also non-parametric and failed as badly as the t-test. What helps is the
rank test's bounded transformation specifically — and it is a difference of
degree, not immunity.

## Decision

Implement `BetaMethod.MEAN_ADJUSTED`, and record the above as its **headline
limitation** — in the enum member's own docstring, in this ADR's title, and
in `test_event_clustering.py`, whose module docstring states the mechanism
before any test runs.

It is kept rather than omitted because it is genuinely the right
specification for **non-clustered** events, and because a reader comparing
the two specifications on the same data learns more about their own result
than either number gives alone. The gap between them is not noise — it is
the market.

**It must not be used** for clustered events, which is most of what this
project intends to study, and it must never be reached for as a workaround
for the missing index.

## Consequences

- The enum is now named slightly more narrowly than its contents
  (`BetaMethod` selects a normal-return specification, and one member
  estimates no beta). Documented rather than renamed, since the name is
  referenced across the package and in committed ADRs.
- Implemented as a `MarketModel` with `beta = 0`, so the rest of the engine
  needs no special case — `normal_return(R_m) = alpha` for any market
  return. That is both the mechanism and the hazard, in one line.
- This is a concrete instance of the general warning in
  `docs/design/strategy-universe.md` caveat 1: a specification that produces
  significant results where nothing is happening is a false-discovery
  generator, and the multiple-testing correction of ADR 0028 does **not**
  protect against it. The correction accounts for how many times you looked;
  it cannot detect that the thing you were looking at was the benchmark.
- **The benchmark blocker stands.** Nothing here relieves it, and this ADR
  exists partly to close off the most likely attempt to route around it.
