"""Scoring an external crash-warning claim (trader.claims) — SYNTHETIC index paths (test-only)."""

from __future__ import annotations

from datetime import date, timedelta

import pytest

from trader.claims import base_rate, crash_within, score_crash_claims

DAYS = [date(2026, 1, 1) + timedelta(days=k) for k in range(300)]


def path(crash_at: int | None) -> list[float]:
    c = [100.0] * 300
    if crash_at is not None:
        for k in range(crash_at, 300):
            c[k] = 100.0 * (1 - 0.20 * min(1.0, (k - crash_at) / 10))   # a 20% fall over ten sessions
    return c


def test_a_crash_is_an_18_percent_fall_within_60_sessions() -> None:
    c = path(100)
    assert crash_within(c, 50) is True and crash_within(c, 39) is False, "session 39's window ends before the fall"
    assert crash_within(c, 250) is None, "still open"
    assert base_rate(path(None)) == 0.0


def test_an_episode_is_one_trial_and_quiet_sessions_count_misses() -> None:
    c = path(100)
    readings = [(DAYS[k], 0.99, 60 <= k <= 70) for k in range(0, 200)]      # one warned stretch before the crash
    s = score_crash_claims(readings, DAYS, c, base=0.1)
    assert (s.episodes, s.hits, s.open_episodes) == (1, 1, 0) and s.precision == 1.0
    quiet_before = [k for k in range(0, 200) if not 60 <= k <= 70 and k < 40]
    assert s.quiet_sessions > 0 and s.quiet_crashes == sum(1 for k in range(41, 200) if not 60 <= k <= 70
                                                           and crash_within(c, k))
    assert s.quiet_crashes > 0, "the crash was also reachable from un-warned sessions: counted as misses"
    assert len(quiet_before) > 0


def test_an_episode_still_inside_its_window_is_open_not_scored() -> None:
    readings = [(DAYS[k], 0.99, k >= 280) for k in range(270, 300)]
    s = score_crash_claims(readings, DAYS, path(None), base=0.1)
    assert (s.episodes, s.open_episodes) == (0, 1) and s.precision is None
    assert "warning on" in s.latest


def test_a_false_alarm_scores_zero() -> None:
    readings = [(DAYS[k], 0.99, 10 <= k <= 20) for k in range(0, 100)]
    s = score_crash_claims(readings, DAYS, path(None), base=0.1)
    assert (s.episodes, s.hits) == (1, 0) and s.precision == pytest.approx(0.0)
