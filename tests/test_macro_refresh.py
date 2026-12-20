"""Macro refresh appends only new periods and revisions -- SYNTHETIC observations."""

from __future__ import annotations

import sys
from datetime import date, datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))

from omie_macro_refresh import fresh_only  # noqa: E402

from core.domain import MacroObservation  # noqa: E402


def obs(month: int, value: float) -> MacroObservation:
    return MacroObservation(series_id="CPI", source="IMF", effective_date=date(2026, month, 1),
                            knowledge_date=datetime(2026, month, 28), value=value, unit="index")


def test_only_new_periods_and_revised_values_are_appended() -> None:
    held = {("CPI", date(2026, 7, 1), 100.0), ("CPI", date(2026, 8, 1), 101.0)}
    got = fresh_only({"CPI": [obs(7, 100.0), obs(8, 101.5), obs(9, 102.0)]}, held)
    assert [(o.effective_date.month, o.value) for o in got["CPI"]] == [(8, 101.5), (9, 102.0)]
