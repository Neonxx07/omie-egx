"""Distributed-lag pass-through tests on monthly series.

Answers "how much of a change in X shows up in Y over the next K months?":
regress Δlog Y on Δlog X at lags 0..K, with optional control series (each at
its own lags), month dummies, and Newey–West standard errors. The reported
statistic is the **cumulative pass-through** Σ b_k and a one-sided test in
the direction the mechanism predicts — the shape of the registry's E-class
edges (``docs/relationship-map/relationships.json``).

Built on statsmodels (BSD-3; doc 03). Pure: takes dict series, returns a
result; storage and registry updates happen in the caller.
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import date

import numpy as np

__all__ = ["PassThrough", "log_changes", "pass_through"]

Series = Mapping[date, float]


def log_changes(levels: Series) -> dict[date, float]:
    """Δlog between consecutive observations. Non-positive levels are refused."""
    days = sorted(levels)
    out: dict[date, float] = {}
    for a, b in zip(days, days[1:]):
        if levels[a] <= 0 or levels[b] <= 0:
            raise ValueError(f"non-positive level between {a} and {b}")
        out[b] = math.log(levels[b] / levels[a])
    return out


@dataclass(frozen=True)
class PassThrough:
    n: int
    first: date
    last: date
    lags: int
    cumulative: float
    std_error: float
    t_stat: float
    p_one_sided: float
    expected_sign: int
    coefficients: tuple[float, ...]
    r_squared: float
    controls: tuple[str, ...] = field(default=())

    def summary(self) -> dict[str, object]:
        return {
            "n": self.n, "sample": f"{self.first}..{self.last}", "lags": self.lags,
            "cumulative": round(self.cumulative, 4), "std_error": round(self.std_error, 4),
            "t": round(self.t_stat, 3), "p_one_sided": round(self.p_one_sided, 5),
            "expected_sign": self.expected_sign,
            "coefficients": [round(c, 4) for c in self.coefficients],
            "r_squared": round(self.r_squared, 3), "controls": list(self.controls),
        }


def _lagged(series: Series, months: list[date], k: int) -> list[float | None]:
    keys = sorted(series)
    index = {d: i for i, d in enumerate(keys)}
    out: list[float | None] = []
    for m in months:
        i = index.get(m)
        out.append(series[keys[i - k]] if i is not None and i - k >= 0 else None)
    return out


def pass_through(
    y: Series,
    x: Series,
    lags: int,
    *,
    controls: Mapping[str, tuple[Series, int]] | None = None,
    expected_sign: int = 1,
    month_dummies: bool = True,
    start: date | None = None,
    end: date | None = None,
    min_obs_per_param: float = 3.0,
) -> PassThrough:
    """Cumulative effect of ``x`` on ``y`` over lags 0..``lags``.

    ``y`` and ``x`` are already-transformed series (usually ``log_changes``)
    keyed by month-end date. Rows where any regressor is missing are dropped,
    never filled.
    """
    import statsmodels.api as sm

    if expected_sign not in (1, -1):
        raise ValueError("expected_sign is +1 or -1, chosen before the test")
    controls = dict(controls or {})
    months = sorted(d for d in y if (start is None or d >= start) and (end is None or d <= end))

    columns: list[list[float | None]] = [_lagged(x, months, k) for k in range(lags + 1)]
    names = [f"x_l{k}" for k in range(lags + 1)]
    for label, (series, k_max) in controls.items():
        for k in range(k_max + 1):
            columns.append(_lagged(series, months, k))
            names.append(f"{label}_l{k}")

    rows, ys, used = [], [], []
    for i, m in enumerate(months):
        values = [col[i] for col in columns]
        if any(v is None for v in values):
            continue
        row = [float(v) for v in values if v is not None]
        if month_dummies:
            row += [1.0 if m.month == mm else 0.0 for mm in range(2, 13)]
        rows.append(row)
        ys.append(y[m])
        used.append(m)
    k_params = len(rows[0]) + 1 if rows else 0
    if len(rows) < max(30, min_obs_per_param * k_params):
        raise ValueError(f"only {len(rows)} complete months for {k_params} parameters")

    design = sm.add_constant(np.array(rows), has_constant="add")
    fit = sm.OLS(np.array(ys), design).fit(cov_type="HAC", cov_kwds={"maxlags": max(1, lags)})
    restriction = np.zeros(design.shape[1])
    restriction[1:lags + 2] = 1.0          # constant is column 0; x lags follow
    test = fit.t_test(restriction)
    cumulative = float(np.asarray(test.effect).ravel()[0])
    se = float(np.asarray(test.sd).ravel()[0])
    t_stat = cumulative / se if se > 0 else float("nan")
    from scipy import stats

    p = float(stats.norm.sf(expected_sign * t_stat))
    return PassThrough(
        n=len(rows), first=used[0], last=used[-1], lags=lags,
        cumulative=cumulative, std_error=se, t_stat=t_stat, p_one_sided=p,
        expected_sign=expected_sign,
        coefficients=tuple(float(c) for c in fit.params[1:lags + 2]),
        r_squared=float(fit.rsquared), controls=tuple(controls),
    )
