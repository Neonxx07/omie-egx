"""Tests for the gold macro-state model (Phase 3b).

These test the model's *machinery*, not its economics. The fixture is a
seeded random walk (ADR 0017), so any fitted coefficient is describing
noise — asserting that, say, real yields carry a negative sign would be
asserting something about the random number generator, not about gold. What
can be tested, and is: that the attribution decomposition reconstructs the
answer exactly, that regime restriction actually restricts, that the
bitemporal discipline holds through the model, that a low-frequency driver
is handled as low-frequency, and that nothing produces a number without an
interval, an n_observations, and a logged run.
"""

import math
from datetime import date, datetime, timedelta

import numpy as np
import pytest

from core.domain import MacroObservation
from core.store import BitemporalStore
from core.types import Currency, UnitKind
from gold.fixtures import load_gold_fixtures
from gold.model import (
    DRIVER_SPECS,
    GoldMacroStateModel,
    InsufficientEvidence,
    newey_west_covariance,
    newey_west_lag,
)
from gold.regime import MacroRegime, classify_regime
from gold.valuation import value_gold

# One asof per fixture macro regime (ADR 0017 windows).
ASOF_2020 = datetime(2020, 4, 30)
ASOF_2022 = datetime(2022, 10, 31)
ASOF_2025 = datetime(2025, 4, 29)
ALL_ASOFS = [ASOF_2020, ASOF_2022, ASOF_2025]

CB_SERIES = "WGC_CENTRAL_BANK_NET_PURCHASES_TONNES"


@pytest.fixture
def store() -> BitemporalStore:
    s = BitemporalStore()
    load_gold_fixtures(s)
    return s


# ---- regime handling ---------------------------------------------------


def test_each_fixture_window_classifies_a_distinct_regime(store: BitemporalStore) -> None:
    """The fixture spans three deliberately different macro periods; if the
    classifier collapsed them the model's regime-dependence premise would be
    untested."""
    regimes = {asof: classify_regime(store, asof).regime for asof in ALL_ASOFS}

    assert regimes[ASOF_2020] is MacroRegime.NEGATIVE_REAL_YIELDS
    assert regimes[ASOF_2022] is MacroRegime.RISING_REAL_YIELDS
    assert regimes[ASOF_2025] is MacroRegime.POSITIVE_STABLE_REAL_YIELDS
    assert len(set(regimes.values())) == 3


def test_estimation_sample_is_regime_restricted_not_pooled(store: BitemporalStore) -> None:
    """n_observations must reflect only the current regime's history. If the
    model pooled everything it would report a larger, falsely reassuring
    sample."""
    model = GoldMacroStateModel()
    total_gold_bars = len(store.bars_asof(model.value(store, ASOF_2025).fair_value.entity, asof=ASOF_2025.date()))

    for asof in ALL_ASOFS:
        result = model.value(store, asof)
        n = result.fair_value.n_observations
        assert n is not None
        assert 0 < n < total_gold_bars, f"{asof:%Y-%m-%d} sample of {n} is not regime-restricted"


def test_regime_label_is_reported_on_every_result(store: BitemporalStore) -> None:
    model = GoldMacroStateModel()
    for asof in ALL_ASOFS:
        result = model.value(store, asof)
        assert result.regime == result.fair_value.assumptions["regime"]


# ---- driver attribution ------------------------------------------------


def test_attribution_decomposition_reconstructs_the_fair_value(store: BitemporalStore) -> None:
    """"Which input moves the answer, and by how much" is only meaningful if
    the parts add back up to the whole.

    The reference point is the model's *reported* sample mean, taken from
    EstimationSample rather than derived from the answer -- deriving it
    would make this tautological and unable to fail.
    """
    model = GoldMacroStateModel()
    for asof in ALL_ASOFS:
        result = model.value(store, asof)
        contributions = sum(a.contribution_log for a in result.attributions)

        reconstructed = math.exp(result.sample.mean_log_price + contributions)
        assert reconstructed == pytest.approx(result.fair_value.value, rel=1e-9), (
            f"{asof:%Y-%m-%d}: attribution does not reconstruct fair value"
        )


