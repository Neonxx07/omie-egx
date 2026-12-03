"""The engine must recover an abnormal return it was given.

``docs/BRIEF.md`` §9 requires that "the event study reproduces a known
result on fixture data". These build a world whose true abnormal return is
known by construction and check that the engine finds it, finds nothing when
there is nothing, and reports honestly in both cases.
"""

import numpy as np
import pytest

from core.types import Currency, UnitKind
from eventstudy.engine import NoUsableEvents, run_event_study
from eventstudy.events import BetaMethod, EventStudyConfig
from synthetic import BENCHMARK, SyntheticMarket

SHORT = EventStudyConfig(
    estimation_start=-250,
    estimation_end=-31,
    event_start=-10,
    event_end=30,
    beta_method=BetaMethod.DIMSON,
)

# The planted effect lands on a single day (t=0). A window of t-1..t+1
# measures it directly; the 41-day default window legitimately dilutes it,
# which is a property of cumulative tests rather than a defect (pinned by
# test_a_long_window_dilutes_a_single_day_effect below).
NARROW = EventStudyConfig(
    estimation_start=-250,
    estimation_end=-31,
    event_start=-1,
    event_end=1,
    beta_method=BetaMethod.DIMSON,
)


def test_caar_recovers_a_planted_five_percent_abnormal_return(market: SyntheticMarket) -> None:
    """One +5% abnormal return on the event day, 20 securities. The CAAR
    over the window should be close to +5% — the planted effect is the only
    systematic abnormal component."""
    result = run_event_study(market.store(), market.events(), BENCHMARK, market.days[-1], SHORT)

    assert result.n_events == 20
    assert result.caar == pytest.approx(0.05, abs=0.01)


def test_no_planted_effect_yields_a_caar_indistinguishable_from_zero() -> None:
    """The complementary check. An engine that finds an effect in a world
    with none is worse than useless, and this is the case a
    recovers-the-effect test alone would not catch.

    The meaningful assertion is that the interval straddles zero, not that
    the point estimate is tiny: with 1% daily idiosyncratic volatility over
    a 41-day window and 20 events, the CAAR's own standard error is about
    1.6%, so a point estimate of a couple of percent is ordinary noise. An
    arbitrarily tight tolerance here would be testing the seed.
    """
    quiet = SyntheticMarket(planted_effect=0.0, seed=7)

    result = run_event_study(quiet.store(), quiet.events(), BENCHMARK, quiet.days[-1], SHORT)

    assert result.interval.lower < 0.0 < result.interval.upper, (
        "with no effect the bootstrap band must straddle zero"
    )
    assert result.caar == pytest.approx(0.0, abs=0.05), "within ~3 standard errors of zero"


def test_planted_effect_is_detected_by_the_primary_nonparametric_tests(
    market: SyntheticMarket,
) -> None:
    """Measured on a window that matches the effect's shape."""
    result = run_event_study(market.store(), market.events(), BENCHMARK, market.days[-1], NARROW)

    primary = {t.name: t for t in result.primary_tests}
    assert set(primary) == {"corrado_rank", "generalized_sign"}
    assert primary["corrado_rank"].p_value < 0.05
    assert primary["generalized_sign"].p_value < 0.05
    assert result.caar == pytest.approx(0.05, abs=0.01)


def test_absent_effect_is_not_flagged_by_any_test_on_the_narrow_window() -> None:
    quiet = SyntheticMarket(n_securities=60, planted_effect=0.0, seed=3)

    result = run_event_study(quiet.store(), quiet.events(), BENCHMARK, quiet.days[-1], NARROW)

    for test in result.tests:
        assert test.p_value > 0.05, f"{test.name} claimed significance in a world with no effect"


def test_a_long_window_dilutes_a_single_day_effect() -> None:
    """A real property, pinned so it is not mistaken for a defect later.

    The rank statistic averages standardised ranks across the whole event
    window. A one-day effect spread over 41 days is genuinely weaker
    evidence of a sustained abnormal return than the same effect measured
    over three days -- the test is answering the question it was asked.
    """
    market = SyntheticMarket(n_securities=60, seed=3)
    store = market.store()

    narrow = run_event_study(store, market.events(), BENCHMARK, market.days[-1], NARROW)
    wide = run_event_study(store, market.events(), BENCHMARK, market.days[-1], SHORT)

    rank_narrow = next(t for t in narrow.tests if t.name == "corrado_rank")
    rank_wide = next(t for t in wide.tests if t.name == "corrado_rank")

    assert rank_narrow.p_value < rank_wide.p_value
    # The CAAR magnitude survives dilution even though the rank test weakens.
    assert wide.caar == pytest.approx(narrow.caar, abs=0.02)


