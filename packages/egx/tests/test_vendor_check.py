"""The vendor check's thresholds — SYNTHETIC series (test-only)."""

from __future__ import annotations

from datetime import date, timedelta

from egxdata.vendor_check import compare, verdict

DAYS = [date(2026, 1, 1) + timedelta(days=i) for i in range(200)]


def series(days: list[date], price: float = 10.0) -> dict[date, float]:
    return {d: price for d in days}


def test_identical_series_pass() -> None:
    c = compare("A", series(DAYS), series(DAYS))
    assert c.passed and c.agreement == 1.0 and (c.missing, c.extra) == (0, 0)
    assert verdict([c]).startswith("PASS")


def test_only_the_shared_period_is_judged() -> None:
    """A vendor with one year of history is not failed for EGX's older sessions."""
    c = compare("A", series(DAYS[100:]), series(DAYS))
    assert c.passed and c.overlap == 100 and c.reference_first == DAYS[0] and c.vendor_first == DAYS[100]


def test_disagreeing_closes_fail_and_are_listed() -> None:
    vendor = series(DAYS)
    for d in DAYS[:5]:
        vendor[d] = 11.0
    c = compare("A", vendor, series(DAYS))
    assert not c.passed and c.agree == 195 and sorted(w[0] for w in c.worst) == DAYS[:5]


def test_a_gap_within_tolerance_agrees() -> None:
    assert compare("A", series(DAYS, 10.04), series(DAYS, 10.0)).passed


def test_missing_and_invented_sessions_fail() -> None:
    missing = compare("A", series(DAYS[:50] + DAYS[60:]), series(DAYS))
    extra = compare("B", series(DAYS), series(DAYS[:50] + DAYS[60:]))
    assert (missing.missing, missing.passed) == (10, False) and (extra.extra, extra.passed) == (10, False)
    assert verdict([missing, extra]).startswith("FAIL: 0 of 2")


def test_no_overlap_is_no_verdict() -> None:
    assert verdict([compare("A", {}, series(DAYS))]).startswith("NO VERDICT")
