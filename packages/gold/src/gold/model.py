"""The gold macro-state valuation model (docs/BRIEF.md §2, Phase 3).

**Not a DCF.** Gold has no cash flows to discount. It is a positioning and
substitution asset: its price reflects the opportunity cost of holding a
zero-yielding store of value (real yields), the unit it is quoted in (USD),
inflation and liquidity conditions, and official-sector demand
(central-bank purchases). This model estimates the relationship between
those state variables and the gold price *within a macro regime*, then asks
how far the observed price sits from what that relationship implies.

The output is a divergence with driver attribution — never a
recommendation. "Potentially rich/cheap relative to this regime's own
history, and here is which input is driving that" is the strongest claim
this makes.

Regime-dependence is the model's central premise, so the estimation sample
is restricted to observations sharing the current regime label rather than
pooled across all history. That keeps ``n_observations`` small and honest:
a 60-observation regime sample cannot support the same confidence as 400,
and ``Evidence`` is required to say so.

Statistical limitations — read before using any number this produces
--------------------------------------------------------------------

**The driver series are near-unit-root.** Real yields, the USD index, the
CPI level and the gold price are all highly persistent, close to random
walks over samples of this length. Regressing one such level on others is
the textbook setup for a *spurious regression*: the fit can look strong and
the coefficients precise when no stable relationship exists at all.

Three consequences, all of which the model records in
``Evidence.assumptions`` so they travel with every number it emits:

1. **The coefficients are not structurally interpretable.** A fitted
   real-yield coefficient here is not "the effect of real yields on gold".
   It is a within-regime, within-sample correlation between two persistent
   series. It should not be quoted as an elasticity, used for scenario
   analysis, or compared across regimes as if it measured the same thing.
   The attribution decomposition remains arithmetically exact — it says
   which input moved *this model's* answer and by how much — but that is a
   statement about the model, not about gold.

2. **The reported intervals are a lower bound on true uncertainty.**
   Newey-West HAC standard errors correct for serial correlation and
   heteroskedasticity, which is a real improvement over plain OLS here, but
   HAC assumes stationarity that near-unit-root regressors violate. Under a
   genuine unit root the conventional t-distribution is not the right
   reference at all. So: the intervals are wider and more honest than OLS
   would give, and still narrower than the truth.

3. **The right fix is deferred to v0.2, deliberately.** Differencing the
   series, or testing for cointegration and estimating an error-correction
   model, is the correct treatment. It is not being attempted now:
   docs/BRIEF.md §1 scopes v0.1 to five things done fully, and adding a
   cointegration framework would be a sixth. Doing it properly also needs
   materially more history than the current three regime windows provide.
   This is recorded as a known limitation rather than quietly shipped as if
   the levels regression were sound.
"""

import math
from dataclasses import dataclass
from datetime import date, datetime

import numpy as np
import numpy.typing as npt
from scipy import stats

from core.store import BitemporalStore
from core.types import Currency, EntityRef, Evidence, Interval, SourceRef, UnitKind
from core.valuation import DriverAttribution, EstimationSample, ValuationResult
from gold.regime import (
    REAL_YIELD_SERIES,
    RegimeAssessment,
    classify_regime,
    classify_regime_at,
    latest_visible_by_effective_date,
)

GOLD = EntityRef(ticker="GOLD", venue="XAU")

MODEL_ID = "gold.macro_state_v0"

# Minimum regime-sample size before this model will produce a number at all.
# Below roughly 3 observations per estimated coefficient, an OLS fit is
# describing noise; refusing is more useful than a fitted value with an
# interval nobody should trust.
_MIN_OBSERVATIONS_PER_COEFFICIENT = 3

_CONFIDENCE_LEVEL = 0.95


@dataclass(frozen=True)
class DriverSpec:
    """Declares how a driver is read and how stale it may be before the
    model stops believing it.

    Staleness tolerance lives here, on the model, rather than as a field on
    ``MacroObservation``: the store's job is to record what was known and
    when, and different models can reasonably disagree about how old a CPI
    print may be before it stops informing an estimate. See ADR 0021.
    """

    series_id: str
    label: str
    unit: str
    max_staleness_days: int
    log_transform: bool
    required: bool


