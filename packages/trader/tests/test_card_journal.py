"""The forward card journal's rules (ADR 0054, cards_forward_v1_prereg) — made-up data only."""

from __future__ import annotations

import json
from datetime import date, datetime, timedelta, timezone

import polars as pl
import pytest

from trader.card_journal import (
    CardJournal,
    clean_closes,
    entries,
    marks,
    new_signals,
)
from trader.situations import SITUATION_SCHEMA

DAYS = [date(2026, 1, 1) + timedelta(days=i) for i in range(200)]


def _frame(isin: str, days: list[date], held: set[int], close: float = 10.0) -> pl.DataFrame:
    """A pool frame in the situation schema: R3 on the ``held`` indexes, nothing else."""
    rows = [{
        "isin": isin, "trade_date": day, "close": close,
        "vq": "cheap", "profit": None, "trend": "above", "stretch": "low",
        "volume": None, "divergence": None, "ursi": None,
        "types": ["R3"] if index in held else [],
    } for index, day in enumerate(days)]
    return pl.DataFrame(rows, schema=SITUATION_SCHEMA)


def test_a_reversing_spike_is_a_bad_print_but_a_held_move_is_real() -> None:
    three = DAYS[:3]
    assert clean_closes(three, [100.0, 110.0, 101.0]) == [100.0, 100.0, 101.0]
    assert clean_closes(three, [100.0, 110.0, 115.0]) == [100.0, 110.0, 115.0]
    # The last close has no next session to confirm it, so it is never replaced.
    assert clean_closes(DAYS[:4], [100.0, 100.0, 100.0, 112.0])[-1] == 112.0


def _signals(frame: pl.DataFrame, days: list[date], open_lines: list[dict[str, object]] | None = None
             ) -> list[dict[str, object]]:
    return new_signals(frame, {"EGS001": days}, {"EGS001": "TEST"}, days, open_lines or [])


def _signal_line(day: date, seq: int = 1, type_id: str = "R3") -> dict[str, object]:
    return {"event": "signal", "type": type_id, "isin": "EGS001", "session": day.isoformat(),
            "seq": seq, "on_time": False}


def test_a_new_episode_needs_twenty_quiet_sessions_and_sixty_market_sessions() -> None:
    days = DAYS[:45]
    [signal] = _signals(_frame("EGS001", days, set(range(20, 45))), days)
    assert signal["type"] == "R3" and signal["session"] == days[20] and signal["expects"] == "rise"
    assert signal["on_time"] is False                     # a session before the last market day
    assert signal["features"]["stretch"] == "low" and signal["features"]["profit"] == ""

    # A return after 10 quiet rows is not a new episode.
    short = DAYS[:45]
    assert [x["session"] for x in _signals(_frame("EGS001", short, set(range(20, 30)) | set(range(40, 45))), short)] \
        == [short[20]]

    # Twenty quiet rows, but still within 60 market sessions of the last signal: none.
    later = DAYS[:50]
    assert [x["session"] for x in _signals(_frame("EGS001", later, set(range(20, 30)) | set(range(46, 50))), later)] \
        == [later[20]]

    # History already journalled is never re-signalled ...
    assert _signals(_frame("EGS001", days, set(range(20, 45))), days, [_signal_line(days[20])]) == []
    # ... while a session more than 60 market sessions later is a new episode.
    long = DAYS[:90]
    held = set(range(20, 25)) | set(range(85, 90))
    [fresh] = _signals(_frame("EGS001", long, held), long, [_signal_line(long[20])])
    assert fresh["session"] == long[85]


def test_a_signal_on_the_latest_market_session_is_on_time() -> None:
    days = DAYS[:21]
    [signal] = _signals(_frame("EGS001", days, {20}), days)
    assert signal["session"] == days[20] and signal["on_time"] is True


