"""Volume-by-price heatmap: how a session's volume is spread and faded. Made-up sessions."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))

from omie_volume_heatmap import profile  # noqa: E402

EDGES = [1.0, 2.0, 4.0, 8.0]                  # three bins, equal width in log price


def test_volume_is_shared_by_log_overlap_and_none_is_lost() -> None:
    (col,) = profile([4.0], [1.0], [300.0], EDGES)          # spans bins 0 and 1 equally
    assert col == pytest.approx([150.0, 150.0, 0.0])
    (col,) = profile([8.0], [1.0], [300.0], EDGES)
    assert sum(col) == pytest.approx(300.0) and col == pytest.approx([100.0, 100.0, 100.0])


def test_a_one_price_session_lands_in_its_bin() -> None:
    (col,) = profile([5.0], [5.0], [10.0], EDGES)
    assert col == pytest.approx([0.0, 0.0, 10.0])


def test_old_volume_fades_with_the_half_life_and_gaps_add_nothing() -> None:
    cols = profile([2.0, None, 2.0], [1.0, None, 1.0], [100.0, None, 0.0], EDGES, half_life=1)
    assert cols[0][0] == pytest.approx(100.0)
    assert cols[1][0] == pytest.approx(50.0) and cols[2][0] == pytest.approx(25.0)
