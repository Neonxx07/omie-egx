"""Time machine first-hit rule on made-up paths."""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))

from omie_timemachine import first_hit, history  # noqa: E402


def test_first_hit_and_a_day_touching_both_is_the_stop() -> None:
    high = np.array([[1.05, 1.20], [1.12, 1.0], [1.01, 1.02], [1.15, 1.0]])
    low = np.array([[0.99, 0.95], [0.99, 0.80], [0.97, 0.98], [0.85, 1.0]])
    assert first_hit(high, low, 0.90, 1.10).tolist() == [1, 1, 0, -1]


def test_history_buys_each_close_and_scales_the_plan() -> None:
    close = np.array([10.0, 11.0, 12.0, 9.0])
    out, end = history(close, close, close, 1, 0.9, 1.095)
    assert out.tolist() == [1, 0, -1] and np.allclose(end, [0.1, 12 / 11 - 1, -0.25])
