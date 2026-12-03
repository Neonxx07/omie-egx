"""The scoreboard's Batch 2 message names what actually blocks it: price history, not the key (tools/omie_scoreboard.py)."""

from __future__ import annotations

import sys
import types
from datetime import date
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))

import omie_scoreboard  # noqa: E402

from trader.scoreboard import Scoreboard  # noqa: E402


def test_batch2_risk_names_the_real_blocker(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    fake_market = [types.SimpleNamespace(dates=list(range(250))) for _ in range(3)]
    monkeypatch.setattr("trader.data.load_market", lambda root: fake_market)
    monkeypatch.setattr("trader.filed_earnings.filed_earnings", lambda root: {})
    monkeypatch.setattr("trader.eye.tbill_auctions", lambda root: {})

    board = Scoreboard("2026-11", date(2026, 11, 14), [])
    omie_scoreboard._data(tmp_path, board)

    assert any(r.startswith("Batch 2 cannot run: price history for 3 stocks, 200 needed.") for r in board.risks)
    assert not any("awaits the key" in r for r in board.risks)