def test_each_contribution_is_its_coefficient_times_deviation_from_the_sample_mean(
    store: BitemporalStore,
) -> None:
    """The decomposition's actual definition, checked term by term against
    the reported driver means rather than assumed."""
    result = GoldMacroStateModel().value(store, ASOF_2022)

    for attribution in result.attributions:
        mean = result.sample.driver_means[attribution.driver]
        # usd_index and cpi enter in logs; real_yield enters as a level.
        driver_value = attribution.value
        spec = {s.label: s for s in DRIVER_SPECS}[attribution.driver]
        transformed = math.log(driver_value) if spec.log_transform else driver_value

        expected = attribution.coefficient * (transformed - mean)
        assert attribution.contribution_log == pytest.approx(expected, rel=1e-9)
        assert attribution.contribution_pct == pytest.approx(math.exp(expected) - 1.0, rel=1e-9)


def test_estimation_sample_reports_its_real_span_and_size(store: BitemporalStore) -> None:
    """The sample is regime-restricted and skips days with stale drivers, so
    it is not "the last n bars". The reported span must reflect what was
    actually fitted."""
    result = GoldMacroStateModel().value(store, ASOF_2022)

    assert result.sample.n_observations == result.fair_value.n_observations
    assert result.sample.start <= result.sample.end <= ASOF_2022.date()
    # More calendar days than observations: days were genuinely skipped.
    calendar_days = (result.sample.end - result.sample.start).days + 1
    assert calendar_days > result.sample.n_observations
    assert set(result.sample.driver_means) == {a.driver for a in result.attributions}


def test_every_attribution_reports_its_own_staleness(store: BitemporalStore) -> None:
    """A reader must be able to see that a quarterly driver was last updated
    months ago while a daily one is current."""
    result = GoldMacroStateModel().value(store, ASOF_2022)

    by_driver = {a.driver: a for a in result.attributions}
    assert by_driver["real_yield"].staleness_days <= 10
    # CPI is monthly with a ~6 week publication lag; it is legitimately stale
    # relative to a daily price, and must say so.
    assert by_driver["cpi"].staleness_days > by_driver["real_yield"].staleness_days


# ---- the WGC quarterly / manually-supplied constraint ------------------


def test_quarterly_central_bank_data_is_dropped_when_it_cannot_identify_a_coefficient(
    store: BitemporalStore,
) -> None:
    """WGC data is quarterly, so inside a 3-month regime window it is often
    a single constant value. Regressing on a constant column would produce a
    coefficient that looks like a finding and is an artefact. The model must
    drop it and say that it did."""
    result = GoldMacroStateModel().value(store, ASOF_2022)

    omitted = result.fair_value.assumptions.get("omitted_drivers")
    assert isinstance(omitted, dict)
    assert "central_bank_purchases" in omitted
    assert "central_bank_purchases" not in {a.driver for a in result.attributions}


def test_model_still_values_gold_with_no_central_bank_data_at_all() -> None:
    """WGC data is manually supplied (docs/data-sources/wgc.md) -- nobody may
    have loaded a file. That must degrade the model, not break it."""
    store = BitemporalStore()
    load_gold_fixtures(store)
    without_cb = BitemporalStore()
    # Load everything except the WGC series.
    from gold.fixtures import load_bars, load_macro_observations

    load_bars(without_cb, tickers={"GOLD"})
    load_macro_observations(without_cb)

    result = GoldMacroStateModel().value(without_cb, ASOF_2022)
    assert result.fair_value.value > 0

    omitted = result.fair_value.assumptions.get("omitted_drivers")
    assert isinstance(omitted, dict)
    assert "central_bank_purchases" in omitted


def test_central_bank_driver_is_declared_optional_and_the_others_required() -> None:
    """The optionality is a declared property of the spec, not an accident
    of which fixture happens to be loaded."""
    by_label = {s.label: s for s in DRIVER_SPECS}

    assert by_label["central_bank_purchases"].required is False
    assert by_label["real_yield"].required is True
    # A quarterly series published ~7 weeks in arrears needs a tolerance far
    # wider than a daily one, or it would be rejected as stale every time.
    assert by_label["central_bank_purchases"].max_staleness_days > 180
    assert by_label["real_yield"].max_staleness_days <= 10


