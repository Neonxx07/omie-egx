from __future__ import annotations

from datetime import date

import polars as pl

from trader.sharia import sharia_line, sharia_status


def _obs() -> pl.DataFrame:
    # made-up ISINs; EGX sends True for members and nothing (null) for the rest
    return pl.DataFrame({
        "isin": ["EGA", "EGA", "EGB", "EGB"],
        "observed_session": [date(2026, 1, 4), date(2026, 7, 5), date(2026, 1, 4), date(2026, 7, 5)],
        "in_shariah": [None, True, True, None],
    })


def test_latest_session_on_or_before_the_day_decides() -> None:
    obs = _obs()
    assert sharia_status(obs, "EGA", date(2026, 3, 1)) == (False, date(2026, 1, 4))
    assert sharia_status(obs, "EGA", date(2026, 8, 1)) == (True, date(2026, 7, 5))
    assert sharia_status(obs, "EGB", date(2026, 8, 1)) == (False, date(2026, 7, 5))


def test_no_listing_means_no_answer_not_a_fail() -> None:
    obs = _obs()
    assert sharia_status(obs, "EGA", date(2025, 12, 31)) == (None, None)
    assert sharia_status(obs, "EGZ", date(2026, 8, 1)) == (None, None)
    assert sharia_line(obs, "EGZ", date(2026, 8, 1)).startswith("Sharia: no answer")


def test_line_names_the_source_and_says_it_is_not_a_ruling() -> None:
    line = sharia_line(_obs(), "EGA", date(2026, 8, 1))
    assert "in EGX's Shariah index" in line and "not a ruling" in line and "2026-07-05" in line