# Ordered as the brief lists them (§2 Phase 3): real yields first, being
# "dominant in most regimes".
DRIVER_SPECS: tuple[DriverSpec, ...] = (
    DriverSpec(REAL_YIELD_SERIES, "real_yield", "percent", max_staleness_days=10, log_transform=False, required=True),
    DriverSpec("DTWEXBGS", "usd_index", "index", max_staleness_days=10, log_transform=True, required=True),
    # Monthly series published ~6 weeks in arrears, so ~75 days covers a
    # normal publication cycle without silently accepting a missed release.
    DriverSpec("CPIAUCSL", "cpi", "index", max_staleness_days=75, log_transform=True, required=True),
    # Quarterly, manually supplied (docs/data-sources/wgc.md), published ~7
    # weeks after quarter end. Optional by design: the model must work when
    # nobody has loaded a WGC file, and must never treat this as a
    # responsive, high-frequency signal.
    DriverSpec(
        "WGC_CENTRAL_BANK_NET_PURCHASES_TONNES",
        "central_bank_purchases",
        "tonnes",
        max_staleness_days=250,
        log_transform=False,
        required=False,
    ),
)


class InsufficientEvidence(Exception):
    """Raised instead of returning a number the evidence cannot support."""


def newey_west_lag(n_observations: int) -> int:
    """Bartlett-kernel bandwidth by the standard ``4 (n/100)^(2/9)`` rule.

    At the sample sizes this model produces (roughly 60–90) this gives 3–4
    lags, which is the right order for daily macro data: yesterday's real
    yield tells you most of what today's does, so residuals are strongly
    serially correlated and plain OLS standard errors are far too narrow.
    """
    return max(1, int(math.floor(4.0 * (n_observations / 100.0) ** (2.0 / 9.0))))


def newey_west_covariance(
    x: npt.NDArray[np.float64], residuals: npt.NDArray[np.float64], lags: int
) -> npt.NDArray[np.float64]:
    """Heteroskedasticity- and autocorrelation-consistent (HAC) sandwich
    covariance for the OLS coefficients.

    ``(X'X)^-1 S (X'X)^-1`` where ``S`` is the Bartlett-weighted sum of
    autocovariances up to ``lags``.

    Caveat recorded here because it is easy to miss: the estimation sample
    skips days whose drivers were missing or stale, so "lag 1" means the
    next *included* observation, not necessarily the next calendar day. The
    Bartlett weights therefore approximate a slightly irregular series. This
    is one of several reasons the resulting intervals are a lower bound
    rather than an exact statement — see the module docstring.
    """
    n_observations, n_parameters = x.shape
    xtx_inverse = np.linalg.pinv(x.T @ x)

    weighted_x = x * residuals[:, None]
    s = weighted_x.T @ weighted_x  # lag 0
    for lag in range(1, lags + 1):
        if lag >= n_observations:
            break
        weight = 1.0 - lag / (lags + 1.0)
        gamma = weighted_x[lag:].T @ weighted_x[:-lag]
        s = s + weight * (gamma + gamma.T)

    return np.asarray(xtx_inverse @ s @ xtx_inverse, dtype=np.float64)


@dataclass(frozen=True)
class _StepSeries:
    """A driver as a step function over time: its value between one
    observation and the next is the last one published."""

    points: list[tuple[date, float, datetime]]

    def value_at(self, when: date) -> tuple[float, date, datetime] | None:
        """Last value whose reference period is on or before ``when``.

        Forward-filling a *level* series is correct point-in-time behaviour
        and is not the forbidden forward-fill of docs/BRIEF.md §1: the last
        published CPI genuinely is the current known CPI. What the brief
        forbids is fabricating a *price* observation on a day an instrument
        did not trade, which would invent a return that never happened. No
        driver here is a traded price.
        """
        best: tuple[float, date, datetime] | None = None
        for effective, value, knowledge in self.points:
            if effective <= when:
                best = (value, effective, knowledge)
            else:
                break
        return best


