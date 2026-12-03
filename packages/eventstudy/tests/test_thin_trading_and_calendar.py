"""The rules that make this engine usable on EGX rather than only on a
liquid market: no forward-filling, trading-day arithmetic, and the
thin-trading beta correction.
"""

from datetime import date, datetime, time

import numpy as np
import pytest

from core.domain import Bar
from core.store import BitemporalStore
from core.types import Currency, EntityRef
from eventstudy.beta import InsufficientData, fit_market_model
from eventstudy.engine import run_event_study
from eventstudy.events import BetaMethod, EventStudyConfig, resolve_event_day
from eventstudy.returns import build_returns, trading_grid, window_days
from eventstudy.study import study_events
from synthetic import BENCHMARK, SyntheticMarket, egx_trading_days, make_bar

SECURITY = EntityRef(ticker="THIN", venue="EGX")


# ---- never forward-fill ------------------------------------------------


def test_a_day_the_security_did_not_trade_produces_no_return() -> None:
    """The forbidden behaviour is inventing a flat price. A missing session
    yields an exclusion, not a 0% return."""
    days = egx_trading_days(date(2025, 1, 5), 5)
    grid = days
    bars = [make_bar(SECURITY, days[i], 100.0 + i) for i in (0, 1, 3, 4)]  # day 2 absent

    series = build_returns(bars, grid)

    assert days[2] not in series.returns
    assert series.excluded_days[days[2]] == "no trade"
    # Day 3 traded, but its predecessor did not, so the move spans a gap.
    assert days[3] not in series.returns
    assert "previous session" in series.excluded_days[days[3]]
    assert 0.0 not in series.returns.values(), "a fabricated flat return must never appear"


def test_a_censored_bar_is_excluded_and_labelled() -> None:
    """A halted or limit-locked bar is a censored observation, not a price
    (docs/BRIEF.md §1)."""
    days = egx_trading_days(date(2025, 1, 5), 4)
    bars = [make_bar(SECURITY, days[i], 100.0) for i in range(4)]
    halted = Bar(**{**bars[2].__dict__, "halt_flag": True})
    bars[2] = halted

    series = build_returns(bars, days)

    assert days[2] not in series.returns
    assert "censored" in series.excluded_days[days[2]]


def test_thin_trading_shows_up_as_a_smaller_sample_not_a_confident_estimate() -> None:
    """The honest consequence of refusing to fill: a name that trades ~40% of
    sessions supports far fewer observations, and says so."""
    liquid = SyntheticMarket(seed=4, trade_probability=1.0)
    thin = SyntheticMarket(seed=4, trade_probability=0.4)
    config = EventStudyConfig(event_start=-1, event_end=1, min_estimation_observations=20)

    liquid_result = run_event_study(liquid.store(), liquid.events(), BENCHMARK, liquid.days[-1], config)
    thin_result = run_event_study(thin.store(), thin.events(), BENCHMARK, thin.days[-1], config)

    liquid_n = liquid_result.per_event[0].model.n_observations
    thin_n = thin_result.per_event[0].model.n_observations
    assert thin_n < liquid_n * 0.6, f"thin name kept {thin_n} observations vs {liquid_n}"


def test_the_benchmark_defines_the_trading_grid_including_holidays() -> None:
    """Deriving the grid from observed benchmark bars handles holidays that a
    Sunday-Thursday rule would wrongly treat as sessions -- a real EGX pull
    had 18 such days in one year."""
    days = egx_trading_days(date(2025, 1, 5), 10)
    holiday = days[4]
    bars = [make_bar(BENCHMARK, day, 1000.0) for day in days if day != holiday]

    grid = trading_grid(bars)

    assert holiday not in grid
    assert len(grid) == 9


# ---- trading-day arithmetic -------------------------------------------


def test_windows_are_counted_in_trading_days_not_calendar_days() -> None:
    days = egx_trading_days(date(2025, 1, 5), 20)

    window = window_days(days, days[10], -2, 2)

    assert window == days[8:13]
    # Five trading days here span more than five calendar days.
    assert (window[-1] - window[0]).days > 4


def test_an_event_published_after_the_close_moves_to_the_next_session() -> None:
    """ADR 0013's point, applied to t=0: an announcement at 16:00 cannot be
    traded on until the next session."""
    days = egx_trading_days(date(2025, 1, 5), 10)

    during = resolve_event_day(datetime.combine(days[3], time(11, 0)), days, time(14, 15))
    after = resolve_event_day(datetime.combine(days[3], time(16, 0)), days, time(14, 15))
    at_close = resolve_event_day(datetime.combine(days[3], time(14, 15)), days, time(14, 15))

    assert during == days[3]
    assert after == days[4]
    assert at_close == days[4], "at the close is already too late to trade"


def test_an_event_on_a_non_trading_day_moves_to_the_next_session() -> None:
    days = egx_trading_days(date(2025, 1, 5), 10)
    friday = date(2025, 1, 10)
    assert friday not in days

    resolved = resolve_event_day(datetime.combine(friday, time(11, 0)), days, time(14, 15))

    assert resolved == min(day for day in days if day > friday)


