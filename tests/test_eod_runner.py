"""D1 runner: when the forward journal must wait for the price load. Made-up records."""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))

from omie_eod import EXIT, journal_hold  # noqa: E402


def test_the_journal_waits_for_a_failed_or_cut_short_load_only() -> None:
    ok = {"state": "success", "latest_held": "2026-11-17",
          "coverage": [{"session": "2026-11-17", "rows": 224, "total_count": 224, "complete": True}]}
    assert journal_hold(ok) is None
    assert journal_hold({"state": "awaiting_source", "latest_held": "2026-11-17", "coverage": []}) is None
    assert "failed" in str(journal_hold({"state": "failed", "reason": "OSError"}))
    cut = {**ok, "state": "partial",
           "coverage": [{"session": "2026-11-17", "rows": 100, "total_count": 224, "complete": False}]}
    assert "cut short" in str(journal_hold(cut))
    # An older cut-short session does not hold tonight's journal: only the newest matters.
    older = {**ok, "state": "partial", "coverage": [
        {"session": "2026-11-16", "rows": 100, "total_count": 224, "complete": False},
        {"session": "2026-11-17", "rows": 224, "total_count": 224, "complete": True}]}
    assert journal_hold(older) is None


def test_only_partial_and_failed_runs_exit_non_zero() -> None:
    assert {k for k, v in EXIT.items() if v} == {"partial", "failed"}
