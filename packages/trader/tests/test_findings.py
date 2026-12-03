"""The findings table (trader.findings): validation, upsert and point-in-time reads."""

from __future__ import annotations

import math
from datetime import date, datetime
from pathlib import Path
from typing import Any

import polars as pl
import pytest

from trader.findings import Finding, finding_id, read_findings, validate, write_findings


def make_finding(**overrides: Any) -> Finding:
    base: dict[str, Any] = {
        "isin": "EGS60121C018",
        "ticker": "COMI",
        "agent": "fundamentals",
        "kind": "fundamental",
        "check": "negative_equity",
        "claim": "Total equity was negative at the end of 2025.",
        "figures": {"total_equity": -1.0},
        "period_to": date(2025, 12, 31),
        "known_at": date(2026, 4, 10),
        "source": "silver/mubasher_statements",
        "source_sha256": "abc",
        "evidence_tier": "direct",
    }
    base.update(overrides)
    return Finding(**base)


def test_validate_rejects_a_bad_finding() -> None:
    with pytest.raises(ValueError):
        validate(make_finding(kind="rumour"))
    with pytest.raises(ValueError):
        validate(make_finding(evidence_tier="maybe"))
    with pytest.raises(ValueError):
        validate(make_finding(claim="   "))
    with pytest.raises(ValueError):
        validate(make_finding(known_at=date(2025, 12, 30)))
    with pytest.raises(ValueError):
        validate(make_finding(figures={"total_equity": math.nan}))


def test_a_repeated_finding_updates_but_keeps_its_first_write(tmp_path: Path) -> None:
    first = make_finding()
    second = make_finding(check="profit_turn_up", claim="Net income turned to profit in 2025.",
                          figures={"net_income": 2.0, "prior_net_income": -1.0})
    t1 = datetime(2026, 5, 1, 9, 0, 0)
    t2 = datetime(2026, 5, 2, 9, 0, 0)

    assert write_findings(tmp_path, [first, second], now=t1) == {"added": 2, "updated": 0}

    changed = make_finding(claim="Total equity was negative at the end of 2025, as filed.")
    assert write_findings(tmp_path, [changed], now=t2) == {"added": 0, "updated": 1}

    row = read_findings(tmp_path).filter(pl.col("finding_id") == finding_id(changed)).to_dicts()[0]
    assert row["claim"] == changed.claim
    assert row["first_written_at"] == t1.isoformat()
    assert row["last_written_at"] == t2.isoformat()


def test_as_of_hides_a_finding_the_market_could_not_know_yet(tmp_path: Path) -> None:
    early = make_finding()
    late = make_finding(check="profit_turn_up", claim="Net income turned to profit in 2025.",
                        figures={"net_income": 2.0, "prior_net_income": -1.0},
                        known_at=date(2026, 6, 1))
    write_findings(tmp_path, [early, late], now=datetime(2026, 6, 2, 9, 0, 0))

    visible = read_findings(tmp_path, as_of=date(2026, 5, 1))
    assert set(visible["check"].to_list()) == {"negative_equity"}
    assert read_findings(tmp_path, as_of=date(2026, 6, 1)).height == 2
