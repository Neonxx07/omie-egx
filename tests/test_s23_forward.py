"""S23 forward journal: when it wakes (tools/omie_s23_forward.py) — dates only, no data."""

from __future__ import annotations

import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))

from omie_s23_forward import due  # noqa: E402


def f(session: str) -> dict[str, object]:
    return {"event": "formation", "session": session}


def done(session: str) -> dict[str, object]:
    return {"event": "outcome", "formation": session}


def test_first_formation_waits_for_the_2026_q4_end() -> None:
    assert not due([], date(2026, 12, 7)) and not due([], date(2026, 12, 31))
    assert due([], date(2027, 1, 3))


def test_outcome_and_next_quarter() -> None:
    assert not due([f("2026-12-31")], date(2027, 2, 1))
    assert due([f("2026-12-31")], date(2027, 4, 6))                       # outcome due and Q1 complete
    assert not due([f("2026-12-31"), done("2026-12-31")], date(2027, 3, 30))
    assert due([f("2026-12-31"), done("2026-12-31")], date(2027, 4, 1))
    assert due([f("2027-09-30"), done("2027-09-30")], date(2028, 1, 2))   # across a year end