def test_missing_dominant_driver_raises_rather_than_guessing() -> None:
    """Real yields are "dominant in most regimes" -- without them there is no
    regime and no model, and a default label would be a fabrication."""
    store = BitemporalStore()
    from gold.fixtures import load_bars

    load_bars(store, tickers={"GOLD"})

    with pytest.raises(ValueError, match="cannot classify a macro regime"):
        GoldMacroStateModel().value(store, ASOF_2022)


# ---- Evidence contract -------------------------------------------------


def test_fair_value_and_divergence_both_carry_interval_and_n_observations(store: BitemporalStore) -> None:
    model = GoldMacroStateModel()
    for asof in ALL_ASOFS:
        result = model.value(store, asof)
        for evidence in result.evidence_bundle():
            assert evidence.n_observations is not None and evidence.n_observations > 0
            assert evidence.uncertainty.lower < evidence.uncertainty.upper
            assert evidence.uncertainty.level == 0.95
            assert evidence.provenance, "every number must trace to a source"


def test_divergence_interval_is_wider_than_the_fair_value_interval(store: BitemporalStore) -> None:
    """Judging an observed price against the model needs a prediction
    interval (estimation error + residual variance); the fair value itself
    only carries estimation error. Conflating them would overstate
    confidence in the divergence."""
    result = GoldMacroStateModel().value(store, ASOF_2022)

    fair = result.fair_value.uncertainty
    fair_width_pct = (fair.upper - fair.lower) / result.fair_value.value
    divergence_width = result.divergence.uncertainty.upper - result.divergence.uncertainty.lower

    assert divergence_width > fair_width_pct


def test_hac_exceeds_ols_standard_errors_under_positive_serial_correlation() -> None:
    """Tested directly on a series with known, controlled autocorrelation
    rather than by rebuilding the model's design matrix -- duplicating model
    internals in a test makes the test fragile and proves less.

    With positively autocorrelated errors, OLS standard errors are
    systematically too narrow. HAC must widen them; that is the entire
    reason it was added.
    """
    rng = np.random.default_rng(20260301)
    n = 200
    # A persistent regressor and AR(1) errors -- the shape daily macro data
    # actually has.
    regressor = np.cumsum(rng.normal(size=n))
    errors = np.zeros(n)
    for t in range(1, n):
        errors[t] = 0.8 * errors[t - 1] + rng.normal()
    y = 1.0 + 0.5 * regressor + errors
    x = np.column_stack([np.ones(n), regressor])

    coefficients, *_ = np.linalg.lstsq(x, y, rcond=None)
    residuals = y - x @ coefficients
    sigma_squared = float(residuals @ residuals) / (n - x.shape[1])

    ols_covariance = sigma_squared * np.linalg.pinv(x.T @ x)
    hac = newey_west_covariance(x, residuals, newey_west_lag(n))

    # Compare the slope coefficient's standard error.
    ols_se = math.sqrt(float(ols_covariance[1, 1]))
    hac_se = math.sqrt(float(hac[1, 1]))
    assert hac_se > ols_se


def test_hac_matches_ols_when_errors_are_independent() -> None:
    """Sanity check in the other direction: with no serial correlation the
    HAC correction should not inflate anything much, or it would just be
    adding noise to every estimate."""
    rng = np.random.default_rng(20260302)
    n = 400
    regressor = rng.normal(size=n)
    y = 1.0 + 0.5 * regressor + rng.normal(size=n)
    x = np.column_stack([np.ones(n), regressor])

    coefficients, *_ = np.linalg.lstsq(x, y, rcond=None)
    residuals = y - x @ coefficients
    sigma_squared = float(residuals @ residuals) / (n - x.shape[1])

    ols_se = math.sqrt(float((sigma_squared * np.linalg.pinv(x.T @ x))[1, 1]))
    hac_se = math.sqrt(float(newey_west_covariance(x, residuals, newey_west_lag(n))[1, 1]))

    assert hac_se == pytest.approx(ols_se, rel=0.25)


def test_model_reports_the_hac_lag_it_used(store: BitemporalStore) -> None:
    result = GoldMacroStateModel().value(store, ASOF_2022)
    n = result.fair_value.n_observations
    assert n is not None
    assert f"{newey_west_lag(n)} lags" in result.fair_value.assumptions["standard_errors"]


