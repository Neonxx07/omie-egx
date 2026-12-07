"""D4: the status rule and the listing-archive page plan. Made-up rows and files."""

from __future__ import annotations

import json
import sys
from datetime import date
from pathlib import Path

import polars as pl
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))

import omie_d4_listing_archive as archive  # noqa: E402
from omie_d4_universe import status  # noqa: E402


def test_status_first_match_wins_and_recent_is_never_gone() -> None:
    today = date(2026, 11, 24)
    rows = pl.DataFrame({
        "traded_recently": [True, False, False, False, False, False, False],
        "listed_now": [True, True, False, False, False, False, False],
        "delist_notice_day": [None, date(2020, 1, 1), date(2019, 8, 27), None, None, None, None],
        "still_listed": [False, False, True, False, False, False, True],
        "last_seen": [date(2026, 11, 20), date(2008, 3, 12), date(2019, 8, 1), date(2026, 9, 30),
                      date(2025, 12, 18), None, date(2020, 9, 16)],
    })
    assert rows.select(status(today))["status"].to_list() == [
        "trading", "listed_not_trading", "delisted_notice", "seen_recently", "gone_no_notice", "gone_no_notice",
        "still_listed"]   # a delisting notice beats a sibling ISIN; a renamed company is not gone


def test_page_plan_asks_page_one_then_the_rest_and_closes_a_finished_year(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(archive, "OUT", tmp_path)
    monkeypatch.setattr(archive, "SECTIONS", (11,))
    monkeypatch.setattr(archive, "FIRST_YEAR", 2025)
    today = date(2026, 11, 24)
    assert archive.todo(today) == [(11, 2026, 1), (11, 2025, 1)]

    folder = tmp_path / "sec11"
    folder.mkdir()
    (folder / "2025_p1.json").write_text(json.dumps({"totalCount": 600, "data": []}))
    (folder / "2026_p1.json").write_text(json.dumps({"totalCount": 10, "data": []}))
    (folder / "2026.asked").write_text(today.isoformat())
    assert archive.todo(today) == [(11, 2025, 2), (11, 2025, 3)]       # 600 rows: three pages of 200 (EGX caps a page at 200)

    for p in (2, 3):
        (folder / f"2025_p{p}.json").write_text("{}")
    archive.mark_done(11, 2025, today)
    archive.mark_done(11, 2026, today)                                 # the open year is never closed
    assert (folder / "2025.done").exists() and not (folder / "2026.done").exists()
    assert archive.todo(today) == []
    assert archive.todo(date(2026, 11, 25)) == [(11, 2026, 1)]         # next day: the open year again


def test_small_sections_take_one_request_a_week(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(archive, "OUT", tmp_path)
    monkeypatch.setattr(archive, "SECTIONS", (12,))
    today = date(2026, 11, 28)
    assert archive.todo(today) == [(12, 0, 1)]
    body = archive.body(12, 0, 1)
    assert body["dateFrom"] == "2010-01-01" and body["secIds"] == [12]
    (tmp_path / "sec12").mkdir()
    (tmp_path / "sec12" / "all.asked").write_text("2026-11-28")
    assert archive.todo(today) == [] and archive.todo(date(2026, 12, 5)) == [(12, 0, 1)]