def test_the_entry_is_the_next_market_close_and_a_suspension_waits() -> None:
    market = DAYS[:25]
    [signal] = _signals(_frame("EGS001", market, {20}), market)
    signal = {**signal, "seq": 7}
    prices = {"EGS001": (market, [10.0 + i for i in range(25)])}
    [entry] = entries([signal], prices, {"EGS001": 0.0123}, market)
    assert (entry["session"], entry["close"], entry["cost"], entry["status"], entry["signal_seq"]) \
        == (market[21], 31.0, 0.0123, "ok", 7)

    stopped = {"EGS001": ([market[20]], [20.0])}
    assert entries([signal], stopped, {"EGS001": 0.0}, DAYS[:80]) == []      # still waiting
    [entry] = entries([signal], stopped, {"EGS001": 0.0}, DAYS[:81])        # 60 sessions passed
    assert entry["status"] == "no_trade" and entry["close"] is None
    assert entry["session"] == market[21]


MARKET = [date(2020, 1, 1), date(2020, 2, 1), date(2020, 3, 1), date(2020, 3, 10),
          date(2020, 3, 13), date(2020, 3, 14), date(2020, 3, 15)] \
    + [date(2020, 3, 15) + timedelta(days=i) for i in range(1, 16)]   # session 5 is 73 days on


def _mark_entry() -> dict[str, object]:
    return {"event": "entry", "entry_seq": 9, "signal_seq": 3, "isin": "EGS001",
            "session": MARKET[0], "close": 100.0, "cost": 0.01, "status": "ok",
            "signal_session": date(2019, 12, 31), "marked": []}


def test_the_marks_wait_for_confirmation_and_bring_every_benchmark() -> None:
    stock = {"EGS001": ([MARKET[i] for i in (0, 1, 2, 5, 15, 16)],
                        [100.0, 120.0, 101.0, 110.0, 112.0, 112.0])}
    prices = {**stock,
              "POOL1": ([MARKET[0], MARKET[5]], [100.0, 112.0]),
              "POOL2": ([MARKET[0], MARKET[5]], [100.0, 90.0])}
    pool = {date(2019, 12, 31): ["POOL1", "POOL2"]}
    index = ([MARKET[0], MARKET[5]], [1000.0, 1100.0])
    rate = lambda day: 0.20  # noqa: E731 - the 91-day yield in force at entry

    assert marks([_mark_entry()], prices, MARKET[:6], pool, rate, index) == []   # 5 needs session 6
    [five] = marks([_mark_entry()], prices, MARKET[:7], pool, rate, index)
    assert five["horizon"] == 5 and five["session"] == MARKET[5]

    everything = marks([_mark_entry()], prices, MARKET, pool, rate, index)
    five, twenty = everything
    assert five["close"] == 110.0 and five["gross"] == pytest.approx(0.10)
    assert five["net"] == pytest.approx(1.10 / 1.01 - 1.0)
    assert (five["low"], five["high"]) == (100.0, 110.0)
    assert five["rise_hit"] is False                      # the spike to 120 was a bad print
    assert five["fall_hit"] is False
    assert five["stale_sessions"] == 2                    # 10 and 13 March had no trade
    assert five["tbill"] == pytest.approx(0.04)           # 20% over 73 days
    assert five["egx30"] == pytest.approx(0.10)
    assert five["pool_ew"] == pytest.approx(0.01)         # +12% and −10% equally weighted
    assert (five["usual_rise"], five["usual_fall"]) == (0.5, 0.0)   # +10% is not a rise after 1% cost
    assert twenty["rise_hit"] is True                     # the held rise to 112 does count
    assert twenty["high"] == 112.0


UTC = timezone.utc
LATER = datetime(2026, 1, 10, tzinfo=UTC)


def _journal(tmp_path, when: datetime = LATER) -> CardJournal:  # type: ignore[no-untyped-def]
    return CardJournal(tmp_path / "cards_forward.jsonl", clock=lambda: when)


def _signal_event(day: date = DAYS[0], type_id: str = "R3", on_time: bool = True) -> dict[str, object]:
    return {"event": "signal", "version": "cards_forward_v1", "type": type_id,
            "expects": "rise" if type_id == "R3" else "fall", "isin": "EGS001",
            "ticker": "TEST", "session": day, "close": 10.0,
            "features": {"vq": "cheap", "profit": "", "trend": "above", "stretch": "low",
                         "volume": "", "divergence": "", "ursi": ""},
            "on_time": on_time}