def test_newey_west_lag_rule_gives_a_sane_bandwidth() -> None:
    assert newey_west_lag(58) == 3
    assert newey_west_lag(93) == 3
    # Never zero, however small the sample -- a zero-lag HAC is just OLS.
    assert newey_west_lag(5) >= 1


def test_results_carry_the_unit_root_and_interpretability_caveats(store: BitemporalStore) -> None:
    """These limitations must travel with the numbers, not live only in a
    docstring a UI reader will never see."""
    result = GoldMacroStateModel().value(store, ASOF_2022)

    for evidence in result.evidence_bundle():
        assumptions = evidence.assumptions
        assert "NOT structurally interpretable" in assumptions["coefficient_interpretation"]
        assert "LOWER BOUND" in assumptions["interval_caveat"]
        assert "unit-root" in assumptions["known_limitation_unit_root"]
        assert "v0.2" in assumptions["known_limitation_unit_root"]
        assert "Newey-West" in assumptions["standard_errors"]


def test_fair_value_is_monetary_usd_and_divergence_is_dimensionless(store: BitemporalStore) -> None:
    result = GoldMacroStateModel().value(store, ASOF_2022)

    assert result.fair_value.unit_kind is UnitKind.MONETARY
    assert result.fair_value.numeraire is Currency.USD
    assert result.divergence.unit_kind is UnitKind.DIMENSIONLESS
    assert result.divergence.numeraire is None


def test_absence_of_an_egp_figure_is_stated_not_silent(store: BitemporalStore) -> None:
    """docs/BRIEF.md §1 wants returns in both EGP and USD. No CBE FX series
    is wired up in any phase built so far, so an EGP number would be
    invented. The model says so rather than quietly emitting USD only."""
    result = GoldMacroStateModel().value(store, ASOF_2022)

    note = result.fair_value.assumptions["numeraire_note"]
    assert isinstance(note, str) and "CBE" in note


def test_divergence_sign_matches_observed_versus_fair_value(store: BitemporalStore) -> None:
    model = GoldMacroStateModel()
    for asof in ALL_ASOFS:
        result = model.value(store, asof)
        if result.observed_price > result.fair_value.value:
            assert result.divergence.value > 0
        else:
            assert result.divergence.value < 0


def test_model_records_that_it_is_not_a_dcf(store: BitemporalStore) -> None:
    """docs/BRIEF.md §6: "Never force a DCF onto an asset that has no cash
    flows." The assumptions a reader sees should make the modelling choice
    explicit rather than leaving it inferable."""
    result = GoldMacroStateModel().value(store, ASOF_2022)
    assert "not_a_dcf" in result.fair_value.assumptions


# ---- bitemporal discipline through the model ---------------------------


def test_valuation_ignores_observations_published_after_asof(store: BitemporalStore) -> None:
    """The end-to-end leakage test for the model, not just the store: adding
    data published *after* the valuation instant must not move the answer by
    even a floating-point ulp."""
    baseline = GoldMacroStateModel().value(store, ASOF_2022)

    # Plant future-published macro data, including a revision of a period
    # the model already used.
    store.seed_macro_observations(
        [
            MacroObservation(
                series_id="DFII10",
                source="FRED",
                effective_date=date(2022, 10, 3),
                knowledge_date=datetime(2023, 6, 1),
                value=99.0,
                unit="percent",
            ),
            MacroObservation(
                series_id="CPIAUCSL",
                source="FRED",
                effective_date=date(2022, 9, 1),
                knowledge_date=datetime(2023, 6, 1),
                value=999.0,
                unit="index",
            ),
            MacroObservation(
                series_id=CB_SERIES,
                source="WGC",
                effective_date=date(2022, 10, 1),
                knowledge_date=datetime(2023, 6, 1),
                value=5000.0,
                unit="tonnes",
            ),
        ]
    )

    after_planting = GoldMacroStateModel().value(store, ASOF_2022)

    assert after_planting.fair_value.value == baseline.fair_value.value
    assert after_planting.divergence.value == baseline.divergence.value
    assert after_planting.fair_value.n_observations == baseline.fair_value.n_observations
    assert after_planting.regime == baseline.regime


