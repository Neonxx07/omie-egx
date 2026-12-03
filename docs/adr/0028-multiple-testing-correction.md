# 28. Multiple-testing correction, and a t > 3.0 hurdle

Date: 2026-08-16

## Status

Accepted. Phase 4c.

## Context

`docs/BRIEF.md` §1 required the experiment log from Phase 1, warning that
retrofitting it later "means early experiments go uncounted, which defeats
its entire purpose (multiple-testing correction)". ADR 0015 recorded that
nothing read it yet, deliberately, because no engine existed to produce a
run. Engines now exist, and `docs/design/v2-scope.md` §5 identified the
unread log as the one genuine gap in the QA story.

Reading it now, before any strategy work begins, is the point. A trial
count assembled after the fact is a number someone reconstructs from
memory.

## Decisions

### The trial count is derived, never supplied

**This is the load-bearing decision.** No public entry point in
`core.trials` or `omie-inference` accepts a trial count as an argument, and
a test asserts that no such parameter exists on any of them.

The reasoning is about incentives rather than correctness. A researcher who
*can* type the number of trials into a correction will type an
optimistic one — not dishonestly, but because the count that comes to mind
is "the variants I still think of as serious", not "every variant I ran".
The correction is only worth having if the number is not theirs to choose.

Two counts are exposed, because they answer different questions:

- **`trials_for_model`** — how many times this specification family has been
  run. Statistically the right unit for selection bias within a search: 200
  momentum variants is 200 chances for one to look good.
- **`research_trials_total`** — every hypothesis test in the log. Reported
  alongside because renaming a model to reset its own count is the obvious
  way to game the first number, and a reviewer seeing both can spot it.
  There is no way to prevent the rename; there is a way to make it visible.

### `RunKind` classifies runs explicitly

Fetching prices is not a hypothesis test. Without the distinction, a trial
count would be inflated by every data refresh and researchers would rightly
stop believing it.

Classified by an explicit enum on `ExperimentRun`, stamped by the
chokepoint that creates the run — not inferred from `model_id` naming.
Guessing which runs count as trials is precisely the judgement that must
not be guessable, and a naming convention is guessable.

The field **defaults to `RESEARCH`**. An unclassified run should inflate
the count rather than vanish from it; erring toward over-correction is the
safe direction.

### The hurdle is t > 3.0, not t > 2.0

Following Harvey, Liu & Zhu (2016), *"…and the Cross-Section of Expected
Returns"*.

Their argument: hundreds of factors have been published, and the
literature reports only the survivors. Under that much searching, the
conventional t > 2.0 threshold — which assumes a *single* test — produces a
false-discovery rate they estimate at well over half. Adjusting for the
number of tests actually conducted across the literature, they conclude a
newly proposed factor needs roughly **t > 3.0** before it should be
believed.

Three reasons this project adopts it rather than treating it as advisory:

1. **The searching is real and ours.** The strategy universe under
   consideration (`docs/design/strategy-universe.md`) runs to hundreds of
   techniques; across parameters, horizons and assets that is tens of
   thousands of tests. Harvey-Liu-Zhu's premise describes this project
   exactly.
2. **EGX makes it worse, not better.** A small, thin market yields fewer
   independent observations per test, so a given t-statistic rests on less
   data than the same number would elsewhere.
3. **The 2.0–3.0 band is where the false discoveries live.** A result
   clearing 2.0 but not 3.0 is therefore reported as **not clearing**, with
   `clears_conventional` shown beside it so the gap is visible rather than
   smoothed over.

3.0 is not a magic number and is not claimed to be. It is a defensible
default from the literature that most closely matches this project's
situation, and it is a module constant so that changing it is a visible,
reviewable act rather than a silent one.

### Deflated Sharpe Ratio (Bailey & López de Prado 2014)

Implemented with the full higher-moment correction: negatively skewed,
fat-tailed returns — which is what strategies that appear to work usually
have — make a given Sharpe *less* impressive, and the correction says so.

The benchmark is the expected maximum Sharpe of the best of N *worthless*
strategies, which grows with N. That growth is the mechanism by which the
correction bites, and it is tested directly.

**An honest weakness.** The benchmark needs the cross-trial dispersion of
Sharpe ratios. Our log records each run's result but not, in general, a
Sharpe per trial, so when those are unavailable the implementation falls
back to the asymptotic standard error of a single Sharpe estimate — a
weaker assumption. The result carries `variance_source` stating which was
used, because presenting the two as equivalent would overstate the
rigour. Recording per-trial Sharpes in the log would remove the fallback;
that is a change for whichever phase first runs strategy backtests.

**A blind spot, not a weakness of the estimator.** The DSR corrects for
*how many times you looked*. It cannot correct for a specification that
manufactures a result on the first look. ADR 0031 measured exactly that
case: mean-adjusted returns under event clustering produce CAAR up to +26%,
with intervals excluding zero, on synthetic worlds whose true stock-specific
effect is zero. That is one trial. The trial count is 1, the deflation is
negligible, and the DSR passes it — correctly, by its own definition, and
uselessly.

The reason is that the false result is not sampling noise: it is
`β × market return`, a deterministic term the specification leaves in the
abnormal return. No correction for multiplicity removes a bias, because
multiplicity is not what put it there. A reader who takes "survived the DSR"
as "is real" will be wrong in precisely this way, so it is recorded here
rather than only in 0031, where only someone already investigating
mean-adjusted returns would find it.

The practical consequence: the corrections in this ADR are necessary and not
sufficient. Specification validity is a separate gate and has to be argued
separately — see ADR 0031.

### Probability of Backtest Overfitting via CSCV (Bailey et al. 2017)

Complements the DSR rather than duplicating it. DSR asks whether *one*
Sharpe is large given the search; PBO asks whether the *choice* between
candidates generalises at all — whether the in-sample winner keeps winning
out-of-sample or swaps places with something else.

Requires at least two candidates. With one candidate there is no selection
step and therefore nothing to overfit; the call raises rather than
returning a number, because the question is meaningless rather than merely
unanswerable.

### Significance claims carry their trial count

`Evidence.assumptions` on every event study output now includes the trial
summary alongside `n_observations`. Sample size and search size are
different questions and a result is interpretable only with both — a
p-value without the search behind it is not a finding.

## Consequences

- New package `omie-inference`. **Not a research engine**: it produces no
  estimate of its own, only a judgement about how much of an existing one
  survives the search that produced it. The ledger itself lives in
  `core.trials` so that engines can read a trial count without taking a
  numpy/scipy dependency.
- `ExperimentRun` gained a field and the `experiment_log` table a column.
  The store still offers no way to delete or amend a run: a trial count
  that can be edited after the fact is not a trial count.
- The correction is demonstrated to bite —
  `test_a_result_that_passes_at_one_trial_fails_at_two_hundred` holds the
  data fixed and varies only what the log records.
- Nothing yet writes per-trial Sharpe ratios, so the DSR fallback is what
  runs today. Flagged above rather than left to be discovered.
