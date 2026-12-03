"""Range forecasts: where a price is likely to be, not which way it will go.

OMIE has no proven directional edge (``docs/research/atlas/batch1_results_pilot.md``),
so a forecast here claims nothing about direction. It claims a **band**: the
price after *h* sessions lies inside it with probability 80%, and a
**tail probability**: the chance of finishing at least 10% lower. Both are
checkable, and the prediction journal checks them (ADR 0049).

Method, fixed before the live record starts:

* **Scale:** each stock's daily volatility from an exponentially weighted
  average of squared log returns (lambda 0.94). The Batch 1 pilot found
  this calibrated at 80% over 5 sessions and too narrow in the tails.
* **Shape:** not a normal distribution. The standardised outcome
  ``z = log(P[t+h] / P[t]) / (sigma_t * sqrt(h))`` is pooled across every
  covered stock over the **calibration period** (2005-2020), and its empirical
  quantiles give the band and the tail probability. That keeps EGX's fat
  tails and its drift, without fitting anything to 2021 onward.
* **Validation:** :func:`coverage` measures the bands on 2021 onward, which
  the calibration never saw. Then the live journal takes over.

A quarantined session or a mostly untraded window is skipped, as everywhere
else in OMIE. No ESTHMR input (ADR 0048).
"""

from __future__ import annotations

import json
import math
from collections.abc import Sequence, Set
from dataclasses import asdict, dataclass
from datetime import date
from pathlib import Path

import numpy as np

from trader.signals import Array

__all__ = [
    "BAND",
    "FALL",
    "HORIZONS",
    "LAMBDA",
    "Calibration",
    "RangeForecast",
    "calibrate",
    "coverage",
    "ewma_sigma",
    "forecast",
    "load_or_freeze",
]

LAMBDA = 0.94
HORIZONS = (5, 20)
BAND = 0.80                 # the band's claimed coverage
FALL = 0.10                 # the tail: finishing at least 10% lower
MIN_HISTORY = 250           # sessions of returns before a sigma is trusted


def ewma_sigma(close: Array, quarantined: Set[int] = frozenset(), lam: float = LAMBDA) -> Array:
    """Daily volatility known at each session's close (NaN until MIN_HISTORY returns)."""
    out = np.full(len(close), np.nan)
    var, seen = float("nan"), 0
    for t in range(1, len(close)):
        if t in quarantined or not (close[t] > 0 and close[t - 1] > 0):
            out[t] = math.sqrt(var) if seen >= MIN_HISTORY else np.nan
            continue
        r = math.log(close[t] / close[t - 1])
        var = r * r if seen == 0 else lam * var + (1 - lam) * r * r
        seen += 1
        out[t] = math.sqrt(var) if seen >= MIN_HISTORY else np.nan
    return out


def _standardised(dates: Sequence[date], close: Array, quarantined: Set[int], horizon: int,
                  start: date, end: date) -> list[float]:
    sigma = ewma_sigma(close, quarantined)
    out = []
    for t in range(len(close) - horizon):
        if not (start <= dates[t] <= end) or not np.isfinite(sigma[t]) or sigma[t] <= 0:
            continue
        if any(t < q <= t + horizon for q in quarantined):
            continue
        out.append(math.log(close[t + horizon] / close[t]) / (sigma[t] * math.sqrt(horizon)))
    return out[::horizon]                    # non-overlapping, so each outcome counts once


@dataclass(frozen=True)
class Calibration:
    horizon: int
    period: tuple[str, str]
    observations: int
    lower_z: float              # (1 - BAND) / 2 quantile of z
    upper_z: float              # (1 + BAND) / 2 quantile of z
    z_sorted: tuple[float, ...]  # the empirical distribution, for tail probabilities
    fall_base: float            # share of all windows that fell >= FALL: the bar a tail claim must beat

    def fall_probability(self, sigma: float) -> float:
        """P(log return <= log(1 - FALL)) for this stock's sigma, from the empirical z."""
        threshold = math.log(1 - FALL) / (sigma * math.sqrt(self.horizon))
        z = np.asarray(self.z_sorted)
        return float(np.searchsorted(z, threshold, side="right") / len(z))