def test_valuation_uses_the_latest_vintage_visible_and_ignores_later_ones(store: BitemporalStore) -> None:
    """Latest-known-at-asof is the correct macro semantics (ADR 0022), so
    this asserts both halves:

    - a revision published *before* asof IS used (it is what the researcher
      would have had), so the answer must move; and
    - a revision published *after* asof is NOT used, so the answer must not
      move at all.

    Asserting only the second half — as an earlier version of this test did
    — would pass even if the model ignored revisions entirely.
    """
    asof = ASOF_2022
    baseline = GoldMacroStateModel().value(store, asof)

    store.seed_macro_observations(
        [
            MacroObservation(
                series_id="DTWEXBGS",
                source="FRED",
                effective_date=date(2022, 9, 1),
                knowledge_date=datetime(2022, 10, 1),
                value=130.0,
                unit="index",
            )
        ]
    )
    with_early_revision = GoldMacroStateModel().value(store, asof)
    assert with_early_revision.fair_value.value != baseline.fair_value.value, (
        "a revision published before asof was public knowledge and must be used"
    )

    store.seed_macro_observations(
        [
            MacroObservation(
                series_id="DTWEXBGS",
                source="FRED",
                effective_date=date(2022, 9, 1),
                knowledge_date=datetime(2023, 1, 1),
                value=200.0,
                unit="index",
            )
        ]
    )
    with_late_revision = GoldMacroStateModel().value(store, asof)
    assert with_late_revision.fair_value.value == with_early_revision.fair_value.value, (
        "a revision published after asof must not be visible"
    )


def test_insufficient_history_raises_instead_of_producing_a_number() -> None:
    """A number with an honest interval is better than no number; a number
    with a meaningless interval is worse than no number."""
    store = BitemporalStore()
    from gold.fixtures import load_bars

    load_bars(store, tickers={"GOLD"})
    store.seed_macro_observations(
        [
            MacroObservation(
                series_id="DFII10",
                source="FRED",
                effective_date=date(2022, 8, 1) + timedelta(days=i),
                knowledge_date=datetime(2022, 8, 2) + timedelta(days=i),
                value=1.0 + 0.01 * i,
                unit="percent",
            )
            for i in range(3)
        ]
    )

    with pytest.raises((InsufficientEvidence, ValueError)):
        GoldMacroStateModel().value(store, datetime(2022, 8, 5))


# ---- the log_run chokepoint --------------------------------------------


def test_value_gold_logs_an_experiment_run_with_the_result(store: BitemporalStore) -> None:
    """docs/BRIEF.md §1: every research run appends to the immutable log."""
    result, run = value_gold(store, ASOF_2022)

    logged = store.experiment_runs()
    assert len(logged) == 1
    assert logged[0].run_id == run.run_id
    assert logged[0].model_id == "gold.macro_state_v0"
    assert logged[0].result["regime"] == result.regime
    assert logged[0].result["fair_value"] == result.fair_value.value
    assert logged[0].result["n_observations"] == result.fair_value.n_observations
    assert logged[0].parameters["asof"] == ASOF_2022.isoformat()


def test_every_valuation_appends_a_separate_run(store: BitemporalStore) -> None:
    """Multiple-testing correction only works if repeated looks are all
    counted -- three valuations must leave three entries, not one."""
    for asof in ALL_ASOFS:
        value_gold(store, asof)

    logged = store.experiment_runs()
    assert len(logged) == 3
    assert len({r.run_id for r in logged}) == 3
    assert {r.result["regime"] for r in logged} == {
        "negative_real_yields",
        "rising_real_yields",
        "positive_stable_real_yields",
    }


def test_logged_run_records_driver_attribution(store: BitemporalStore) -> None:
    result, _ = value_gold(store, ASOF_2022)

    logged = store.experiment_runs()[0]
    assert logged.result["drivers"] == {a.driver: a.contribution_pct for a in result.attributions}


def test_a_failed_valuation_writes_no_run() -> None:
    """The log records computations that produced a result. An exception
    produced none, and logging it would inflate the multiple-testing count
    with non-events."""
    store = BitemporalStore()
    from gold.fixtures import load_bars

    load_bars(store, tickers={"GOLD"})

    with pytest.raises(ValueError):
        value_gold(store, ASOF_2022)

    assert store.experiment_runs() == []
