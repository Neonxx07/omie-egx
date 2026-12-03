"""The router's contract.

Two kinds of test here, and the distinction matters. Most exercise the
*mechanism* with invented lanes, so they stay true when the project's facts
change. A final group asserts the *integrity* of the declared lanes in
``research.lanes`` — that every gate cites something and every claimed
unblock names a real lane — without asserting any particular verdict, which
is exactly the thing that is supposed to change.
"""

from datetime import date, datetime, timezone

import pytest

from core.domain import Bar, RunKind
from core.research import Unavailable
from core.store import BitemporalStore
from core.types import Currency, EntityRef
from research.lanes import ALL_LANES
from research.router import (
    Blocker,
    BlockerKind,
    GateResult,
    GateStatus,
    LaneAssessment,
    ResearchLane,
    Recommendation,
    assess_lane,
    daily_return_sigma,
    minimum_detectable_effect,
    route,
)

ASOF = date(2026, 9, 20)


def _gate(status: GateStatus, gate: str = "legal_access") -> GateResult:
    return GateResult(gate=gate, status=status, detail="test", evidence="test fixture")


def _lane(lane_id: str, *gates: GateResult, **kwargs: object) -> ResearchLane:
    return ResearchLane(
        lane_id=lane_id,
        question="test?",
        gates=gates or (_gate(GateStatus.PASS),),
        **kwargs,  # type: ignore[arg-type]
    )


@pytest.fixture
def store() -> BitemporalStore:
    return BitemporalStore()


# ------------------------------------------------------------- fail closed


@pytest.mark.parametrize(
    "status,admissible",
    [(GateStatus.PASS, True), (GateStatus.FAIL, False), (GateStatus.UNKNOWN, False)],
)
def test_unknown_fails_closed(store: BitemporalStore, status: GateStatus, admissible: bool) -> None:
    """An unchecked gate is a failure, not a neutral value.

    This is the whole safety property. A router that scored UNKNOWN as
    neutral would route work into a source whose terms nobody has read.
    """
    assessment = assess_lane(_lane("l", _gate(status)), store, ASOF)
    assert assessment.admissible is admissible


def test_inadmissible_lane_is_never_recommended(store: BitemporalStore) -> None:
    """Failing a gate cannot be compensated for elsewhere."""
    bad = _lane("bad", _gate(GateStatus.FAIL))
    outcome = route(store, [bad], asof=ASOF, log=False)
    assert isinstance(outcome, Unavailable)
    assert "bad" in (outcome.blocked_by or "")


def test_route_declines_rather_than_picking_least_bad(store: BitemporalStore) -> None:
    """With nothing admissible the router returns Unavailable.

    A router that always names something will eventually name something
    inadmissible, so "no" must be an available answer.
    """
    lanes = [_lane("a", _gate(GateStatus.FAIL)), _lane("b", _gate(GateStatus.UNKNOWN))]
    outcome = route(store, lanes, asof=ASOF, log=False)
    assert isinstance(outcome, Unavailable)
    assert "legal_access" in (outcome.blocked_by or "")


def test_declining_writes_no_run(store: BitemporalStore) -> None:
    """A declined routing is not a trial — nothing was chosen between."""
    route(store, [_lane("a", _gate(GateStatus.FAIL))], asof=ASOF, log=True)
    assert store.experiment_runs() == []


# ------------------------------------------------------ evidence is required


def test_gate_without_evidence_is_rejected() -> None:
    with pytest.raises(ValueError, match="no evidence"):
        GateResult(gate="g", status=GateStatus.PASS, detail="d", evidence="   ")


def test_lane_without_gates_is_rejected() -> None:
    """A lane nobody has thought about must not be admitted by default."""
    with pytest.raises(ValueError, match="declares no gates"):
        ResearchLane(lane_id="l", question="q?", gates=())


def test_sample_without_units_is_rejected() -> None:
    """Units are mandatory because the failure is silent.

    A threshold in mean daily return compared against an MDE in cumulative
    abnormal return are both plausible-looking small decimals.
    """
    with pytest.raises(ValueError, match="no units"):
        ResearchLane(
            lane_id="l",
            question="q?",
            gates=(_gate(GateStatus.PASS),),
            sample=daily_return_sigma(EntityRef(ticker="X", venue="Y")),
            threshold_provenance="stated",
        )