def test_bootstrap_interval_excludes_zero_when_the_effect_is_real(market: SyntheticMarket) -> None:
    result = run_event_study(market.store(), market.events(), BENCHMARK, market.days[-1], SHORT)

    assert result.interval.lower > 0.0
    assert result.interval.level == 0.95
    assert result.interval.samples == SHORT.bootstrap_samples


def test_bootstrap_interval_is_reproducible(market: SyntheticMarket) -> None:
    """An interval that moves between runs cannot be cited."""
    store = market.store()
    first = run_event_study(store, market.events(), BENCHMARK, market.days[-1], SHORT)
    second = run_event_study(store, market.events(), BENCHMARK, market.days[-1], SHORT)

    assert first.interval.lower == second.interval.lower
    assert first.interval.upper == second.interval.upper


def test_recovered_beta_is_close_to_the_planted_beta(market: SyntheticMarket) -> None:
    """A market model that misestimates beta produces abnormal returns that
    are really just leftover market exposure."""
    result = run_event_study(market.store(), market.events(), BENCHMARK, market.days[-1], SHORT)

    betas = [r.model.beta for r in result.per_event]
    assert float(np.mean(betas)) == pytest.approx(market.beta, abs=0.15)


def test_caar_path_covers_the_whole_event_window(market: SyntheticMarket) -> None:
    result = run_event_study(market.store(), market.events(), BENCHMARK, market.days[-1], SHORT)

    assert set(result.caar_path) == set(range(SHORT.event_start, SHORT.event_end + 1))
    # The jump happens at t=0, so the path should be near zero before it and
    # near the planted effect after.
    assert abs(result.caar_path[-1]) < 0.02
    assert result.caar_path[SHORT.event_end] == pytest.approx(0.05, abs=0.015)


# ---- Evidence contract -------------------------------------------------


def test_caar_evidence_carries_interval_numeraire_and_event_count(market: SyntheticMarket) -> None:
    result = run_event_study(market.store(), market.events(), BENCHMARK, market.days[-1], SHORT)

    caar_evidence = result.evidence[0]
    assert caar_evidence.n_observations == result.n_events
    assert caar_evidence.unit_kind is UnitKind.RETURN
    assert caar_evidence.numeraire is Currency.EGP
    assert caar_evidence.uncertainty.lower < caar_evidence.uncertainty.upper
    assert caar_evidence.provenance


def test_every_evidence_reports_the_event_count(market: SyntheticMarket) -> None:
    """A CAAR from 12 events must be structurally distinguishable from one
    from 400 (docs/BRIEF.md §1) -- on every output, not just the headline."""
    result = run_event_study(market.store(), market.events(), BENCHMARK, market.days[-1], SHORT)

    for evidence in result.evidence:
        assert evidence.n_observations is not None
        assert evidence.n_observations > 0


def test_every_significance_claim_carries_its_trial_count(market: SyntheticMarket) -> None:
    """A p-value without the search behind it is not interpretable. Both
    numbers travel together, and the trial count is read from the log."""
    store = market.store()
    result = run_event_study(store, market.events(), BENCHMARK, market.days[-1], SHORT)

    for evidence in result.evidence:
        trials = evidence.assumptions["trials"]
        assert isinstance(trials, dict)
        assert "effective_trials" in trials
        assert "not caller-supplied" in str(trials["source"])
        assert evidence.n_observations is not None


def test_evidence_records_the_no_forward_fill_and_primary_test_assumptions(
    market: SyntheticMarket,
) -> None:
    result = run_event_study(market.store(), market.events(), BENCHMARK, market.days[-1], SHORT)

    assumptions = result.evidence[0].assumptions
    assert "EXCLUDED, never forward-filled" in str(assumptions["thin_trading"])
    assert "non-parametric" in str(assumptions["primary_inference"])
    assert "not evidence that the event caused" in str(assumptions["not_causal"])


# ---- honest failure ----------------------------------------------------


def test_insufficient_history_excludes_events_rather_than_shortening_the_window() -> None:
    """With only 120 trading days, a t-250 estimation window cannot be
    formed. Silently using a shorter window would mix window lengths across
    events and make the pooled CAAR meaningless."""
    tiny = SyntheticMarket(n_days=120, event_offset=100)

    with pytest.raises(NoUsableEvents) as excinfo:
        run_event_study(tiny.store(), tiny.events(), BENCHMARK, tiny.days[-1], SHORT)

    assert any("estimation window" in e.reason for e in excinfo.value.excluded)


def test_incomplete_event_window_excludes_the_event() -> None:
    """Studying an event whose +30 day window has not finished yet would
    report a truncated CAR beside complete ones."""
    market = SyntheticMarket()
    # asof only a few days after the event: t+30 has not happened.
    asof = market.days[market.days.index(market.event_day) + 5]

    with pytest.raises(NoUsableEvents) as excinfo:
        run_event_study(market.store(), market.events(), BENCHMARK, asof, SHORT)

    assert any("event window" in e.reason for e in excinfo.value.excluded)
