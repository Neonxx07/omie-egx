# 37. The research router decides what to work on next, and never scores

Date: 2026-09-20

## Status

Accepted.

## Context

The project has more candidate work than capacity, and the facts needed to
choose between them are all recorded — in ADRs, in `docs/audits/`, in
`docs/data-sources/`, and in the store. They are recorded in prose, so
choosing means a person re-reading a dozen documents and holding the result
in their head. That person reaches a different answer on different days, and
nobody can check either answer.

`docs/design/path-to-first-signal.md` is the manual version of this and it
was already stale within three weeks: its item 3 said "obtain a FRED key",
which happened on 2026-09-20, and the document could not notice.

## Decision

A router that assesses declared research lanes against recorded facts and
recommends one. Two modules: `research.router` is the mechanism,
`research.lanes` is the evidence. When a fact changes, the evidence changes
and the recommendation moves on its own.

### There is no score, anywhere

The obvious design gives each lane marks for power, legality, data quality
and cost, multiplies by weights, and sorts. We rejected it. A weighted score
is unfalsifiable — any ordering can be produced by nudging a weight, and no
reviewer can say the result is *wrong*. Worse, it is compensatory: a lane
with an unresolved legal question can outrank a clean one by scoring well
elsewhere. That is the one trade this project must never make.

Instead:

**Gates, which fail closed.** Each gate asks one question with a yes/no
answer and a citation. `UNKNOWN` is a failure, the same rule
`tools/license_gate.py` applies to an unrecognised licence. A lane failing
any declared gate is inadmissible, is not ranked, and cannot buy its way back
by being cheap or powerful. `GateResult` refuses to construct without
evidence, so an uncited verdict cannot enter the system.

**A lexicographic ordering.** Six elements, consulted strictly in turn, each
one only when every earlier one ties exactly. Nothing is weighted against
anything. The property this buys: for any pair of lanes, exactly one element
decided the ordering, and the rationale can name it.

### Admissibility and readiness are different questions

The first version folded the computed power gate into admissibility, which
put "nobody has read MCDR's terms" and "we have not loaded the file yet" in
the same bucket. They call for opposite responses: stop, versus do the
obvious work.

So admissibility is decided by the lane's **declared** gates — legality,
leakage coverage, survivorship, adjustment integrity. Those are about
permission and soundness, where an unchecked answer is dangerous. The
computed power gate decides **readiness**, which is about capability.

### Minimum detectable effect, not assumed power

The usual power calculation needs an assumed effect size, which means
guessing the answer before measuring it. This inverts it: given the
observations actually in the store and their observed dispersion, what is the
smallest effect that would be detectable?

    MDE = (z(1-α/2) + z(power)) × σ / √n

`σ` comes from the store, never a literature value. A lane over data we do
not hold therefore has no σ, no MDE, and an `UNKNOWN` power gate — not a
zero. `daily_return_sigma` returns `None` below sixty observations rather
than a confident-looking estimate built on nothing.

`ResearchLane` refuses to construct a sample without **units**. A threshold
in mean daily return compared against an MDE in cumulative abnormal return is
a silent scale error, and both are plausible-looking small decimals.

### Two ordering judgements, stated rather than buried

**Blocker severity.** Engineering, then a free request, then a purchase, then
nothing obtainable. Work we can do has no external dependency and no latency
we do not control; a free request costs nothing but may never be answered; a
purchase should not precede the free question that decides it; effort on the
unobtainable returns nothing.

**Demonstrated-inadequate ranks below never-measured.** A lane with measured
dispersion and too few observations to see an effect worth acting on has been
shown not to work — its engineering would buy an uninterpretable result. A
lane whose data is not loaded has been shown nothing either way, and its
engineering is exactly what would settle it. This is the difference between
evidence of absence and absence of evidence, and it is the element that
currently decides the live recommendation.

A third, **leverage**, breaks remaining ties: a lane whose completion
addresses another lane's failing gate ranks first. Each `unblocks` entry must
name a real lane and is checkable against that lane's gates.

### The router can decline

With no admissible lane it returns `Unavailable` rather than the least-bad
option, and writes no run. A router that always names something will
eventually name something inadmissible.

### Routing is a selection procedure, and is logged as one

Consulting the router twenty times and studying whichever lane came out on
top is selection on the data. Each decision is appended to the immutable
experiment log as `research.router` with `RunKind.RESEARCH` — following
`domain.RunKind`'s own position that an ambiguous run should inflate the
trial count rather than vanish from it. `trials_for("research.router")` then
answers "how many times have we gone shopping for a lane?", and
`selection_burden` records how many lanes each decision chose between. Both
belong in the trial count of any study that follows (ADR 0028).

### When it cannot discriminate, it says so

Lanes tying on every substantive element are separated only by `lane_id`,
which is arbitrary. The router reports `tied_with` and states in the
rationale that the ordering carries no meaning and a person should choose.

## Consequences

**The router disagreed with the assessment written by hand three weeks
earlier, and was right.** `docs/design/path-to-first-signal.md` §5 ranked the
gold work third. The router ranks it first, because two of the intervening
letters were never sent and the lanes they would unblock remain inadmissible.
It also declined `egx.source_reconciliation` on a measured basis a human
reading had missed: at 241 stored observations with σ = 0.0201, its MDE is
0.0036 against a 0.0010 threshold, so the reconciliation could not detect a
discrepancy of the size that would matter.

**It surfaced a live blocker nobody had connected.**
`fx.official_rate_transactability` — the GDR-spread lane opened on 2026-09-20
— is inadmissible because its local leg is COMI, which carries an uncancelled
1.1000 split artifact at 2025-12-17 inside the stored window. A spread
computed across that date would move for a reason having nothing to do with
the currency. That artifact is one of the fourteen the 2026-08-24 audit found
reconstructable, so the lane is repairable, but not today.

**Thresholds remain judgements.** Three lanes declare an MDE threshold whose
provenance says plainly "declared for routing, not from an ADR". This is the
honest position: the judgement is written where a reader can attack it,
rather than dissolved into a weight where nobody can find it. They should be
revisited when any lane approaches readiness.

**The gate set is fixed by convention, not enforced.** Nothing stops a lane
declaring only gates it passes. The integrity tests check that every gate
cites evidence and every `unblocks` names a real lane, but they cannot check
that a lane declared the gates it *should* have. That is a review
responsibility.

**A stale fact produces a confidently wrong recommendation.** The router is
exactly as current as `research.lanes`. Its failure mode is silent, and the
mitigation is that each verdict carries its citation, so a reader can check
any single claim in seconds.

## Alternatives rejected

**Weighted multi-criteria score.** Unfalsifiable and compensatory — see
above.

**Expected-value ranking.** Would need a probability of success and a payoff
per lane. Both would be invented, and the arithmetic would launder them into
something that looks measured.

**An LLM that reads the docs and recommends.** Non-deterministic, unciteable,
and it would have to be trusted precisely where the project's rule is that
claims carry evidence. The 2026-08-29 survey declined multi-agent LLM
frameworks on related grounds.

**Leaving it as prose.** The status quo. It went stale in three weeks and
nobody noticed until the document was re-read for an unrelated reason.
