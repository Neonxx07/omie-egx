"""Market heatmap: the treemap layout and the colour scale. Made-up values."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))

from omie_heatmap import colour, squarify, svg  # noqa: E402


def test_tiles_fill_the_box_in_proportion_and_stay_inside() -> None:
    values = [50.0, 20.0, 15.0, 10.0, 5.0]
    rects = squarify(values, 10, 20, 300, 200)
    assert len(rects) == len(values)
    assert sum(w * h for _, _, w, h in rects) == pytest.approx(300 * 200)
    for v, (x, y, w, h) in zip(values, rects, strict=True):
        assert w * h == pytest.approx(v / 100 * 300 * 200)
        assert x >= 10 - 1e-9 and y >= 20 - 1e-9 and x + w <= 310 + 1e-6 and y + h <= 220 + 1e-6


def test_four_equal_values_in_a_square_make_four_squares() -> None:
    for _, _, w, h in squarify([1.0] * 4, 0, 0, 100, 100):
        assert w == pytest.approx(50) and h == pytest.approx(50)


def test_colour_is_grey_when_flat_and_saturates_at_five_percent() -> None:
    assert colour(0.0) == "rgb(72,76,84)"
    assert colour(0.05) == colour(0.30) == "rgb(48,160,104)"
    assert colour(-0.05) == colour(-0.20) == "rgb(204,52,52)"


def test_svg_escapes_names_and_marks_flagged_prices() -> None:
    item = {"ticker": "A&B", "name_en": "<x>", "sector_en": "Banks", "sector_ar": "بنوك", "close": 10.0,
            "change": 0.01, "market_cap": 1e9, "flags": "close_outside_range"}
    out = svg([item])
    assert "A&amp;B ⚑" in out and "<x>" not in out and "&lt;x&gt;" in out and "+1.0%" in out