# ---- thin-trading beta corrections ------------------------------------


def test_dimson_beta_exceeds_naive_ols_when_the_response_is_delayed() -> None:
    """The bias Dimson exists to correct: when a stock's response arrives a
    day late, the contemporaneous regression understates its exposure."""
    rng = np.random.default_rng(11)
    market = rng.normal(0.0, 0.01, size=400)
    # Half the response today, half tomorrow -- a classic thin-trading pattern.
    security = np.zeros(400)
    security[1:] = 0.6 * market[1:] + 0.6 * market[:-1]

    ols = fit_market_model(security, market, BetaMethod.OLS)
    dimson = fit_market_model(security, market, BetaMethod.DIMSON, lags=1)

    assert ols.beta == pytest.approx(0.6, abs=0.1)
    assert dimson.beta == pytest.approx(1.2, abs=0.1)
    assert dimson.beta > ols.beta


def test_dimson_reports_its_component_slopes() -> None:
    """A reader should be able to see how much of the beta came from the
    lead and lag terms rather than from the contemporaneous one."""
    rng = np.random.default_rng(12)
    market = rng.normal(0.0, 0.01, size=300)
    security = np.zeros(300)
    security[1:] = 0.5 * market[1:] + 0.5 * market[:-1]

    model = fit_market_model(security, market, BetaMethod.DIMSON, lags=1)

    assert set(model.component_betas) == {"lag1", "contemporaneous", "lead1"}
    assert model.component_betas["lag1"] == pytest.approx(0.5, abs=0.1)


def test_scholes_williams_also_corrects_the_delayed_response() -> None:
    rng = np.random.default_rng(13)
    market = rng.normal(0.0, 0.01, size=400)
    security = np.zeros(400)
    security[1:] = 0.6 * market[1:] + 0.6 * market[:-1]

    ols = fit_market_model(security, market, BetaMethod.OLS)
    sw = fit_market_model(security, market, BetaMethod.SCHOLES_WILLIAMS)

    assert sw.beta > ols.beta
    assert "market_rho1" in sw.component_betas


def test_too_few_observations_raises_rather_than_fitting_noise() -> None:
    rng = np.random.default_rng(14)
    market = rng.normal(0.0, 0.01, size=12)
    security = 1.0 * market

    with pytest.raises(InsufficientData):
        fit_market_model(security, market, BetaMethod.DIMSON, min_observations=30)


# ---- the chokepoint ----------------------------------------------------


def test_study_events_logs_a_run_with_the_event_count(market: SyntheticMarket) -> None:
    store = market.store()
    config = EventStudyConfig(event_start=-1, event_end=1)

    result, run = study_events(store, market.events(), BENCHMARK, market.days[-1], config)

    logged = store.experiment_runs()
    assert len(logged) == 1
    assert logged[0].run_id == run.run_id
    assert logged[0].result["n_events"] == result.n_events
    assert logged[0].result["caar"] == result.caar
    assert set(logged[0].result["tests"]) == {"corrado_rank", "generalized_sign", "parametric_t"}


def test_a_failed_study_writes_no_run() -> None:
    """The log records computations that produced a result. Logging failures
    would inflate the multiple-testing count with non-events."""
    tiny = SyntheticMarket(n_days=120, event_offset=100)
    store = tiny.store()

    with pytest.raises(Exception):
        study_events(store, tiny.events(), BENCHMARK, tiny.days[-1], EventStudyConfig())

    assert store.experiment_runs() == []


def test_excluded_events_are_reported_not_silently_dropped() -> None:
    """An engine that quietly discards events it cannot handle reports a CAAR
    over a self-selected sample."""
    market = SyntheticMarket(n_securities=6)
    store = market.store()
    events = market.events()
    events.append(
        # An entity with no price history at all.
        type(events[0])(
            event_id="GHOST",
            event_type="regular_dividend",
            timestamp=events[0].timestamp,
            scheduled=True,
            entity=EntityRef(ticker="NOSUCH", venue="EGX"),
        )
    )
    config = EventStudyConfig(event_start=-1, event_end=1)

    result = run_event_study(store, events, BENCHMARK, market.days[-1], config)

    assert result.n_events == 6
    assert [e.event_id for e in result.excluded] == ["GHOST"]
    assert result.evidence[0].assumptions["events_excluded"] == 1


def test_a_market_wide_event_is_excluded_with_an_explanation() -> None:
    """Per docs/design/v2-scope.md §3, a market-wide event moves the local
    benchmark, so it cannot be studied against it. The engine says so rather
    than returning a mechanically-zero abnormal return."""
    market = SyntheticMarket(n_securities=4)
    macro = type(market.events()[0])(
        event_id="CBE_MPC",
        event_type="policy_rate_decision",
        timestamp=datetime.combine(market.event_day, time(11, 0)),
        scheduled=True,
        entity=None,
    )
    config = EventStudyConfig(event_start=-1, event_end=1)

    result = run_event_study(
        market.store(), [*market.events(), macro], BENCHMARK, market.days[-1], config
    )

    reason = next(e.reason for e in result.excluded if e.event_id == "CBE_MPC")
    assert "external benchmark" in reason
