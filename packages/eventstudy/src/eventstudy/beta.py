"""Market-model estimation with thin-trading corrections.

``docs/BRIEF.md`` §4 requires Dimson (1979) or Scholes-Williams (1977),
because "naive OLS betas on non-synchronous data are severely biased". The
bias is downward: when a stock trades infrequently, its observed return
responds to market moves with a delay, so the contemporaneous covariance
understates the true systematic exposure.

Both corrections work the same way — recover the delayed response by
looking at neighbouring market returns — and differ in how they combine it.
"""

import math
from dataclasses import dataclass

import numpy as np
import numpy.typing as npt

from eventstudy.events import BetaMethod


@dataclass(frozen=True)
class MarketModel:
    """A fitted normal-return model: ``E[R_i] = alpha + beta * R_m``."""

    alpha: float
    beta: float
    method: BetaMethod
    n_observations: int
    residual_std: float
    component_betas: dict[str, float]
    """The individual slopes before aggregation, so a reader can see how
    much of the beta came from the lead/lag terms rather than from the
    contemporaneous one."""

    def normal_return(self, market_return: float) -> float:
        return self.alpha + self.beta * market_return


class InsufficientData(Exception):
    """Raised rather than returning a model fitted on too little data."""


def _ols(design: npt.NDArray[np.float64], y: npt.NDArray[np.float64]) -> npt.NDArray[np.float64]:
    coefficients, *_ = np.linalg.lstsq(design, y, rcond=None)
    return np.asarray(coefficients, dtype=np.float64)


def _with_intercept(columns: list[npt.NDArray[np.float64]]) -> npt.NDArray[np.float64]:
    return np.column_stack([np.ones(len(columns[0])), *columns])


def fit_market_model(
    security_returns: npt.NDArray[np.float64],
    market_returns: npt.NDArray[np.float64],
    method: BetaMethod,
    lags: int = 1,
    min_observations: int = 30,
) -> MarketModel:
    """Fit the normal-return model over an estimation window.

    ``security_returns[i]`` and ``market_returns[i]`` must be the *same*
    trading day. Lead and lag terms are taken from ``market_returns``, so
    the arrays must be contiguous in trading-day order with no gaps — the
    caller builds them that way by dropping days on both sides together.
    """
    if len(security_returns) != len(market_returns):
        raise ValueError("security and market return arrays must be aligned and equal length")
    if len(security_returns) < min_observations:
        raise InsufficientData(
            f"{len(security_returns)} usable observations, below the minimum of {min_observations}"
        )

    if method is BetaMethod.MEAN_ADJUSTED:
        return _fit_mean_adjusted(security_returns)
    if method is BetaMethod.OLS:
        return _fit_ols(security_returns, market_returns)
    if method is BetaMethod.DIMSON:
        return _fit_dimson(security_returns, market_returns, lags, min_observations)
    return _fit_scholes_williams(security_returns, market_returns, min_observations)


def _residual_std(y: npt.NDArray[np.float64], fitted: npt.NDArray[np.float64], n_parameters: int) -> float:
    residuals = y - fitted
    dof = len(y) - n_parameters
    if dof <= 0:
        raise InsufficientData("no residual degrees of freedom for the market model")
    return math.sqrt(float(residuals @ residuals) / dof)


def _fit_mean_adjusted(security: npt.NDArray[np.float64]) -> MarketModel:
    """The estimation-window mean, with no market term.

    Expressed as a ``MarketModel`` with ``beta = 0`` so the rest of the
    engine needs no special case — ``normal_return(R_m) = alpha`` for any
    market return, which is precisely the point and precisely the hazard:
    whatever the market did during the event window is left inside the
    abnormal return.
    """
    alpha = float(np.mean(security))
    fitted = np.full_like(security, alpha)
    return MarketModel(
        alpha=alpha,
        beta=0.0,
        method=BetaMethod.MEAN_ADJUSTED,
        n_observations=len(security),
        residual_std=_residual_std(security, fitted, 1),
        component_betas={},
    )


def _fit_ols(
    security: npt.NDArray[np.float64], market: npt.NDArray[np.float64]
) -> MarketModel:
    design = _with_intercept([market])
    coefficients = _ols(design, security)
    alpha, beta = float(coefficients[0]), float(coefficients[1])
    return MarketModel(
        alpha=alpha,
        beta=beta,
        method=BetaMethod.OLS,
        n_observations=len(security),
        residual_std=_residual_std(security, design @ coefficients, 2),
        component_betas={"contemporaneous": beta},
    )


