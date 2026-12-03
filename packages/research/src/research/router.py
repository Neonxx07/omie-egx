"""The research router: which lane should be worked next, and why.

This module answers one question — *what should we research next, and why is
that the highest-value admissible path?* — and it answers it the same way
every time, from recorded facts.

**There is no score anywhere in this module, deliberately.** The obvious
design is to give each lane marks for power, legality, data quality and cost,
multiply by weights, and sort. That design is unfalsifiable: any ordering can
be produced by nudging a weight, and nobody can say the result is wrong. It
would also let a lane with an unresolved legal question outrank a clean one
by scoring well elsewhere, which is precisely the trade this project must
never make.

So the router is built from two mechanisms, neither of which involves a
weight:

**1. Gates, which fail closed.** Each gate asks one question with a yes/no
answer backed by a citation. ``UNKNOWN`` is a failure, not a neutral value —
the same rule ``tools/license_gate.py`` applies to an unrecognised licence. A
lane with any failing gate is inadmissible and is not ranked at all. It
cannot buy its way back with power or cheapness.

**2. A lexicographic ordering over admissible lanes.** Ready lanes precede
blocked ones. Ready lanes are ordered by detection headroom, which is
computed from observed data. Blocked lanes are ordered by what is blocking
them, using a severity order stated once in ADR 0037 and nowhere else: work
we can do ourselves, then a free request, then a purchase, then nothing
obtainable. Ties break on ``lane_id`` so the output is byte-identical across
runs.

The consequence worth stating: **the router can decline.** If no lane is
admissible it returns ``Unavailable`` rather than the least-bad option. A
router that always names something is a router that will eventually name
something inadmissible.

**Routing is itself a selection procedure.** Consulting this module twenty
times and studying whichever lane came out on top is selection on the data,
and it inflates the significance of whatever is found there. Each routing
decision is therefore logged to the immutable experiment log as a research
run, and every recommendation carries the ``selection_burden`` it imposes —
the number of admissible lanes it chose between. That number belongs in the
trial count of any study that follows (ADR 0028).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from enum import Enum
from typing import Callable, Sequence

import numpy as np
from scipy import stats

from core.domain import RunKind
from core.research import Unavailable, UnavailableReason
from core.runlog import run_computation
from core.store import BitemporalStore
from core.types import EntityRef

# --------------------------------------------------------------------- gates


class GateStatus(Enum):
    """A gate's verdict. Three values, and the third is a failure.

    ``UNKNOWN`` exists so that "nobody has checked" is representable and is
    *not* quietly treated as permission. MCDR's terms are the live example:
    they have never been examined, and a router that scored that as neutral
    would happily route work into a source whose licence nobody has read.
    """

    PASS = "pass"
    FAIL = "fail"
    UNKNOWN = "unknown"

    @property
    def admits(self) -> bool:
        """Only ``PASS`` admits. ``UNKNOWN`` fails closed."""
        return self is GateStatus.PASS


@dataclass(frozen=True)
class GateResult:
    """One gate's verdict, with the citation that justifies it.

    ``evidence`` is required and must name a checkable source — an ADR, an
    audit document, or a computation over the store. A gate whose evidence is
    an assertion is a weight wearing a disguise.
    """

    gate: str
    status: GateStatus
    detail: str
    evidence: str

    def __post_init__(self) -> None:
        if not self.evidence.strip():
            raise ValueError(
                f"gate {self.gate!r} has no evidence. Every gate verdict must "
                "cite an ADR, an audit, or a computation; an uncited verdict "
                "is an opinion."
            )

    def summary(self) -> dict[str, object]:
        return {
            "gate": self.gate,
            "status": self.status.value,
            "detail": self.detail,
            "evidence": self.evidence,
        }


class BlockerKind(Enum):
    """What stands between a lane and a result, and who can move it.

    The order of these members **is** the router's priority order for blocked
    lanes, and it is the only ordering judgement in the module. It is stated
    here, argued in ADR 0037, and used nowhere else.

    The reasoning: work we can do ourselves has no external dependency and no
    latency we do not control. A free request costs nothing but has unbounded
    latency and may be refused. A purchase has known cost but should not be
    made before the free question that decides it is answered. Nothing
    obtainable is last because effort spent there returns nothing.
    """

    ENGINEERING = ("engineering", 0)
    FREE_REQUEST = ("free_request", 1)
    PURCHASE = ("purchase", 2)
    UNOBTAINABLE = ("unobtainable", 3)

    def __init__(self, label: str, severity: int) -> None:
        self.label = label
        self.severity = severity


@dataclass(frozen=True)
class Blocker:
    """A specific, actionable thing standing in a lane's way.

    ``action`` must be a concrete next step a person can take this week, not
    a restatement of the problem. "Obtain more data" is not an action; "email
    support@eodhd.com asking how far back EGX30.INDX daily history goes" is.
    """

    kind: BlockerKind
    description: str
    action: str
    evidence: str
    cost_usd: float | None = None

    def summary(self) -> dict[str, object]:
        return {
            "kind": self.kind.label,
            "description": self.description,
            "action": self.action,
            "evidence": self.evidence,
            "cost_usd": self.cost_usd,
        }


# --------------------------------------------------------------------- power


@dataclass(frozen=True)
class PowerAssessment:
    """What size of effect this lane could detect with the data actually held.

    This is the one quantitative input to the ranking, and it is computed
    rather than assumed. The usual approach — pick an effect size, compute
    power — requires guessing the answer before measuring it. This inverts
    it: given the observations in the store and their observed dispersion,
    what is the **smallest effect that would be detectable**?

        MDE = (z(1-α/2) + z(power)) × σ / √n

    ``sigma`` comes from the store, never from a literature value, so a lane
    over data we do not hold has no ``sigma`` and therefore no MDE. That is a
    ``UNKNOWN`` gate, not a zero.

    ``mde_threshold`` is the effect size below which a result would not be
    worth acting on. It is a judgement, so it is declared per lane with its
    own provenance rather than hidden inside this calculation.
    """

    n_available: int
    n_required: int
    sigma: float | None
    mde: float | None
    mde_threshold: float
    threshold_provenance: str
    units: str
    alpha: float
    target_power: float

    @property
    def feasible(self) -> bool:
        """Enough observations to run the method at all."""
        return self.n_available >= self.n_required

    @property
    def detectable(self) -> bool:
        """Feasible *and* able to see an effect worth acting on."""
        return self.feasible and self.mde is not None and self.mde <= self.mde_threshold

    @property
    def headroom(self) -> float:
        """How far inside the detection threshold this lane sits.

        ``threshold / MDE``. Above 1.0 the lane can detect effects smaller
        than the one that matters; at 0.5 it would need an effect twice the
        interesting size before it saw anything. Used only to order lanes
        that have already passed every gate.
        """
        if self.mde is None or self.mde <= 0.0:
            return 0.0
        return self.mde_threshold / self.mde

    def summary(self) -> dict[str, object]:
        return {
            "n_available": self.n_available,
            "n_required": self.n_required,
            "sigma": self.sigma,
            "mde": self.mde,
            "mde_threshold": self.mde_threshold,
            "threshold_provenance": self.threshold_provenance,
            "units": self.units,
            "alpha": self.alpha,
            "target_power": self.target_power,
            "feasible": self.feasible,
            "detectable": self.detectable,
            "headroom": round(self.headroom, 4) if self.mde else None,
        }


def minimum_detectable_effect(
    sigma: float, n: int, alpha: float = 0.05, power: float = 0.80
) -> float:
    """Smallest effect detectable at ``n`` observations, two-sided.

    Standard normal approximation. Exact enough for routing, which chooses
    between lanes rather than reporting a result.
    """
    if sigma <= 0.0:
        raise ValueError(f"sigma must be positive, got {sigma!r}")
    if n <= 0:
        raise ValueError(f"n must be positive, got {n!r}")
    z_alpha = float(stats.norm.ppf(1.0 - alpha / 2.0))
    z_power = float(stats.norm.ppf(power))
    return (z_alpha + z_power) * sigma / float(np.sqrt(n))


#: Reads the store and returns ``(n_observations, sigma)`` for a lane, or
#: ``None`` when the data is not held. ``None`` becomes an ``UNKNOWN`` gate
#: and so fails closed — a lane cannot be ranked on data that is absent.
SampleProvider = Callable[[BitemporalStore, date], "tuple[int, float] | None"]


def daily_return_sigma(entity: EntityRef, min_observations: int = 60) -> SampleProvider:
    """A ``SampleProvider`` over one entity's stored daily returns.

    Returns ``None`` below ``min_observations`` rather than a noisy estimate:
    a σ from twenty bars would produce a confident-looking MDE built on
    nothing, which is worse than admitting the lane cannot be assessed.
    """

    def provide(store: BitemporalStore, asof: date) -> tuple[int, float] | None:
        bars = store.bars_asof(entity, asof=asof)
        if len(bars) < min_observations + 1:
            return None
        closes = np.array([b.close for b in bars], dtype=np.float64)
        if np.any(closes <= 0.0):
            return None
        returns = np.diff(np.log(closes))
        if returns.size < min_observations:
            return None
        sigma = float(np.std(returns, ddof=1))
        if not np.isfinite(sigma) or sigma <= 0.0:
            return None
        return int(returns.size), sigma

    return provide


# ---------------------------------------------------------------------- lane


@dataclass(frozen=True)
class ResearchLane:
    """A candidate line of inquiry, declared by its requirements.

    A lane declares what it needs and what is known about it. It does not
    declare how good it is — that is the router's to determine, and a lane
    that could assert its own priority would defeat the point.
    """

    lane_id: str
    question: str
    gates: tuple[GateResult, ...]
    blockers: tuple[Blocker, ...] = ()

    unblocks: tuple[str, ...] = ()
    """Other lanes whose failing gates this lane's completion would address.

    A structural claim, not a preference: completing ``egx.source_reconciliation``
    yields the independent prices that make a corporate-action artifact
    reconstructable, which is literally the gate
    ``fx.official_rate_transactability`` fails on. Each entry must name a real
    lane, and the claim is checkable by reading that lane's gates.

    Used only to break ties between lanes the router cannot otherwise
    separate. It ranks leverage above terminal output, which is a judgement —
    argued in ADR 0037 and stated in the rationale whenever it decides
    anything, so it can be overridden by a person who wants a result sooner.
    """

    n_required: int = 1
    mde_threshold: float = 0.0
    threshold_provenance: str = ""
    mde_units: str = ""
    sample: SampleProvider | None = None

    def __post_init__(self) -> None:
        if not self.gates:
            raise ValueError(
                f"lane {self.lane_id!r} declares no gates. A lane with nothing "
                "to check is a lane nobody has thought about, and it would be "
                "admitted by default."
            )
        if self.sample is not None and not self.mde_units.strip():
            raise ValueError(
                f"lane {self.lane_id!r} declares a sample with no units for its MDE "
                "threshold. A threshold in mean daily return compared against an "
                "MDE in cumulative abnormal return is a silent scale error, and "
                "both are plausible-looking small decimals."
            )
        if self.sample is not None and not self.threshold_provenance.strip():
            raise ValueError(
                f"lane {self.lane_id!r} sets an MDE threshold with no provenance. "
                "The threshold is a judgement about what effect matters; it must "
                "say whose judgement and on what basis."
            )


@dataclass(frozen=True)
class LaneAssessment:
    """One lane, assessed. Everything the recommendation rests on."""

    lane: ResearchLane
    gate_results: tuple[GateResult, ...]
    power: PowerAssessment | None
    admissible: bool
    ready: bool

    @property
    def failing_gates(self) -> tuple[GateResult, ...]:
        return tuple(g for g in self.gate_results if not g.status.admits)

    @property
    def next_blocker(self) -> Blocker | None:
        """The blocker to move first — lowest severity, then stable by text."""
        if not self.lane.blockers:
            return None
        return min(self.lane.blockers, key=lambda b: (b.kind.severity, b.description))

    def summary(self) -> dict[str, object]:
        return {
            "lane_id": self.lane.lane_id,
            "question": self.lane.question,
            "admissible": self.admissible,
            "ready": self.ready,
            "gates": [g.summary() for g in self.gate_results],
            "failing_gates": [g.gate for g in self.failing_gates],
            "power": self.power.summary() if self.power else None,
            "blockers": [b.summary() for b in self.lane.blockers],
            "next_blocker": self.next_blocker.summary() if self.next_blocker else None,
        }


# ------------------------------------------------------------------ assessing

POWER_GATE = "statistical_power"


def assess_lane(
    lane: ResearchLane,
    store: BitemporalStore,
    asof: date,
    alpha: float = 0.05,
    target_power: float = 0.80,
) -> LaneAssessment:
    """Run every gate, compute power if the lane declares a sample, decide.

    The power gate is synthesised here rather than declared by the lane, so a
    lane cannot exempt itself from it.
    """
    power: PowerAssessment | None = None
    gates = list(lane.gates)

    if lane.sample is not None:
        observed = lane.sample(store, asof)
        if observed is None:
            power = PowerAssessment(
                n_available=0,
                n_required=lane.n_required,
                sigma=None,
                mde=None,
                mde_threshold=lane.mde_threshold,
                threshold_provenance=lane.threshold_provenance,
                units=lane.mde_units,
                alpha=alpha,
                target_power=target_power,
            )
            gates.append(
                GateResult(
                    gate=POWER_GATE,
                    status=GateStatus.UNKNOWN,
                    detail=(
                        "the data this lane would run on is not in the store, so "
                        "no dispersion can be measured and no detectable effect "
                        "size can be computed"
                    ),
                    evidence=f"computed: {lane.lane_id} sample provider returned no observations at asof {asof.isoformat()}",
                )
            )
        else:
            n_available, sigma = observed
            mde = (
                minimum_detectable_effect(sigma, n_available, alpha, target_power)
                if n_available >= lane.n_required
                else None
            )
            power = PowerAssessment(
                n_available=n_available,
                n_required=lane.n_required,
                sigma=sigma,
                mde=mde,
                mde_threshold=lane.mde_threshold,
                threshold_provenance=lane.threshold_provenance,
                units=lane.mde_units,
                alpha=alpha,
                target_power=target_power,
            )
            if not power.feasible:
                detail = (
                    f"holds {n_available} observations; the method needs "
                    f"{lane.n_required}. Short by {lane.n_required - n_available}"
                )
                status = GateStatus.FAIL
            elif not power.detectable:
                assert mde is not None
                detail = (
                    f"at {n_available} observations the smallest detectable effect is "
                    f"{mde:.4f}, larger than the {lane.mde_threshold:.4f} that would "
                    "be worth acting on"
                )
                status = GateStatus.FAIL
            else:
                assert mde is not None
                detail = (
                    f"{n_available} observations detect effects down to {mde:.4f}, "
                    f"inside the {lane.mde_threshold:.4f} threshold"
                )
                status = GateStatus.PASS
            gates.append(
                GateResult(
                    gate=POWER_GATE,
                    status=status,
                    detail=detail,
                    evidence=(
                        f"computed from {n_available} stored observations, "
                        f"sigma={sigma:.6f}, alpha={alpha}, power={target_power}; "
                        f"threshold provenance: {lane.threshold_provenance}"
                    ),
                )
            )

    results = tuple(gates)

    # Admissibility is decided by the lane's *declared* gates only. Those ask
    # whether we are permitted and whether the evidence would be sound —
    # legality, leakage, survivorship, adjustment integrity. An unchecked
    # answer there is dangerous, so it fails closed.
    #
    # The computed power gate asks a different question: whether we *can*
    # see anything yet. Absent data makes a lane unrunnable, not impermissible,
    # and it has a concrete remedy. Folding it into admissibility would put
    # "nobody has read MCDR's terms" and "we have not loaded the file yet" in
    # the same bucket, and they call for opposite responses.
    admissible = all(g.status.admits for g in lane.gates)
    power_ok = power is None or power.detectable
    return LaneAssessment(
        lane=lane,
        gate_results=results,
        power=power,
        admissible=admissible,
        ready=admissible and power_ok and not lane.blockers,
    )


def _power_penalty(assessment: LaneAssessment) -> int:
    """How much positive evidence there is that a lane cannot deliver.

    The three cases are genuinely different and the middle one is easy to get
    backwards. A lane with *measured* dispersion and too few observations to
    see an effect worth acting on has been shown not to work — doing its
    engineering buys a result nobody can interpret. A lane whose data is not
    loaded has been shown nothing either way, and its engineering is exactly
    what would settle it.

    So demonstrated-inadequate ranks below unmeasured. That is not optimism:
    it is the difference between evidence of absence and absence of evidence,
    and the router should not spend effort where the former already holds.
    """
    power = assessment.power
    if power is None or power.detectable:
        return 0
    if power.sigma is None:
        return 1  # never measured — the engineering would settle it
    return 2  # measured, and it cannot see what matters


def _rank_key(assessment: LaneAssessment) -> tuple[int, int, float, float, int, str]:
    """Deterministic lexicographic ordering. Lower sorts first.

    The elements, in the order they are consulted:

    1. **Tier** — ready lanes first, then blocked lanes by the severity of
       their easiest blocker: work we can do, a free request, a purchase,
       nothing obtainable.
    2. **Power penalty** — a lane demonstrated unable to detect what matters
       ranks below one that has simply never been measured.
    3. **Detection headroom** — how far inside its threshold it sits.
    4. **Cost** — consulted only within a severity tier, never across one, so
       a free purchase never outranks engineering work.
    5. **Leverage** — how many other lanes' failing gates this one's
       completion would address.
    6. **lane_id** — an arbitrary, stable tiebreak. When it decides, the
       router says so rather than implying a preference.

    No element is weighted against another. A later one is consulted only
    when every earlier one ties exactly, which is what makes any pairwise
    ordering explainable: exactly one element decided it.
    """
    tier = 0 if assessment.ready else 1 + (
        assessment.next_blocker.kind.severity
        if assessment.next_blocker
        else BlockerKind.UNOBTAINABLE.severity
    )
    headroom = assessment.power.headroom if assessment.power else 0.0
    cost = sum(b.cost_usd or 0.0 for b in assessment.lane.blockers)
    return (
        tier,
        _power_penalty(assessment),
        -headroom,
        cost,
        -len(assessment.lane.unblocks),
        assessment.lane.lane_id,
    )


# ----------------------------------------------------------- recommendation


@dataclass(frozen=True)
class Recommendation:
    """What to do next, why, and what the choice costs statistically."""

    chosen: LaneAssessment
    ranked: tuple[LaneAssessment, ...]
    inadmissible: tuple[LaneAssessment, ...]
    selection_burden: int
    asof: date
    rationale: str
    tied_with: tuple[str, ...] = ()
    """Lanes the router could not distinguish from the chosen one. Non-empty
    means the recommendation is one of several equally defensible answers."""

    run_id: str = ""

    @property
    def action(self) -> str:
        """The single concrete next step."""
        blocker = self.chosen.next_blocker
        if blocker is not None:
            return blocker.action
        if self.chosen.ready:
            return f"Run {self.chosen.lane.lane_id}: {self.chosen.lane.question}"
        # Admissible, unblocked, and still not ready: the power gate is the
        # only thing left that can have stopped it. Saying so beats inviting
        # a run that would produce an uninterpretable result.
        power = self.chosen.power
        detail = power.summary() if power else {}
        return (
            f"Do not run {self.chosen.lane.lane_id} yet — it declares no blocker but "
            f"fails its power gate: {detail}"
        )

    def summary(self) -> dict[str, object]:
        return {
            "asof": self.asof.isoformat(),
            "chosen_lane": self.chosen.lane.lane_id,
            "action": self.action,
            "rationale": self.rationale,
            "selection_burden": self.selection_burden,
            "tied_with": list(self.tied_with),
            "ranked": [a.lane.lane_id for a in self.ranked],
            "inadmissible": [a.lane.lane_id for a in self.inadmissible],
            "assessments": [a.summary() for a in self.ranked],
        }


def _substantive_key(assessment: LaneAssessment) -> tuple[int, int, float, float, int]:
    """The rank key without its ``lane_id`` tiebreak.

    Two lanes sharing this are genuinely indistinguishable to the router: the
    alphabetical tiebreak that separates them carries no meaning, and saying
    so is more useful than pretending to a preference.
    """
    return _rank_key(assessment)[:5]


def _rationale(chosen: LaneAssessment, ranked: Sequence[LaneAssessment]) -> str:
    """Why this lane, stated so a reader can disagree with it specifically."""
    if chosen.ready:
        head = (
            f"{chosen.lane.lane_id} passes every gate and has no blocker, so it can "
            "be run now"
        )
        if chosen.power and chosen.power.mde is not None:
            head += (
                f". It detects effects down to {chosen.power.mde:.4f} against a "
                f"{chosen.power.mde_threshold:.4f} threshold, on "
                f"{chosen.power.n_available} stored observations"
            )
    else:
        blocker = chosen.next_blocker
        assert blocker is not None
        head = (
            f"No lane is ready to run. {chosen.lane.lane_id} is admissible and its "
            f"easiest blocker is {blocker.kind.label} — {blocker.description}"
        )
    if chosen.lane.unblocks:
        rivals = [
            a
            for a in ranked
            if a.lane.lane_id != chosen.lane.lane_id
            and _rank_key(a)[:4] == _rank_key(chosen)[:4]
        ]
        if rivals:
            head += (
                f". It was tied with {', '.join(a.lane.lane_id for a in rivals)} and won "
                f"on leverage: completing it addresses a failing gate in "
                f"{', '.join(chosen.lane.unblocks)}. That ranks unblocking other work "
                "above producing a result sooner, which is a judgement (ADR 0037) and "
                "can be overridden"
            )
    outranked_on_power = [
        a.lane.lane_id
        for a in ranked
        if a.lane.lane_id != chosen.lane.lane_id
        and _rank_key(a)[0] == _rank_key(chosen)[0]
        and _power_penalty(a) > _power_penalty(chosen)
        and _power_penalty(a) == 2
    ]
    if outranked_on_power:
        head += (
            f". It ranks above {', '.join(outranked_on_power)}, which "
            + ("have" if len(outranked_on_power) > 1 else "has")
            + " measured dispersion showing "
            + ("they cannot" if len(outranked_on_power) > 1 else "it cannot")
            + " detect an effect worth acting on at the observations held — so the "
            "same engineering there would buy an uninterpretable result"
        )
    tied = [
        a.lane.lane_id
        for a in ranked
        if a.lane.lane_id != chosen.lane.lane_id
        and _substantive_key(a) == _substantive_key(chosen)
    ]
    others = [a for a in ranked if a.lane.lane_id != chosen.lane.lane_id]
    if others:
        head += f". Ranked above {len(others)} other admissible lane" + (
            "s" if len(others) != 1 else ""
        )
    if tied:
        head += (
            f". NOTE: {', '.join(tied)} tie" + ("s" if len(tied) == 1 else "")
            + " with it on every substantive criterion — the ordering between them is "
            "alphabetical and carries no meaning. A person should choose"
        )
    return head + "."


def route(
    store: BitemporalStore,
    lanes: Sequence[ResearchLane],
    asof: date,
    alpha: float = 0.05,
    target_power: float = 0.80,
    log: bool = True,
) -> Recommendation | Unavailable:
    """Assess every lane and recommend one, or decline.

    Returns ``Unavailable`` when no lane is admissible. That is the fail-closed
    case and it is a real answer: it says the honest next move is to fix an
    admissibility problem, not to research anything.

    The decision is appended to the immutable experiment log as a **research**
    run. Routing is not a hypothesis test, but it selects which hypothesis
    gets tested, and ``domain.RunKind`` already records the project's position
    that an ambiguous run should inflate the trial count rather than vanish
    from it. ``trials_for("research.router")`` then answers "how many times
    have we gone shopping for a lane?", which is exactly the number a reader
    needs to discount a result found this way.
    """
    if not lanes:
        raise ValueError("route() requires at least one candidate lane")

    assessed = [assess_lane(l, store, asof, alpha, target_power) for l in lanes]
    admissible = sorted(
        (a for a in assessed if a.admissible), key=_rank_key
    )
    inadmissible = tuple(
        sorted((a for a in assessed if not a.admissible), key=lambda a: a.lane.lane_id)
    )

    if not admissible:
        return Unavailable(
            reason=UnavailableReason.DATA_UNAVAILABLE,
            explanation=(
                f"None of the {len(assessed)} candidate research lanes is admissible "
                "as of "
                f"{asof.isoformat()}. Every one fails at least one gate, and a gate "
                "that has not been checked counts as a failure. No research should "
                "begin until one of them is cleared."
            ),
            blocked_by="; ".join(
                f"{a.lane.lane_id}: " + ", ".join(g.gate for g in a.failing_gates)
                for a in inadmissible
            ),
        )

    chosen = admissible[0]
    tied = tuple(
        a.lane.lane_id
        for a in admissible
        if a.lane.lane_id != chosen.lane.lane_id
        and _substantive_key(a) == _substantive_key(chosen)
    )
    recommendation = Recommendation(
        chosen=chosen,
        ranked=tuple(admissible),
        inadmissible=inadmissible,
        selection_burden=len(admissible),
        asof=asof,
        rationale=_rationale(chosen, admissible),
        tied_with=tied,
    )

    if not log:
        return recommendation

    _, run = run_computation(
        store,
        model_id="research.router",
        parameters={
            "asof": asof.isoformat(),
            "alpha": alpha,
            "target_power": target_power,
            "lanes_considered": [l.lane_id for l in lanes],
        },
        compute=lambda: recommendation,
        summarise=lambda r: r.summary(),
    )
    assert run.kind is RunKind.RESEARCH
    return Recommendation(
        chosen=recommendation.chosen,
        ranked=recommendation.ranked,
        inadmissible=recommendation.inadmissible,
        selection_burden=recommendation.selection_burden,
        asof=recommendation.asof,
        rationale=recommendation.rationale,
        tied_with=recommendation.tied_with,
        run_id=run.run_id,
    )