def calibrate(histories: Sequence[tuple[Sequence[date], Array, Set[int]]], horizon: int,
              start: date = date(2005, 1, 1), end: date = date(2020, 12, 31)) -> Calibration:
    z: list[float] = []
    for dates, close, quarantined in histories:
        z += _standardised(dates, close, quarantined, horizon, start, end)
    arr = np.sort(np.asarray(z))
    if len(arr) < 200:
        raise ValueError(f"too few calibration windows ({len(arr)}) for horizon {horizon}")
    fall_z = []
    for dates, close, quarantined in histories:
        sigma = ewma_sigma(close, quarantined)
        for t in range(0, len(close) - horizon, horizon):
            if start <= dates[t] <= end and np.isfinite(sigma[t]) \
                    and not any(t < q <= t + horizon for q in quarantined):
                fall_z.append(close[t + horizon] / close[t] - 1 <= -FALL)
    return Calibration(
        horizon=horizon, period=(start.isoformat(), end.isoformat()), observations=len(arr),
        lower_z=float(np.quantile(arr, (1 - BAND) / 2)), upper_z=float(np.quantile(arr, (1 + BAND) / 2)),
        z_sorted=tuple(float(x) for x in arr), fall_base=float(np.mean(fall_z)) if fall_z else float("nan"))


@dataclass(frozen=True)
class RangeForecast:
    horizon: int
    data_date: date
    close: float
    sigma: float                # daily, at the data date
    lower: float                # price: the band's floor
    upper: float                # price: the band's ceiling
    fall_probability: float     # P(finishing >= FALL lower)
    fall_base: float


def forecast(dates: Sequence[date], close: Array, quarantined: Set[int], cal: Calibration) -> RangeForecast | None:
    """The forecast from the last session held, or None when sigma is not yet trusted."""
    sigma = ewma_sigma(close, quarantined)
    t = len(close) - 1
    if t < 1 or not np.isfinite(sigma[t]) or sigma[t] <= 0:
        return None
    scale = sigma[t] * math.sqrt(cal.horizon)
    return RangeForecast(
        horizon=cal.horizon, data_date=dates[t], close=float(close[t]), sigma=float(sigma[t]),
        lower=float(close[t] * math.exp(cal.lower_z * scale)), upper=float(close[t] * math.exp(cal.upper_z * scale)),
        fall_probability=cal.fall_probability(float(sigma[t])), fall_base=cal.fall_base)


def coverage(histories: Sequence[tuple[Sequence[date], Array, Set[int]]], cal: Calibration,
             start: date, end: date) -> dict[str, float | int]:
    """Out-of-sample check: band coverage and tail-claim Brier score vs the base rate."""
    inside, briers, brier_base = [], [], []
    for dates, close, quarantined in histories:
        sigma = ewma_sigma(close, quarantined)
        for t in range(0, len(close) - cal.horizon, cal.horizon):
            if not (start <= dates[t] <= end) or not np.isfinite(sigma[t]) or sigma[t] <= 0:
                continue
            if any(t < q <= t + cal.horizon for q in quarantined):
                continue
            scale = sigma[t] * math.sqrt(cal.horizon)
            r = math.log(close[t + cal.horizon] / close[t])
            inside.append(cal.lower_z * scale <= r <= cal.upper_z * scale)
            fell = 1.0 if math.expm1(r) <= -FALL else 0.0
            briers.append((cal.fall_probability(float(sigma[t])) - fell) ** 2)
            brier_base.append((cal.fall_base - fell) ** 2)
    n = len(inside)
    bs, bb = (float(np.mean(briers)), float(np.mean(brier_base))) if n else (float("nan"), float("nan"))
    return {"windows": n, "band_coverage": float(np.mean(inside)) if n else float("nan"),
            "fall_brier": bs, "fall_brier_base": bb, "fall_skill": 1 - bs / bb if n and bb else float("nan")}


def load_or_freeze(path: Path, histories: Sequence[tuple[Sequence[date], Array, Set[int]]]) -> dict[int, Calibration]:
    """The calibration the live record is judged against: computed once, then frozen.

    A calibration that moved with every backfill would let the bands drift
    while their record is being kept. The file is written the first time and
    read ever after; changing it is a deliberate act (delete it), which
    starts a new live record under new families.
    """
    if path.exists():
        raw = json.loads(path.read_text(encoding="utf-8"))
        return {int(h): Calibration(**{**c, "period": tuple(c["period"]), "z_sorted": tuple(c["z_sorted"])})
                for h, c in raw.items()}
    cals = {h: calibrate(histories, h) for h in HORIZONS}
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({str(h): asdict(c) for h, c in cals.items()}), encoding="utf-8")
    return cals
