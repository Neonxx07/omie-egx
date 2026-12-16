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


def test_the_flag_definitions_are_frozen() -> None:
    """Fixed 2026-12-08, before the first formation (2026-12-31). Changing a flag, a threshold, the
    horizon, the cost or the benchmark changes this hash: that needs a new journal and a new
    registration, never an edit of this one (s23_followups_results_2026-12-07.md)."""
    from omie_s23_forward import RULES_SHA256

    assert RULES_SHA256 == "811b20044ce4d06d12336df370cf47ce6abb9b353bc85017a37db3f1d69676b3"
