"""The prediction journal's rules (ADR 0049) — SYNTHETIC series and journals (test-only)."""

from __future__ import annotations

import json
from dataclasses import replace
from datetime import date, datetime, timedelta, timezone

import numpy as np
import pytest

from trader.journal import Journal, Prediction, govern, regime_predictions, signal_predictions
from trader.scan import ScanResult
from trader.signals import Direction, Evidence, Plan, Signal, SignalStatus

DAYS = [date(2020, 1, 1) + timedelta(days=i) for i in range(400)]
LATER = datetime(2021, 6, 1, tzinfo=timezone.utc)


def _pred(day: date = DAYS[0], subject: str = "AAAA", family: str = "signal:breakout_20d", **kw: object) -> Prediction:
    base = dict(family=family, subject=subject, isin="EGS0" + subject, data_date=day, horizon=5, direction=1,
                entry=10.0, hurdle_annual=0.0, p=0.6, base=0.5, status="actionable", claim="test",
                inputs=("EGX BFF market-watch daily captures",))
    return Prediction(**{**base, **kw})  # type: ignore[arg-type]


def _series(close: list[float], quarantined: frozenset[int] = frozenset()):  # type: ignore[no-untyped-def]
    return lambda isin, subject: (DAYS[:len(close)], np.asarray(close), set(quarantined))


def _journal(tmp_path, when: datetime = LATER) -> Journal:  # type: ignore[no-untyped-def]
    return Journal(tmp_path / "journal.jsonl", clock=lambda: when)


def test_a_prediction_is_scored_once_after_its_horizon(tmp_path) -> None:
    j = _journal(tmp_path)
    assert len(j.record([_pred()])) == 1
    assert j.score(_series([10, 10, 10, 10]), lambda d: 0.0) == []           # horizon not reached: still open
    [o] = j.score(_series([10, 10, 10, 10, 10, 11]), lambda d: 0.0)
    assert o.hit is True and o.result == pytest.approx(0.1) and o.outcome_date == DAYS[5]
    assert j.score(_series([10, 10, 10, 10, 10, 9]), lambda d: 0.0) == []    # never rescored
    assert j.families()["signal:breakout_20d"].wins == 1


def test_a_repeat_firing_while_one_is_open_is_not_a_new_trial(tmp_path) -> None:
    j = _journal(tmp_path)
    j.record([_pred(DAYS[0])])
    assert j.record([_pred(DAYS[1]), _pred(DAYS[0])]) == []                   # overlap, then exact repeat
    assert len(j.record([_pred(DAYS[1], subject="BBBB")])) == 1               # another subject is a new trial


def test_any_edit_to_a_written_line_is_detected(tmp_path) -> None:
    j = _journal(tmp_path)
    j.record([_pred(), _pred(subject="BBBB")])
    assert j.verify() == []
    lines = j.path.read_text().splitlines()
    first = json.loads(lines[0])
    first["p"] = 0.99                                                         # rewrite history
    j.path.write_text("\n".join([json.dumps(first, sort_keys=True), lines[1]]) + "\n")
    assert any("contents changed" in x for x in j.verify())
    j.path.write_text(lines[1] + "\n")                                         # delete a line
    assert any("does not follow" in x for x in j.verify())


def test_a_prediction_cannot_be_written_before_its_data(tmp_path) -> None:
    j = _journal(tmp_path, datetime(2019, 12, 31, tzinfo=timezone.utc))
    with pytest.raises(ValueError, match="after the time of writing"):
        j.record([_pred()])


def test_esthmr_can_never_be_an_input() -> None:
    with pytest.raises(ValueError, match="ESTHMR"):
        _pred(inputs=("ESTHMR crash_warning",))


def test_corporate_actions_and_data_gaps_are_void_not_guessed(tmp_path) -> None:
    j = _journal(tmp_path)
    j.record([_pred()])
    [o] = j.score(_series([10] * 6 + [11], frozenset({3})), lambda d: 0.0)
    assert o.hit is None and "corporate action" in o.void
    k = _journal(tmp_path / "gap")
    k.record([_pred()])
    gap = [DAYS[0], DAYS[1], DAYS[2], DAYS[20], DAYS[21], DAYS[22]]
    [o] = k.score(lambda i, s: (gap, np.asarray([10.0] * 6), set()), lambda d: 0.0)
    assert o.hit is None and "18-day gap" in o.void


def test_the_cash_hurdle_is_charged_to_the_trend_rule(tmp_path) -> None:
    j = _journal(tmp_path)
    j.record([_pred(family="regime:200d", subject="EGX30", hurdle_annual=0.20)])
    [o] = j.score(_series([10, 10, 10, 10, 10, 10.01]), lambda d: 0.2)        # +0.1% in 5 days < 20%/yr cash
    assert o.hit is False


