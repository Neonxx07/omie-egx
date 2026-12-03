"""The advisor's calls enter the journal like any prediction (ADR 0052) — SYNTHETIC series (test-only)."""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone

import numpy as np
import pytest

from trader.advisor import advice_prediction
from trader.data import Series
from trader.journal import Journal

DAYS = [date(2020, 1, 1) + timedelta(days=i) for i in range(60)]


def _series(close: list[float], quarantined: frozenset[int] = frozenset()) -> Series:
    return Series("EGS0AAAA", "AAAA", DAYS[:len(close)], np.asarray(close, dtype=float),
                  np.ones(len(close)), set(quarantined))


def test_a_buy_is_judged_against_cash_and_its_bar_is_the_stocks_own_record() -> None:
    rising = _series([10 + 0.1 * i for i in range(40)])
    p = advice_prediction(rising, "buy", 0.7, "cheapest bank, profit growing", lambda d: 0.0)
    assert (p.family, p.direction, p.horizon) == ("advisor:buy", 1, 20) and p.entry == pytest.approx(13.9)
    assert p.base == 1.0 and p.p == 0.7 and p.data_date == DAYS[39]
    assert "cheapest bank" in p.claim and any("AI advisor" in i for i in p.inputs)
    assert advice_prediction(rising, "avoid", 0.6, "too dear", lambda d: 0.0).base == 0.0


def test_quarantined_windows_do_not_set_the_bar() -> None:
    s = _series([10.0] * 20 + [20.0] * 20, quarantined=frozenset({20}))
    with pytest.raises(ValueError, match="too little price history"):
        advice_prediction(s, "buy", 0.6, "x", lambda d: 0.0)


@pytest.mark.parametrize("action, confidence, reason", [("hold", 0.6, "x"), ("buy", 0.4, "x"),
                                                        ("buy", 0.99, "x"), ("buy", 0.6, "  ")])
def test_bad_advice_is_refused(action: str, confidence: float, reason: str) -> None:
    with pytest.raises(ValueError):
        advice_prediction(_series([10.0] * 40), action, confidence, reason, lambda d: 0.0)


def test_a_call_is_recorded_once_and_scored_after_twenty_sessions(tmp_path) -> None:  # type: ignore[no-untyped-def]
    s = _series([10.0] * 30)
    j = Journal(tmp_path / "j.jsonl", clock=lambda: datetime(2021, 1, 1, tzinfo=timezone.utc))
    p = advice_prediction(s, "buy", 0.6, "x", lambda d: 0.0)
    assert len(j.record([p])) == 1 and j.record([p]) == []
    later = np.asarray([10.0] * 30 + [11.0] * 20)
    [o] = j.score(lambda isin, subject: (DAYS[:50], later, set()), lambda d: 0.0)
    assert o.hit is True and j.families()["advisor:buy"].wins == 1
