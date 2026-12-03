"""Range forecasts: calibrated on one period, checked on another, scored by the journal."""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import numpy as np
import pytest

from trader.data import Series
from trader.forecast import BAND, calibrate, coverage, ewma_sigma, forecast, load_or_freeze
from trader.journal import Journal, forecast_predictions

DAYS = [date(2005, 1, 2) + timedelta(days=i) for i in range(6000)]


def walk(seed: int, vol: float) -> np.ndarray:
    rng = np.random.default_rng(seed)
    return 10 * np.exp(np.cumsum(rng.standard_t(5, len(DAYS)) * vol / np.sqrt(5 / 3)))


def histories() -> list[tuple[list[date], np.ndarray, set[int]]]:
    return [(DAYS, walk(k, 0.01 + 0.005 * k), set()) for k in range(8)]


def test_bands_fitted_on_one_period_cover_about_80_percent_of_another() -> None:
    hist = histories()
    cal = calibrate(hist, 5, end=DAYS[3000])
    oos = coverage(hist, cal, DAYS[3001], DAYS[-1])
    assert abs(oos["band_coverage"] - BAND) < 0.03
    assert cal.lower_z < 0 < cal.upper_z


def test_a_volatile_stock_gets_a_wider_band_and_a_higher_fall_probability() -> None:
    cal = calibrate(histories(), 20)
    calm = forecast(DAYS, walk(1, 0.005), set(), cal)
    wild = forecast(DAYS, walk(1, 0.04), set(), cal)
    assert calm and wild
    assert (wild.upper / wild.lower) > (calm.upper / calm.lower)
    assert wild.fall_probability > calm.fall_probability


def test_sigma_is_withheld_until_enough_history() -> None:
    sigma = ewma_sigma(walk(2, 0.01)[:300])
    assert np.isnan(sigma[:250]).all() and np.isfinite(sigma[260])


def test_the_calibration_is_frozen_after_first_use(tmp_path: Path) -> None:
    path = tmp_path / "cal.json"
    first = load_or_freeze(path, histories())
    again = load_or_freeze(path, histories()[:2])          # different data: the file wins
    assert first[5].lower_z == again[5].lower_z and first[20].z_sorted == again[20].z_sorted


def test_the_journal_scores_a_range_claim_by_whether_the_exit_lands_inside(tmp_path: Path) -> None:
    cal = load_or_freeze(tmp_path / "cal.json", histories())
    close = walk(3, 0.01)[:400].copy()
    s = Series("EGS000000001", "TEST", DAYS[:400], close, np.zeros(400), set())
    preds = [p for p in forecast_predictions([s], cal) if p.family == "range80:h5"]
    assert len(preds) == 1 and preds[0].lower is not None and preds[0].lower < close[-1] < preds[0].upper
    j = Journal(tmp_path / "journal.jsonl", clock=lambda: datetime(2030, 1, 1, tzinfo=timezone.utc))
    assert j.record(preds)
    longer = np.concatenate([close, np.full(10, close[-1])])        # flat afterwards: inside the band
    dates = DAYS[:410]
    j.score(lambda isin, ticker: (dates, longer, set()), lambda d: 0.0)
    outcome = next(iter(j.outcomes().values()))
    assert outcome["hit"] is True and j.verify() == []
