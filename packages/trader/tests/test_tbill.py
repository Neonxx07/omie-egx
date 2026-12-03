"""The T-bill benchmark (trader.eye._risk_free): IMF monthly, then 91-day auctions, then the owner's rate."""

from __future__ import annotations

from datetime import date
from pathlib import Path

import pytest

from trader.eye import OwnerSettings, _risk_free


def test_the_auction_in_force_carries_the_benchmark_and_the_deposit_rate_is_only_a_fallback(tmp_path: Path) -> None:
    (tmp_path / "reference").mkdir()
    (tmp_path / "reference" / "tbill_91d.csv").write_text(
        "auction_date,yield_pct,source\n2026-10-27,24.316,test\n2026-11-03,25.000,test\n")
    rf = _risk_free(tmp_path, OwnerSettings(0.20, "deposit"))
    assert rf(date(2026, 11, 2)) == pytest.approx(0.24316) and rf(date(2026, 11, 3)) == pytest.approx(0.25)
    assert rf(date(2026, 12, 20)) == pytest.approx(0.25)
    assert rf(date(2026, 10, 1)) == pytest.approx(0.20), "before any auction held: the owner's rate"
