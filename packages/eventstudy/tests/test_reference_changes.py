"""Reference-change events on SYNTHETIC snapshots (test-only, not market data)."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

import pytest

from eventstudy.reference_changes import (
    TIMESTAMP_BASIS, detect_all, detect_changes, load_snapshots, snapshot_from_payloads,
)

D1 = datetime(2026, 1, 4, 14, 30, tzinfo=timezone.utc)
D2 = datetime(2026, 1, 5, 14, 30, tzinfo=timezone.utc)


def info(*rows: tuple[str, str, int, dict[str, str]]) -> dict:
    return {"data": [{"isin": i, "reuters": f"{t}.CA", "listeD_SHARES": n, **flags}
                     for i, t, n, flags in rows], "success": True}


def cats(**members: list[str]) -> dict:
    return {"data": {k: [{"symboL_CODE": i, "name": i} for i in v] for k, v in members.items()},
            "success": True}


BASE = [("EGS000000A01", "AAAA", 1000, {"casE30": "Y"}),
        ("EGS000000B01", "BBBB", 500, {}),
        ("EGS000000C01", "CCCC", 200, {})]


def snap(when, rows=BASE, **members):
    members = members or {"categoryA": ["EGS000000A01"], "categoryB": ["EGS000000B01", "EGS000000C01"],
                          "shortSelling": ["EGS000000A01"]}
    return snapshot_from_payloads(when, info(*rows), cats(**members))


def kinds(events):
    return sorted((e.event_type, e.metadata["isin"]) for e in events)


def test_identical_snapshots_produce_no_events() -> None:
    assert detect_changes(snap(D1), snap(D2)) == []


def test_tier_move_and_short_selling_change() -> None:
    after = snap(D2, categoryA=["EGS000000A01", "EGS000000B01"], categoryB=["EGS000000C01"],
                 shortSelling=["EGS000000A01", "EGS000000B01"])
    events = detect_changes(snap(D1), after)
    assert kinds(events) == [("short_selling_added", "EGS000000B01"),
                             ("tier_change", "EGS000000B01")]
    tier = next(e for e in events if e.event_type == "tier_change")
    assert (tier.metadata["before"], tier.metadata["after"]) == ("categoryB", "categoryA")
    assert tier.entity is not None and tier.entity.ticker == "BBBB"


def test_events_are_stamped_when_first_observed_never_earlier() -> None:
    after = snap(D2, rows=[("EGS000000A01", "AAAA", 2000, {"casE30": "Y"}), *BASE[1:]])
    [event] = detect_changes(snap(D1), after)
    assert event.timestamp == D2
    assert event.metadata["timestamp_basis"] == TIMESTAMP_BASIS
    assert event.metadata["previous_observation"] == D1.isoformat()
    assert (event.event_type, event.metadata["ratio"]) == ("listed_shares_change", 2.0)


def test_index_membership_changes() -> None:
    after = snap(D2, rows=[("EGS000000A01", "AAAA", 1000, {}),
                           ("EGS000000B01", "BBBB", 500, {"casE30": "Y"}), BASE[2]])
    events = detect_changes(snap(D1), after)
    assert sorted((e.event_type, e.metadata["isin"], e.metadata["index"]) for e in events) == [
        ("index_added", "EGS000000B01", "EGX30"), ("index_removed", "EGS000000A01", "EGX30")]


def test_new_listing_and_disappearance() -> None:
    after = snap(D2, rows=[*BASE[:2], ("EGS000000D01", "DDDD", 50, {})],
                 categoryA=["EGS000000A01"], categoryB=["EGS000000B01"],
                 categoryD=["EGS000000D01"], shortSelling=["EGS000000A01"])
    assert kinds(detect_changes(snap(D1), after)) == [
        ("new_security", "EGS000000D01"), ("security_disappeared", "EGS000000C01"),
        ("tier_change", "EGS000000C01"), ("tier_change", "EGS000000D01")]


def test_a_truncated_snapshot_does_not_delist_the_market() -> None:
    """One row of three (33% coverage): no disappearances, no removals."""
    partial = snap(D2, rows=BASE[:1], categoryA=["EGS000000A01"])
    assert detect_changes(snap(D1), partial) == []


def test_snapshots_must_be_in_order() -> None:
    with pytest.raises(ValueError):
        detect_changes(snap(D2), snap(D1))


def test_load_and_detect_from_the_raw_layout(tmp_path: Path) -> None:
    for day, when, members in (("2026-01-04", D1, None),
                               ("2026-01-05", D2, {"categoryA": ["EGS000000A01"],
                                                   "categoryD": ["EGS000000B01", "EGS000000C01"],
                                                   "shortSelling": ["EGS000000A01"]})):
        d = tmp_path / day
        d.mkdir()
        payload = cats(**members) if members else cats(
            categoryA=["EGS000000A01"], categoryB=["EGS000000B01", "EGS000000C01"],
            shortSelling=["EGS000000A01"])
        (d / "stock-info.json").write_text(json.dumps(info(*BASE)))
        (d / "stock-categories.json").write_text(json.dumps(payload))
        for name in ("stock-info", "stock-categories"):
            (d / f"{name}.meta.json").write_text(json.dumps({"captured_at": when.isoformat()}))
    (tmp_path / "2026-01-03").mkdir()   # a day without the reference feeds is skipped

    events = detect_all(load_snapshots(tmp_path))
    assert [(e.event_type, e.metadata["after"]) for e in events] == [
        ("tier_change", "categoryD"), ("tier_change", "categoryD")]
    assert all(e.timestamp == D2 for e in events)