class GoldMacroStateModel:
    """Implements ``core.valuation.ValuationModel`` for gold."""

    model_id = MODEL_ID

    def __init__(self, confidence_level: float = _CONFIDENCE_LEVEL) -> None:
        self.confidence_level = confidence_level

    # ---- data assembly -------------------------------------------------

    def _price_history(self, store: BitemporalStore, asof: datetime) -> list[tuple[date, float]]:
        bars = store.bars_asof(GOLD, asof=asof.date())
        # A halted or limit-locked bar is a censored observation, not a
        # price (docs/BRIEF.md §1). Gold's fixture never sets these, but
        # filtering here means the rule holds if a venue-traded gold proxy
        # is ever substituted for the spot series.
        return [(b.effective_date, b.close) for b in bars if not b.halt_flag and not b.limit_hit]

    def _driver_series(self, store: BitemporalStore, asof: datetime) -> dict[str, _StepSeries]:
        return {
            spec.label: _StepSeries(latest_visible_by_effective_date(store, spec.series_id, asof))
            for spec in DRIVER_SPECS
        }

    # ---- the model -----------------------------------------------------

    def value(self, store: BitemporalStore, asof: datetime) -> ValuationResult:
        assessment = classify_regime(store, asof)
        prices = self._price_history(store, asof)
        if not prices:
            raise InsufficientEvidence(f"no gold price history visible as of {asof:%Y-%m-%d}")

        driver_series = self._driver_series(store, asof)
        real_yield_points = latest_visible_by_effective_date(store, REAL_YIELD_SERIES, asof)

        assumptions: dict[str, object] = {
            "regime_rule": "real-yield level and 60-observation trailing change; see gold.regime",
            "estimation_sample": "observations sharing the current regime label, not pooled across regimes",
            "vintage_selection": "latest vintage published on or before asof (not as-first-reported)",
            "not_a_dcf": "gold has no cash flows; this is a macro-state relationship, not a discounting exercise",
        }

        # Assemble the regime-restricted design matrix.
        active_specs: list[DriverSpec] = []
        for spec in DRIVER_SPECS:
            if driver_series[spec.label].points:
                active_specs.append(spec)
            elif spec.required:
                raise InsufficientEvidence(
                    f"required driver {spec.series_id} has no observations visible as of {asof:%Y-%m-%d}"
                )
            else:
                assumptions.setdefault("omitted_drivers", {})
                omitted = assumptions["omitted_drivers"]
                assert isinstance(omitted, dict)
                omitted[spec.label] = "no observations visible; term dropped from the model"

        rows: list[list[float]] = []
        targets: list[float] = []
        sample_dates: list[date] = []
        for observation_date, close in prices:
            if classify_regime_at(real_yield_points, observation_date) is not assessment.regime:
                continue
            row = self._design_row(observation_date, active_specs, driver_series)
            if row is None:
                # A day inside the regime whose drivers were missing or too
                # stale is skipped, not imputed -- which is why the sample is
                # not simply "the last n bars" and why EstimationSample
                # reports its real span.
                continue
            rows.append(row)
            targets.append(math.log(close))
            sample_dates.append(observation_date)

        if not rows:
            raise InsufficientEvidence(
                f"no gold observations fall in regime {assessment.regime.value} as of {asof:%Y-%m-%d}"
            )

        design = np.array(rows, dtype=float)
        y = np.array(targets, dtype=float)

        # Drop drivers with no identifying variation inside this regime
        # window -- a quarterly series often has exactly one value across a
        # three-month sample, and regressing on a constant column produces a
        # meaningless coefficient rather than an informative one.
        keep: list[int] = []
        for index, spec in enumerate(active_specs):
            if float(np.std(design[:, index])) > 1e-9:
                keep.append(index)
            else:
                assumptions.setdefault("omitted_drivers", {})
                omitted = assumptions["omitted_drivers"]
                assert isinstance(omitted, dict)
                omitted[spec.label] = (
                    "constant across the regime sample (too low-frequency to identify a coefficient here); "
                    "term dropped"
                )
        if not keep:
            raise InsufficientEvidence("every driver was constant across the regime sample")

        fitted_specs = [active_specs[i] for i in keep]
        design = design[:, keep]

        n_observations = design.shape[0]
        n_coefficients = design.shape[1] + 1  # + intercept
        if n_observations < _MIN_OBSERVATIONS_PER_COEFFICIENT * n_coefficients:
            raise InsufficientEvidence(
                f"regime {assessment.regime.value} has {n_observations} observations, "
                f"below the {_MIN_OBSERVATIONS_PER_COEFFICIENT * n_coefficients} needed to fit "
                f"{n_coefficients} coefficients"
            )

        return self._fit_and_build(
            store=store,
            asof=asof,
            assessment=assessment,
            prices=prices,
            fitted_specs=fitted_specs,
            driver_series=driver_series,
            design=design,
            y=y,
            sample_dates=sample_dates,
            assumptions=assumptions,
        )

    def _design_row(
        self,
        when: date,
        specs: list[DriverSpec],
        driver_series: dict[str, _StepSeries],
    ) -> list[float] | None:
        """One row of regressors, or ``None`` if any of them is missing or
        staler than its spec allows at that date."""
        row: list[float] = []
        for spec in specs:
            found = driver_series[spec.label].value_at(when)
            if found is None:
                return None
            value, effective, _ = found
            if (when - effective).days > spec.max_staleness_days:
                return None
            row.append(math.log(value) if spec.log_transform else value)
        return row

    def _fit_and_build(
        self,
        store: BitemporalStore,
        asof: datetime,
        assessment: RegimeAssessment,
        prices: list[tuple[date, float]],
        fitted_specs: list[DriverSpec],
        driver_series: dict[str, _StepSeries],
        design: npt.NDArray[np.float64],
        y: npt.NDArray[np.float64],
        sample_dates: list[date],
        assumptions: dict[str, object],
    ) -> ValuationResult:
        n_observations = design.shape[0]
        intercept = np.ones((n_observations, 1))
        x = np.hstack([intercept, design])

        coefficients, *_ = np.linalg.lstsq(x, y, rcond=None)
        residuals = y - x @ coefficients
        degrees_of_freedom = n_observations - x.shape[1]
        if degrees_of_freedom <= 0:
            raise InsufficientEvidence("no residual degrees of freedom; the sample cannot support this many drivers")
        residual_variance = float(residuals @ residuals) / degrees_of_freedom

        # Current state: the driver values in force as of asof.
        latest_date = prices[-1][0]
        current_row: list[float] = []
        attributions_source: list[tuple[DriverSpec, float, date, datetime]] = []
        for spec in fitted_specs:
            found = driver_series[spec.label].value_at(latest_date)
            if found is None:
                raise InsufficientEvidence(f"driver {spec.label} unavailable at {latest_date}")
            raw_value, effective, knowledge = found
            staleness = (latest_date - effective).days
            if staleness > spec.max_staleness_days:
                raise InsufficientEvidence(
                    f"driver {spec.label} is {staleness} days stale at {latest_date}, "
                    f"beyond its {spec.max_staleness_days}-day tolerance"
                )
            current_row.append(math.log(raw_value) if spec.log_transform else raw_value)
            attributions_source.append((spec, raw_value, effective, knowledge))

        x0 = np.array([1.0] + current_row, dtype=float)
        fitted_log = float(x0 @ coefficients)

        # Newey-West HAC covariance rather than the plain OLS
        # sigma^2 (X'X)^-1. Daily macro drivers are strongly serially
        # correlated, so OLS standard errors here are not merely imprecise
        # but systematically too narrow — they would advertise confidence
        # the data does not contain.
        lags = newey_west_lag(n_observations)
        hac_covariance = newey_west_covariance(x, residuals, lags)

        t_multiplier = float(stats.t.ppf(1 - (1 - self.confidence_level) / 2, degrees_of_freedom))
        # Conditional-mean standard error for the fair value itself; the
        # wider prediction standard error for judging an observed price
        # against it. Conflating the two would overstate confidence in the
        # divergence.
        se_mean = math.sqrt(max(float(x0 @ hac_covariance @ x0), 0.0))
        se_prediction = math.sqrt(max(residual_variance + float(x0 @ hac_covariance @ x0), 0.0))

        fair_value = math.exp(fitted_log)
        observed_price = prices[-1][1]
        divergence_log = math.log(observed_price) - fitted_log
        divergence_pct = math.exp(divergence_log) - 1.0

        # Attribution: decompose the fitted value around the regime sample's
        # own average conditions. baseline + sum(contributions) == fitted, so
        # each contribution reads as "what this driver being where it is,
        # rather than at its regime average, does to fair value".
        sample_means = design.mean(axis=0)
        attributions: list[DriverAttribution] = []
        for index, (spec, raw_value, effective, knowledge) in enumerate(attributions_source):
            coefficient = float(coefficients[index + 1])
            contribution_log = coefficient * (current_row[index] - float(sample_means[index]))
            attributions.append(
                DriverAttribution(
                    driver=spec.label,
                    value=raw_value,
                    unit=spec.unit,
                    coefficient=coefficient,
                    contribution_log=contribution_log,
                    contribution_pct=math.exp(contribution_log) - 1.0,
                    observation_date=effective,
                    knowledge_date=knowledge,
                    staleness_days=(latest_date - effective).days,
                )
            )

        assumptions["confidence_level"] = self.confidence_level
        assumptions["standard_errors"] = f"Newey-West HAC, Bartlett kernel, {lags} lags"
        assumptions["coefficient_interpretation"] = (
            "NOT structurally interpretable. These are within-regime correlations between highly "
            "persistent series, not elasticities. Do not quote them as the effect of a driver on gold, "
            "and do not compare them across regimes."
        )
        assumptions["interval_caveat"] = (
            "LOWER BOUND on true uncertainty. HAC assumes a stationarity the near-unit-root drivers "
            "violate; the real interval is wider than the one reported."
        )
        assumptions["known_limitation_unit_root"] = (
            "Driver series (real yields, USD, CPI, gold) are near-unit-root. A levels regression on "
            "persistent series risks being spurious. Differencing / cointegration testing is deferred "
            "to v0.2 and is the correct fix."
        )
        assumptions["regime"] = assessment.regime.value
        assumptions["estimation_sample_start"] = min(sample_dates).isoformat()
        assumptions["estimation_sample_end"] = max(sample_dates).isoformat()
        assumptions["estimation_sample_skipped_days"] = (
            "days inside the regime whose drivers were missing or beyond their staleness tolerance were "
            "excluded, not imputed; the sample is therefore not necessarily contiguous"
        )
        assumptions["real_yield_level"] = round(assessment.real_yield_level, 4)
        assumptions["real_yield_trailing_change"] = round(assessment.real_yield_change, 4)
        assumptions["drivers_fitted"] = [spec.label for spec in fitted_specs]
        assumptions["numeraire_note"] = (
            "USD only. An EGP figure requires a CBE EGP/USD series that is not wired up in any phase built so far "
            "(see ADR 0007); emitting one would mean inventing an FX rate."
        )

        provenance = [
            SourceRef(description=f"gold price bars visible asof {asof:%Y-%m-%d} (fixture or LBMA-sourced)"),
            *[
                SourceRef(description=f"{spec.series_id} observation {eff.isoformat()} published {kn:%Y-%m-%d}")
                for spec, _, eff, kn in attributions_source
            ],
        ]

        fair_value_evidence = Evidence(
            asof=asof.date(),
            entity=GOLD,
            engine="gold_macro_state",
            model_id=self.model_id,
            value=fair_value,
            uncertainty=Interval(
                lower=math.exp(fitted_log - t_multiplier * se_mean),
                upper=math.exp(fitted_log + t_multiplier * se_mean),
                level=self.confidence_level,
            ),
            unit_kind=UnitKind.MONETARY,
            numeraire=Currency.USD,
            provenance=provenance,
            assumptions=dict(assumptions),
            n_observations=n_observations,
        )

        divergence_evidence = Evidence(
            asof=asof.date(),
            entity=GOLD,
            engine="gold_macro_state",
            model_id=self.model_id,
            value=divergence_pct,
            uncertainty=Interval(
                lower=math.exp(divergence_log - t_multiplier * se_prediction) - 1.0,
                upper=math.exp(divergence_log + t_multiplier * se_prediction) - 1.0,
                level=self.confidence_level,
            ),
            unit_kind=UnitKind.DIMENSIONLESS,
            numeraire=None,
            provenance=provenance,
            assumptions={
                **assumptions,
                "interval_basis": "prediction interval (estimation error + residual variance)",
                "interpretation": (
                    "fraction by which the observed price sits above (+) or below (-) what this regime's "
                    "own history implies; an interval spanning zero means the gap is not distinguishable "
                    "from normal variation"
                ),
            },
            n_observations=n_observations,
        )

        sample = EstimationSample(
            n_observations=n_observations,
            start=min(sample_dates),
            end=max(sample_dates),
            mean_log_price=float(y.mean()),
            driver_means={
                spec.label: float(sample_means[index]) for index, spec in enumerate(fitted_specs)
            },
        )

        return ValuationResult(
            fair_value=fair_value_evidence,
            divergence=divergence_evidence,
            observed_price=observed_price,
            regime=assessment.regime.value,
            attributions=attributions,
            sample=sample,
        )