def test_sample_without_threshold_provenance_is_rejected() -> None:
    with pytest.raises(ValueError, match="no provenance"):
        ResearchLane(
            lane_id="l",
            question="q?",
            gates=(_gate(GateStatus.PASS),),
            sample=daily_return_sigma(EntityRef(ticker="X", venue="Y")),
            mde_units="mean daily log return",
        )


# -------------------------------------------------------------------- power


def test_mde_shrinks_with_more_observations() -> None:
    assert minimum_detectable_effect(0.02, 1000) < minimum_detectable_effect(0.02, 100)


def test_mde_grows_with_dispersion() -> None:
    assert minimum_detectable_effect(0.04, 250) > minimum_detectable_effect(0.02, 250)


def test_mde_rejects_degenerate_inputs() -> None:
    with pytest.raises(ValueError):
        minimum_detectable_effect(0.0, 250)
    with pytest.raises(ValueError):
        minimum_detectable_effect(0.02, 0)


def _seed_bars(store: BitemporalStore, entity: EntityRef, n: int) -> None:
    """Deterministic bars with genuine variation — no randomness, so the
    assertions below are exact rather than probabilistic."""
    bars = []
    for i in range(n):
        close = 100.0 * (1.0 + 0.01 * ((i % 7) - 3))
        bars.append(
            Bar(
                entity=entity,
                effective_date=date.fromordinal(date(2024, 1, 1).toordinal() + i),
                knowledge_date=datetime(2024, 1, 1, tzinfo=timezone.utc),
                open=close,
                high=close,
                low=close,
                close=close,
                volume=1000.0,
                currency=Currency.EGP,
                source="TEST",
                halt_flag=False,
                limit_hit=False,
            )
        )
    store.seed_bars(bars)


def test_absent_data_makes_power_unknown_not_zero(store: BitemporalStore) -> None:
    """A lane over data we do not hold cannot be assessed on power."""
    lane = _lane(
        "l",
        sample=daily_return_sigma(EntityRef(ticker="NONE", venue="X")),
        mde_units="mean daily log return",
        threshold_provenance="test",
        mde_threshold=0.001,
    )
    assessment = assess_lane(lane, store, ASOF)
    power = assessment.power
    assert power is not None and power.sigma is None and power.mde is None
    assert any(g.gate == "statistical_power" and g.status is GateStatus.UNKNOWN
               for g in assessment.gate_results)


def test_power_does_not_decide_admissibility_but_does_decide_readiness(
    store: BitemporalStore,
) -> None:
    """The two questions are separate, and conflating them is the bug this
    test exists to prevent.

    "Nobody has read the licence" and "we have not loaded the file yet" both
    block a lane, but they call for opposite responses: stop, versus do the
    obvious work. Only the first makes a lane inadmissible.
    """
    lane = _lane(
        "l",
        sample=daily_return_sigma(EntityRef(ticker="NONE", venue="X")),
        mde_units="mean daily log return",
        threshold_provenance="test",
        mde_threshold=0.001,
    )
    assessment = assess_lane(lane, store, ASOF)
    assert assessment.admissible is True
    assert assessment.ready is False


def test_insufficient_sample_fails_the_power_gate(store: BitemporalStore) -> None:
    entity = EntityRef(ticker="SHORT", venue="X")
    _seed_bars(store, entity, 200)
    lane = _lane(
        "l",
        sample=daily_return_sigma(entity),
        n_required=500,
        mde_units="mean daily log return",
        threshold_provenance="test",
        mde_threshold=1.0,
    )
    assessment = assess_lane(lane, store, ASOF)
    assert assessment.power is not None and not assessment.power.feasible
    assert assessment.ready is False


def test_sigma_provider_refuses_a_noisy_estimate(store: BitemporalStore) -> None:
    """Below the floor it returns None rather than a confident-looking sigma
    computed from almost nothing."""
    entity = EntityRef(ticker="TINY", venue="X")
    _seed_bars(store, entity, 20)
    assert daily_return_sigma(entity, min_observations=60)(store, ASOF) is None


