"""Pass-through tests verified on series with a planted answer."""

from __future__ import annotations

import calendar
from datetime import date

import numpy as np
import pytest

from macro.distributed_lag import log_changes, pass_through


def month_ends(n: int, start_year: int = 2005) -> list[date]:
    out = []
    y, m = start_year, 1
    for _ in range(n):
        out.append(date(y, m, calendar.monthrange(y, m)[1]))
        m += 1
        if m == 13:
            y, m = y + 1, 1
    return out


def world(true_lags: tuple[float, ...], n: int = 240, seed: int = 1, noise: float = 0.01):
    rng = np.random.default_rng(seed)
    months = month_ends(n)
    x = rng.normal(0, 0.05, n)
    y = rng.normal(0.005, noise, n)
    for k, b in enumerate(true_lags):
        y[k:] += b * x[: n - k]
    return dict(zip(months, x)), dict(zip(months, y))


def test_a_planted_pass_through_is_recovered() -> None:
    x, y = world((0.10, 0.20, 0.10))        # cumulative 0.40 over lags 0..2
    result = pass_through(y, x, lags=6)
    assert result.cumulative == pytest.approx(0.40, abs=0.06)
    assert result.p_one_sided < 0.001


def test_no_relationship_is_not_significant() -> None:
    x, y = world(())
    result = pass_through(y, x, lags=6)
    assert result.p_one_sided > 0.05


def test_the_wrong_sign_is_not_rewarded_by_a_one_sided_test() -> None:
    """A strong negative effect must not pass a test that expected positive."""
    x, y = world((-0.30,))
    assert pass_through(y, x, lags=3, expected_sign=1).p_one_sided > 0.99
    assert pass_through(y, x, lags=3, expected_sign=-1).p_one_sided < 0.001


def test_a_control_absorbs_what_it_explains() -> None:
    """y responds to z only; x is correlated with z. Without the control x
    looks like it matters; with it, it does not."""
    rng = np.random.default_rng(3)
    months = month_ends(240)
    z = rng.normal(0, 0.05, 240)
    x = 0.8 * z + rng.normal(0, 0.02, 240)
    y = 0.5 * z + rng.normal(0, 0.01, 240)
    X, Y, Z = dict(zip(months, x)), dict(zip(months, y)), dict(zip(months, z))
    naive = pass_through(Y, X, lags=0)
    controlled = pass_through(Y, X, lags=0, controls={"z": (Z, 0)})
    assert naive.p_one_sided < 0.001
    assert controlled.p_one_sided > 0.01


def test_missing_months_are_dropped_not_filled() -> None:
    x, y = world((0.2,))
    holes = {d: v for i, (d, v) in enumerate(sorted(x.items())) if i % 10 != 5}
    result = pass_through(y, holes, lags=0)
    assert result.n < len(y)


def test_too_few_months_is_refused() -> None:
    x, y = world((0.2,), n=24)
    with pytest.raises(ValueError, match="complete months"):
        pass_through(y, x, lags=12)


def test_log_changes_refuse_non_positive_levels() -> None:
    m = month_ends(3)
    assert len(log_changes({m[0]: 100.0, m[1]: 110.0, m[2]: 121.0})) == 2
    with pytest.raises(ValueError):
        log_changes({m[0]: 100.0, m[1]: 0.0})


def test_the_sign_is_declared_not_inferred() -> None:
    x, y = world((0.2,))
    with pytest.raises(ValueError):
        pass_through(y, x, lags=0, expected_sign=0)