def _signal(setup: str = "breakout_20d", **ev: object) -> ScanResult:
    e = Evidence(20, 40, 28, 0.7, (0.58, 0.8), 0.5, 0.02, DAYS[0], DAYS[100], 0, 0.01, 0.05, 10)
    sig = Signal("EGS0AAAA", "AAAA", setup, Direction.BUY, DAYS[300], replace(e, **ev),  # type: ignore[arg-type]
                 Plan(10.0, 9.0, 12.0, 1.0, 2.0), ("EGX BFF market-watch daily captures",))
    return ScanResult(sig, True, False)


def _family_with(tmp_path, wins: int, n: int, p: float, base: float):  # type: ignore[no-untyped-def]
    j = _journal(tmp_path)
    for i in range(n):
        j.record([_pred(subject=f"S{i:03d}", p=p, base=base)])
    closes = {f"S{i:03d}": [10, 10, 10, 10, 10, 11 if i < wins else 9] for i in range(n)}
    j.score(lambda isin, s: (DAYS[:6], np.asarray(closes[s], dtype=float), set()), lambda d: 0.0)
    return j.families()["signal:breakout_20d"]


def test_a_contradicting_live_record_demotes_a_backtested_signal(tmp_path) -> None:
    fam = _family_with(tmp_path, wins=12, n=40, p=0.7, base=0.5)
    assert fam.verdict == "contradicted" and fam.scored == 40
    assert _signal().signal.status is SignalStatus.ACTIONABLE                 # the backtest alone says yes
    [governed] = govern([_signal()], {"signal:breakout_20d": fam})
    assert governed.signal.status is SignalStatus.NO_EDGE and "live 12/40" in governed.signal.headline


def test_a_proven_live_record_promotes_a_signal_the_backtest_could_not(tmp_path) -> None:
    fam = _family_with(tmp_path, wins=34, n=40, p=0.5, base=0.5)
    assert fam.verdict == "live edge" and fam.skill is not None
    thin = _signal(occurrences=5, wins=3, hit_rate=0.6)
    assert thin.signal.status is SignalStatus.INSUFFICIENT_EVIDENCE
    [governed] = govern([thin], {"signal:breakout_20d": fam})
    assert governed.signal.status is SignalStatus.ACTIONABLE


def test_fewer_than_thirty_scored_is_still_learning(tmp_path) -> None:
    fam = _family_with(tmp_path, wins=29, n=29, p=0.5, base=0.5)
    assert fam.verdict == "learning"
    [governed] = govern([_signal()], {"signal:breakout_20d": fam})
    assert governed.signal.status is SignalStatus.ACTIONABLE                 # unchanged until the record is enough


def test_every_signal_becomes_a_prediction_with_its_claim_and_base_rate() -> None:
    [p] = signal_predictions([_signal()])
    assert (p.family, p.p, p.base, p.entry, p.direction) == ("signal:breakout_20d", 0.7, 0.5, 10.0, 1)
    [q] = signal_predictions([_signal(occurrences=5)])
    assert q.p == q.base == 0.5                                               # no claim beyond the base rate


def test_the_trend_rule_predicts_for_every_window() -> None:
    days = [date(2005, 1, 1) + timedelta(days=i) for i in range(700)]
    close = np.concatenate([np.linspace(100.0, 200.0, 600), np.linspace(200.0, 150.0, 100)])
    preds = regime_predictions(days, close, lambda d: 0.1)
    assert {p.family for p in preds} == {"regime:100d", "regime:150d", "regime:200d", "regime:250d"}
    assert all(0 <= p.p <= 1 and 0 <= p.base <= 1 and p.data_date == days[-1] for p in preds)
    assert {p.direction for p in preds if p.family == "regime:100d"} == {-1}  # below its 100-day average: cash


@pytest.mark.parametrize("later", [[1.0, 1.0], [1000.0, 0.01, 500.0]])
def test_prices_after_the_window_never_change_a_score(tmp_path, later: list[float]) -> None:
    """No look-ahead in scoring (idea from Vibe-Trading's thesis reviews): the outcome uses only
    prices up to the horizon's end, so any later prices give the same result."""
    window = [10.0, 10.5, 9.8, 10.2, 10.9, 11.0]
    a, b = _journal(tmp_path / "a"), _journal(tmp_path / "b")
    for j in (a, b):
        j.path.parent.mkdir(parents=True, exist_ok=True)
        j.record([_pred()])
    [exact] = a.score(_series(window), lambda d: 0.05)
    [extended] = b.score(_series(window + later), lambda d: 0.05)
    assert (exact.outcome_date, exact.exit, exact.result, exact.hit) == \
        (extended.outcome_date, extended.exit, extended.result, extended.hit)