def test_detectable_lane_is_ready(store: BitemporalStore) -> None:
    entity = EntityRef(ticker="LONG", venue="X")
    _seed_bars(store, entity, 400)
    lane = _lane(
        "l",
        sample=daily_return_sigma(entity),
        n_required=250,
        mde_units="mean daily log return",
        threshold_provenance="test",
        mde_threshold=1.0,  # generous: anything is detectable
    )
    assessment = assess_lane(lane, store, ASOF)
    assert assessment.power is not None and assessment.power.detectable
    assert assessment.ready is True


# ------------------------------------------------------------------ ranking


def _blocked(lane_id: str, kind: BlockerKind, cost: float | None = None,
             unblocks: tuple[str, ...] = ()) -> ResearchLane:
    return ResearchLane(
        lane_id=lane_id,
        question="q?",
        gates=(_gate(GateStatus.PASS),),
        unblocks=unblocks,
        blockers=(
            Blocker(kind=kind, description="d", action="a", evidence="e", cost_usd=cost),
        ),
    )


def test_ready_lane_outranks_every_blocked_lane(store: BitemporalStore) -> None:
    ready = _lane("ready")
    blocked = _blocked("aaa_blocked", BlockerKind.ENGINEERING)
    outcome = route(store, [blocked, ready], asof=ASOF, log=False)
    assert isinstance(outcome, Recommendation)
    assert outcome.chosen.lane.lane_id == "ready"


def test_blocker_severity_orders_blocked_lanes(store: BitemporalStore) -> None:
    """Work we can do ourselves, then a free request, then a purchase, then
    nothing obtainable. Declared once in BlockerKind and argued in ADR 0037."""
    lanes = [
        _blocked("d_unobtainable", BlockerKind.UNOBTAINABLE),
        _blocked("c_purchase", BlockerKind.PURCHASE, cost=199.0),
        _blocked("b_free", BlockerKind.FREE_REQUEST),
        _blocked("a_engineering", BlockerKind.ENGINEERING),
    ]
    outcome = route(store, lanes, asof=ASOF, log=False)
    assert isinstance(outcome, Recommendation)
    assert [a.lane.lane_id for a in outcome.ranked] == [
        "a_engineering",
        "b_free",
        "c_purchase",
        "d_unobtainable",
    ]


def test_severity_beats_cost(store: BitemporalStore) -> None:
    """A free purchase does not outrank engineering work. Cost is consulted
    only within a severity tier, never across one."""
    lanes = [_blocked("z_purchase", BlockerKind.PURCHASE, cost=0.0),
             _blocked("a_eng", BlockerKind.ENGINEERING, cost=10_000.0)]
    outcome = route(store, lanes, asof=ASOF, log=False)
    assert isinstance(outcome, Recommendation)
    assert outcome.chosen.lane.lane_id == "a_eng"


def test_leverage_breaks_a_tie_and_says_so(store: BitemporalStore) -> None:
    """A lane that unblocks others wins, and the rationale names them."""
    plain = _blocked("aaa_plain", BlockerKind.ENGINEERING)
    leveraged = _blocked("zzz_leveraged", BlockerKind.ENGINEERING, unblocks=("aaa_plain",))
    outcome = route(store, [plain, leveraged], asof=ASOF, log=False)
    assert isinstance(outcome, Recommendation)
    assert outcome.chosen.lane.lane_id == "zzz_leveraged"
    assert "leverage" in outcome.rationale
    assert "aaa_plain" in outcome.rationale


def test_genuine_tie_is_declared_not_hidden(store: BitemporalStore) -> None:
    """When nothing substantive separates two lanes the router says so
    rather than implying the alphabetical winner was preferred."""
    outcome = route(
        store,
        [_blocked("aaa", BlockerKind.ENGINEERING), _blocked("bbb", BlockerKind.ENGINEERING)],
        asof=ASOF,
        log=False,
    )
    assert isinstance(outcome, Recommendation)
    assert outcome.tied_with == ("bbb",)
    assert "carries no meaning" in outcome.rationale


def test_ranking_is_deterministic_regardless_of_input_order(store: BitemporalStore) -> None:
    lanes = [
        _blocked("c", BlockerKind.PURCHASE, cost=5.0),
        _blocked("a", BlockerKind.ENGINEERING),
        _blocked("b", BlockerKind.FREE_REQUEST),
    ]
    first = route(store, lanes, asof=ASOF, log=False)
    second = route(store, list(reversed(lanes)), asof=ASOF, log=False)
    assert isinstance(first, Recommendation) and isinstance(second, Recommendation)
    assert [a.lane.lane_id for a in first.ranked] == [a.lane.lane_id for a in second.ranked]
    assert first.rationale == second.rationale