def _fit_dimson(
    security: npt.NDArray[np.float64],
    market: npt.NDArray[np.float64],
    lags: int,
    min_observations: int,
) -> MarketModel:
    """Dimson (1979) aggregated coefficients.

    Regress the security on market returns at ``t-lags .. t+lags``
    simultaneously, then **sum** the slopes. The sum is the beta estimate:
    a thinly traded stock's response is spread across the neighbouring
    days, and adding the coefficients recovers the total exposure that the
    contemporaneous term alone misses.

    Rows without a full set of leads and lags are dropped rather than
    zero-padded — padding would inject fabricated market returns into the
    regression.
    """
    usable = len(security) - 2 * lags
    if usable < min_observations:
        raise InsufficientData(
            f"{usable} observations remain after trimming {lags} lead(s) and lag(s) for Dimson, "
            f"below the minimum of {min_observations}"
        )

    target = security[lags : len(security) - lags]
    columns: list[npt.NDArray[np.float64]] = []
    names: list[str] = []
    for offset in range(-lags, lags + 1):
        start = lags + offset
        columns.append(market[start : start + usable])
        names.append(f"lag{-offset}" if offset < 0 else ("contemporaneous" if offset == 0 else f"lead{offset}"))

    design = _with_intercept(columns)
    coefficients = _ols(design, target)

    slopes = [float(c) for c in coefficients[1:]]
    beta = float(sum(slopes))
    # The intercept is recomputed against the aggregated beta so that the
    # normal-return line passes through the estimation-window means. Using
    # the multi-term regression's own intercept alongside a summed slope
    # would be internally inconsistent.
    alpha = float(np.mean(target) - beta * np.mean(market[lags : lags + usable]))

    return MarketModel(
        alpha=alpha,
        beta=beta,
        method=BetaMethod.DIMSON,
        n_observations=usable,
        residual_std=_residual_std(target, design @ coefficients, design.shape[1]),
        component_betas=dict(zip(names, slopes)),
    )


def _fit_scholes_williams(
    security: npt.NDArray[np.float64],
    market: npt.NDArray[np.float64],
    min_observations: int,
) -> MarketModel:
    """Scholes-Williams (1977).

    ``beta = (beta_lag + beta_contemporaneous + beta_lead) / (1 + 2*rho_1)``
    where each component comes from its own univariate regression and
    ``rho_1`` is the market's first-order autocorrelation. The denominator
    corrects for the market return's own serial dependence, which would
    otherwise double-count the neighbouring terms.
    """
    usable = len(security) - 2
    if usable < min_observations:
        raise InsufficientData(
            f"{usable} observations remain after trimming for Scholes-Williams, "
            f"below the minimum of {min_observations}"
        )

    target = security[1 : len(security) - 1]
    lagged = market[0:usable]
    contemporaneous = market[1 : 1 + usable]
    leading = market[2 : 2 + usable]

    components: dict[str, float] = {}
    for name, column in (("lag1", lagged), ("contemporaneous", contemporaneous), ("lead1", leading)):
        coefficients = _ols(_with_intercept([column]), target)
        components[name] = float(coefficients[1])

    rho = _first_order_autocorrelation(contemporaneous)
    denominator = 1.0 + 2.0 * rho
    if abs(denominator) < 1e-8:
        raise InsufficientData(
            "Scholes-Williams denominator (1 + 2*rho) is ~0; the market series is degenerate"
        )
    beta = sum(components.values()) / denominator

    alpha = float(np.mean(target) - beta * np.mean(contemporaneous))
    fitted = alpha + beta * contemporaneous
    components["market_rho1"] = rho

    return MarketModel(
        alpha=alpha,
        beta=beta,
        method=BetaMethod.SCHOLES_WILLIAMS,
        n_observations=usable,
        residual_std=_residual_std(target, fitted, 2),
        component_betas=components,
    )


def _first_order_autocorrelation(series: npt.NDArray[np.float64]) -> float:
    if len(series) < 3:
        return 0.0
    centred = series - float(np.mean(series))
    denominator = float(centred @ centred)
    if denominator < 1e-16:
        return 0.0
    return float(centred[1:] @ centred[:-1]) / denominator
