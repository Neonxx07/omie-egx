"""The v2 paper portfolio starts only after the owner's approval of its exact rules (tools/omie_paper.py)."""

from __future__ import annotations

import json
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))

from omie_paper import approve_v2, v2_state  # noqa: E402

from trader.value_v2 import RULES_V2_SHA256  # noqa: E402


def test_nothing_starts_without_the_owners_approval(tmp_path: Path) -> None:
    go, why = v2_state(tmp_path, today=date(2026, 12, 1))
    assert not go and "awaiting the owner's approval" in why


def test_an_approval_of_other_rules_does_not_start_it(tmp_path: Path) -> None:
    (tmp_path / "reference").mkdir()
    (tmp_path / "reference" / "owner_settings.json").write_text(json.dumps(
        {"paper_v2_approval": {"rules_sha256": "0" * 64, "approved_on": "2026-11-08", "words": "yes"}}))
    assert not v2_state(tmp_path, today=date(2026, 12, 1))[0]


def test_approval_starts_it_on_the_first_run_of_the_next_month_and_is_recorded_once(tmp_path: Path) -> None:
    (tmp_path / "reference").mkdir()
    (tmp_path / "reference" / "owner_settings.json").write_text(json.dumps({"risk_free_annual": 0.2}))
    assert "recorded" in approve_v2("yes, run v2", tmp_path, today=date(2026, 11, 8))
    assert "already recorded" in approve_v2("again", tmp_path, today=date(2026, 11, 9))
    saved = json.loads((tmp_path / "reference" / "owner_settings.json").read_text())
    assert saved["risk_free_annual"] == 0.2 and saved["paper_v2_approval"]["rules_sha256"] == RULES_V2_SHA256
    assert not v2_state(tmp_path, today=date(2026, 11, 30))[0]
    assert v2_state(tmp_path, today=date(2026, 12, 1))[0]