def test_repeated_routing_is_byte_identical(store: BitemporalStore) -> None:
    lanes = [_blocked("a", BlockerKind.ENGINEERING), _blocked("b", BlockerKind.PURCHASE, 199.0)]
    runs = [route(store, lanes, asof=ASOF, log=False) for _ in range(5)]
    summaries = {str(r.summary()) for r in runs if isinstance(r, Recommendation)}
    assert len(summaries) == 1


# ------------------------------------------------------ the selection burden


def test_routing_is_logged_as_a_research_trial(store: BitemporalStore) -> None:
    """Routing selects which hypothesis gets tested, so repeated routing is
    selection on the data. It must show up in the trial count."""
    outcome = route(store, [_lane("a"), _lane("b")], asof=ASOF, log=True)
    assert isinstance(outcome, Recommendation)
    runs = store.experiment_runs()
    assert len(runs) == 1
    assert runs[0].model_id == "research.router"
    assert runs[0].kind is RunKind.RESEARCH
    assert outcome.run_id == runs[0].run_id


def test_selection_burden_counts_admissible_lanes_only(store: BitemporalStore) -> None:
    lanes = [_lane("a"), _lane("b"), _lane("c", _gate(GateStatus.FAIL))]
    outcome = route(store, lanes, asof=ASOF, log=False)
    assert isinstance(outcome, Recommendation)
    assert outcome.selection_burden == 2
    assert [a.lane.lane_id for a in outcome.inadmissible] == ["c"]


def test_every_routing_decision_accumulates(store: BitemporalStore) -> None:
    """Shopping for a lane repeatedly is visible in the log afterwards."""
    for _ in range(3):
        route(store, [_lane("a")], asof=ASOF, log=True)
    assert len([r for r in store.experiment_runs() if r.model_id == "research.router"]) == 3


def test_route_requires_at_least_one_lane(store: BitemporalStore) -> None:
    with pytest.raises(ValueError, match="at least one candidate"):
        route(store, [], asof=ASOF, log=False)


# ------------------------------------------- integrity of the declared lanes


def test_declared_lane_ids_are_unique() -> None:
    ids = [l.lane_id for l in ALL_LANES]
    assert len(ids) == len(set(ids))


def test_every_declared_gate_cites_evidence() -> None:
    for lane in ALL_LANES:
        for gate in lane.gates:
            assert gate.evidence.strip(), f"{lane.lane_id}/{gate.gate}"
            assert gate.detail.strip(), f"{lane.lane_id}/{gate.gate}"


def test_every_unblock_names_a_real_lane() -> None:
    """A dangling unblock claim would silently award leverage for nothing."""
    known = {l.lane_id for l in ALL_LANES}
    for lane in ALL_LANES:
        for target in lane.unblocks:
            assert target in known, f"{lane.lane_id} claims to unblock unknown {target!r}"
            assert target != lane.lane_id, f"{lane.lane_id} claims to unblock itself"


def test_every_blocker_states_an_action() -> None:
    for lane in ALL_LANES:
        for blocker in lane.blockers:
            assert blocker.action.strip(), lane.lane_id
            assert blocker.evidence.strip(), lane.lane_id


def test_declared_lanes_route_without_error(store: BitemporalStore) -> None:
    """The real lanes must always produce an answer or an explicit decline —
    never an exception — against any store, including an empty one."""
    outcome = route(store, ALL_LANES, asof=ASOF, log=False)
    assert isinstance(outcome, (Recommendation, Unavailable))


def test_declared_lanes_are_explainable(store: BitemporalStore) -> None:
    """Whatever the verdict, it must come with a reason and an action."""
    outcome = route(store, ALL_LANES, asof=ASOF, log=False)
    if isinstance(outcome, Recommendation):
        assert outcome.rationale.strip()
        assert outcome.action.strip()
        for assessment in outcome.ranked:
            assert assessment.summary()["gates"]
    else:
        assert outcome.explanation.strip()