def test_the_chain_verifies_and_every_edit_is_reported(tmp_path) -> None:  # type: ignore[no-untyped-def]
    j = _journal(tmp_path)
    assert j.append([_signal_event(), _signal_event(type_id="F5", on_time=False)]) == 2
    assert j.verify() == []

    lines = j.path.read_text().splitlines()
    first = json.loads(lines[0])
    first["close"] = 99.0                                                    # rewrite history
    j.path.write_text("\n".join([json.dumps(first, sort_keys=True), lines[1]]) + "\n")
    assert any("contents changed" in x for x in j.verify())
    j.path.write_text(lines[1] + "\n")                                        # delete a line
    assert any("does not follow" in x for x in j.verify())


def test_a_future_signal_and_a_broken_chain_are_both_refused(tmp_path) -> None:  # type: ignore[no-untyped-def]
    early = _journal(tmp_path / "early", datetime(2019, 12, 31, tzinfo=UTC))
    with pytest.raises(ValueError, match="after the time of writing"):
        early.append([_signal_event(date(2020, 1, 1))])

    j = _journal(tmp_path)
    j.append([_signal_event(), _signal_event(type_id="F5", on_time=False)])
    j.path.write_text(j.path.read_text().splitlines()[1] + "\n")              # a line was removed
    with pytest.raises(ValueError, match="broken"):
        j.append([_signal_event()])


def test_the_status_line_counts_only_what_can_be_evaluated(tmp_path) -> None:  # type: ignore[no-untyped-def]
    j = _journal(tmp_path)
    assert j.status_line() == \
        "Forward journal: R3 0 open, 0 matured; F5 0 open, 0 matured. Nothing to act on."

    j.append([_signal_event(), _signal_event(type_id="F5", on_time=False)])
    assert j.status()["F5"] == {"open": 0, "matured": 0, "late": 1}
    assert j.status_line() == \
        "Forward journal: R3 1 open, 0 matured; F5 0 open, 0 matured. Nothing to act on."
    assert [x["seq"] for x in j.open_signals()] == [1, 2]

    j.append([{"event": "entry", "signal_seq": 1, "isin": "EGS001", "session": DAYS[1],
               "close": 10.0, "cost": 0.01, "status": "ok"}])
    assert [x["type"] for x in j.open_signals()] == ["F5"] and not j.verify()
    assert j.status()["R3"] == {"open": 1, "matured": 0, "late": 0}
    [waiting] = j.open_entries()
    assert waiting["entry_seq"] == 3 and waiting["signal_session"] == DAYS[0].isoformat()

    j.append([{"event": "mark", "entry_seq": 3, "isin": "EGS001", "horizon": horizon,
               "session": DAYS[1 + horizon], "close": 10.0, "gross": 0.0, "net": 0.0,
               "low": 10.0, "high": 10.0, "rise_hit": False, "fall_hit": False,
               "stale_sessions": 0, "tbill": 0.0, "egx30": 0.0, "pool_ew": 0.0,
               "usual_rise": 0.0, "usual_fall": 0.0} for horizon in (5, 20, 40, 60)])
    assert j.open_entries() == []
    assert j.status()["R3"] == {"open": 0, "matured": 1, "late": 0}
    assert j.status_line() == \
        "Forward journal: R3 0 open, 1 matured; F5 0 open, 0 matured. Nothing to act on."
    assert j.verify() == []
    assert (j.path.stat().st_mode & 0o777) == 0o600


def test_addendum1_keeps_a_real_reversal_and_replaces_only_known_bad_or_beyond_the_limit() -> None:
    from trader.card_journal import clean_closes_v2

    days = DAYS[:3]
    known = {("A", days[1]): "bad", ("R", days[1]): "real"}
    spike = [100.0, 115.0, 101.0]                              # +15%, back within 3%
    assert clean_closes_v2(days, spike, "A", known) == [100.0, 100.0, 101.0]   # D2: bad
    assert clean_closes_v2(days, spike, "R", known) == spike                    # D2: real
    assert clean_closes_v2(days, spike, "N", known) == spike                    # unknown, within 20%
    assert clean_closes_v2(days, [100.0, 75.0, 99.0], "N", known) == [100.0, 100.0, 99.0]  # -25%
    assert clean_closes_v2(days, [100.0, 75.0, 99.0], "R", {("R", days[1]): "real"}) == [100.0, 75.0, 99.0]
    # v1 replaced all three of the first cases.
    assert clean_closes(days, spike) == [100.0, 100.0, 101.0]
