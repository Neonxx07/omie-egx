"""The Eye records bonus issues from EGX's own corporate-action bulletins -- SYNTHETIC items."""

from __future__ import annotations

import sys
from datetime import date, datetime, timezone
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))

from omie_eye import _record_bonus_bulletins  # noqa: E402

from warehouse.corporate_actions import load_documented_actions  # noqa: E402

BULLETIN = ("Name: Example Bank<br />ISIN Code: EGS00000000A\t<br />Dividend: 0.5 Share for each Underlying Share"
            "<br />Ex-Dividend Date: 12/11/2026<br />Distribution Date: 12/11/2026")


def item(summary: str = BULLETIN, section: str = "Corporate Actions"):  # type: ignore[no-untyped-def]
    return SimpleNamespace(section=section, isin="EGS00000000A", summary=summary, source_item_id="1",
                           published_at=datetime(2026, 10, 28, tzinfo=timezone.utc))


def test_a_bonus_bulletin_is_recorded_once_with_its_factor_and_source(tmp_path: Path) -> None:
    ledger = tmp_path / "documented_corporate_actions.csv"
    assert _record_bonus_bulletins([item(), item()], ledger, {"EGS00000000A": "EXMP"}) == [
        "EXMP bonus 0.5 per share, ex-date 2026-11-12 (applied from that session)"]
    (action,) = load_documented_actions(ledger)
    assert action.kind == "split_or_bonus" and action.factor == 1.5 and action.ex_date == date(2026, 11, 12)
    assert "NewsID 1" in action.source_ref
    assert _record_bonus_bulletins([item()], ledger, {}) == [], "a second night adds nothing"


def test_anything_but_a_stated_bonus_bulletin_is_left_alone(tmp_path: Path) -> None:
    ledger = tmp_path / "documented_corporate_actions.csv"
    cash = BULLETIN.replace("0.5 Share for each Underlying Share", "EGP 1.25 per share")
    assert _record_bonus_bulletins([item(cash), item(section="General")], ledger, {}) == []
    assert not ledger.exists()
