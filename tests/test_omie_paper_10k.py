"""The owner's EGP 10,000 paper test runs v1's rules on its own ledger (tools/omie_paper.py)."""

from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))

from omie_paper import LEDGER_FILE_10K, RULES_10K, update_10k  # noqa: E402

from trader.paper import LEDGER_FILE, RULES  # noqa: E402


def _sha(rules: dict[str, object]) -> str:
    return hashlib.sha256(json.dumps(rules, sort_keys=True).encode()).hexdigest()


def test_only_the_capital_and_labels_differ_from_v1() -> None:
    changed = {k for k in RULES_10K if RULES.get(k) != RULES_10K[k]}
    assert changed == {"name", "initial_capital_egp", "started", "purpose"}
    assert RULES_10K["initial_capital_egp"] == 10_000.0
    assert _sha(RULES_10K) != _sha(RULES)


def test_its_own_ledger_and_no_data_is_harmless(tmp_path: Path) -> None:
    assert LEDGER_FILE_10K != LEDGER_FILE
    lines = update_10k(tmp_path)
    assert "no market data" in lines[0]
    assert not (tmp_path / LEDGER_FILE).exists() and not (tmp_path / LEDGER_FILE_10K).exists()
