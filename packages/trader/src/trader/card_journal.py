"""The forward card journal: R3 and F5 written down before their outcomes exist.

Why this exists: cards v1 found at most a thin edge, so the honest next step is to record
what each signal claimed *before* the outcome was known and let the live record decide
(ADR 0054 §1, ``docs/research/atlas/cards_forward_v1_prereg.md``). Every event is one JSON
line, hash-chained exactly as the prediction journal (``trader.journal``), and nothing here
is ever shown as an action or traded.

Pure functions over the frames and price maps the caller passes in: this module reads no
data, makes no request and never looks ahead -- a mark is written only once the session
after its horizon is in the data, and it uses closes up to the horizon only.
"""

from __future__ import annotations

import json
import math
from bisect import bisect_left, bisect_right
from collections.abc import Callable, Mapping, Sequence
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any

import polars as pl

from trader.journal import GENESIS, _digest
from trader.situations import TYPES

__all__ = [
    "BAD_PRINT_BACK",
    "BAD_PRINT_MOVE",
    "CardJournal",
    "GAP_SESSIONS",
    "HORIZONS",
    "NO_TRADE_SESSIONS",
    "QUIET_SESSIONS",
    "TRACKED",
    "VERSION",
    "clean_closes",
    "clean_closes_v2",
    "entries",
    "marks",
    "new_signals",
]

VERSION = "cards_forward_v1.2"     # addendum 1 (2026-11-22): bad-print rule v2; addendum 2 (2026-11-25): known_at
TRACKED = ("R3", "F5")
HORIZONS = (5, 20, 40, 60)          # market sessions after entry
QUIET_SESSIONS = 20
GAP_SESSIONS = 60
BAD_PRINT_MOVE = 0.10
BAD_PRINT_BACK = 0.03
BAD_PRINT_LIMIT = 0.20          # addendum 1: beyond EGX's widest normal daily limit
NO_TRADE_SESSIONS = 60

#: The registered feature levels a signal records, in the order they are shown.
FEATURES = ("vq", "profit", "trend", "stretch", "volume", "divergence", "ursi")


# ---------------------------------------------------------------- small helpers


def _day(value: object) -> date | None:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    if isinstance(value, str):
        try:
            return date.fromisoformat(value[:10])
        except ValueError:
            return None
    return None


def _price(value: object) -> float | None:
    """A close as float; a missing or non-positive one is no price at all."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    number = float(value)
    return number if math.isfinite(number) and number > 0 else None


def _int(value: object) -> int | None:
    if isinstance(value, bool) or not isinstance(value, int):
        return None
    return value


def _plain(value: object) -> object:
    """JSON values only: dates become ISO text, as ``trader.journal`` writes them."""
    if isinstance(value, datetime):
        return value.isoformat(timespec="seconds")
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, Mapping):
        return {str(key): _plain(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_plain(item) for item in value]
    return value


def _stamp(now: datetime) -> str:
    if now.tzinfo is None:
        now = now.replace(tzinfo=timezone.utc)
    return now.astimezone(timezone.utc).isoformat(timespec="seconds")


def _close_on(series: tuple[list[date], list[float]] | None, day: date) -> float | None:
    """The close on exactly ``day``; None when the stock did not trade that session."""
    if series is None:
        return None
    days, closes = series
    index = bisect_left(days, day)
    if index >= len(days) or days[index] != day:
        return None
    return _price(closes[index])


# ---------------------------------------------------------------- the bad-print rule


def clean_closes(days: Sequence[date], closes: Sequence[float]) -> list[float]:
    """Audit A3: a close that jumps >= 10% and is back within 3% next session is a bad print.

    It is replaced by the previous close, so no mark is made by a print that never was a
    price. The last close has no next session to confirm it and is never replaced.
    """
    if len(days) != len(closes):
        raise ValueError("days and closes must have the same length")
    raw = [float(value) for value in closes]
    cleaned = list(raw)
    for index in range(1, len(raw) - 1):
        before, value, after = raw[index - 1], raw[index], raw[index + 1]
        if before <= 0 or not all(math.isfinite(x) for x in (before, value, after)):
            continue
        if abs(value / before - 1.0) >= BAD_PRINT_MOVE and abs(after / before - 1.0) <= BAD_PRINT_BACK:
            cleaned[index] = before
    return cleaned


def clean_closes_v2(days: Sequence[date], closes: Sequence[float], isin: str,
                    known: Mapping[tuple[str, date], str]) -> list[float]:
    """Addendum 1 (2026-11-22): the same reversal pattern, replaced by the previous close only
    when D2 names it ``"bad"``, or when D2 does not name it ``"real"`` and it moves > 20%.

    ``known`` maps (ISIN, session) to ``"bad"`` or ``"real"`` (from D2's verdicts).
    """
    if len(days) != len(closes):
        raise ValueError("days and closes must have the same length")
    raw = [float(value) for value in closes]
    cleaned = list(raw)
    for index in range(1, len(raw) - 1):
        before, value, after = raw[index - 1], raw[index], raw[index + 1]
        if before <= 0 or not all(math.isfinite(x) for x in (before, value, after)):
            continue
        move = value / before - 1.0
        if abs(move) < BAD_PRINT_MOVE or abs(after / before - 1.0) > BAD_PRINT_BACK:
            continue
        verdict = known.get((isin, days[index]))
        if verdict == "bad" or (verdict != "real" and abs(move) > BAD_PRINT_LIMIT):
            cleaned[index] = before
    return cleaned


# ---------------------------------------------------------------- the three events


def new_signals(
    frame: pl.DataFrame,
    stock_days: Mapping[str, Sequence[date]],
    tickers: Mapping[str, str],
    market_days: Sequence[date],
    open_lines: Sequence[dict[str, object]],
) -> list[dict[str, object]]:
    """Episodes of R3 and F5 (prereg §1, rule 5), one signal event per episode start.

    The first session a stock is in the type after 20 of its own sessions outside it, and
    not within 60 market sessions of its last journalled signal of the same type. History
    already in the journal is never signalled again.
    """
    if frame.is_empty() or not market_days:
        return []
    latest = market_days[-1]
    positions = {day: index for index, day in enumerate(market_days)}

    rows: dict[str, dict[date, dict[str, Any]]] = {}
    inside: dict[str, dict[str, set[date]]] = {}
    for row in frame.iter_rows(named=True):
        isin = str(row.get("isin"))
        day = _day(row.get("trade_date"))
        if day is None:
            continue
        rows.setdefault(isin, {})[day] = row
        found = row.get("types")
        if isinstance(found, list):
            for type_id in found:
                inside.setdefault(str(type_id), {}).setdefault(isin, set()).add(day)

    journalled: dict[tuple[str, str], set[date]] = {}
    for line in open_lines:
        if line.get("event") != "signal":
            continue
        day = _day(line.get("session"))
        if day is not None:
            journalled.setdefault((str(line.get("type")), str(line.get("isin"))), set()).add(day)

    events: list[dict[str, object]] = []
    for type_id in TRACKED:
        expects = TYPES[type_id][0]
        for isin, by_day in rows.items():
            days = list(stock_days.get(isin, ()))
            if len(days) <= QUIET_SESSIONS:
                continue
            in_type = inside.get(type_id, {}).get(isin, set())
            flags = [day in in_type for day in days]
            known = set(journalled.get((type_id, isin), set()))
            last = max(known) if known else None
            for index, day in enumerate(days):
                if index < QUIET_SESSIONS or not flags[index]:
                    continue
                if any(flags[index - QUIET_SESSIONS:index]):
                    continue                      # inside the type too recently: not a new episode
                if last is not None and day <= last:
                    continue                      # history: never re-signalled
                where = positions.get(day)
                if where is None:
                    continue                      # not a market session: cannot be evaluated
                if not known.isdisjoint(market_days[max(0, where - GAP_SESSIONS):where]):
                    continue                      # within 61 sessions of the last signal
                here = by_day.get(day)
                close = None if here is None else _price(here.get("close"))
                if here is None or close is None:
                    continue
                events.append({
                    "event": "signal", "version": VERSION, "type": type_id, "expects": expects,
                    "isin": isin, "ticker": tickers.get(isin, ""), "session": day, "close": close,
                    "features": {name: "" if here.get(name) is None else str(here.get(name))
                                 for name in FEATURES},
                    "on_time": day == latest,
                })
                known.add(day)                        # a second signal in this run is also spaced
                last = day
    events.sort(key=lambda event: (str(event["session"]), str(event["type"]), str(event["isin"])))
    return events


def entries(
    open_signals: Sequence[dict[str, object]],
    prices: Mapping[str, tuple[list[date], list[float]]],
    costs: Mapping[str, float],
    market_days: Sequence[date],
) -> list[dict[str, object]]:
    """The close of the next market session after each signal (rule 7), or ``no_trade``.

    A stock that did not trade on that session waits; after 60 market sessions it is
    recorded as ``no_trade`` with no close rather than a guessed one.
    """
    found: list[dict[str, object]] = []
    for signal in open_signals:
        isin = str(signal.get("isin"))
        day = _day(signal.get("session"))
        sequence = _int(signal.get("seq"))
        if day is None or sequence is None:
            continue
        after = bisect_right(market_days, day)
        if after >= len(market_days):
            continue                              # the entry session is not in the data yet
        session = market_days[after]
        close = _close_on(prices.get(isin), session)
        cost = float(costs[isin])
        if close is not None:
            found.append({"event": "entry", "signal_seq": sequence, "isin": isin,
                          "session": session, "close": close, "cost": cost, "status": "ok"})
        elif len(market_days) - after >= NO_TRADE_SESSIONS:
            found.append({"event": "entry", "signal_seq": sequence, "isin": isin,
                          "session": session, "close": None, "cost": cost, "status": "no_trade"})
    return found


def marks(
    open_entries: Sequence[dict[str, object]],
    prices: Mapping[str, tuple[list[date], list[float]]],
    market_days: Sequence[date],
    pool_at: Mapping[date, Sequence[str]],
    tbill_yield: Callable[[date], float | None],
    index: tuple[list[date], list[float]] | None,
    known_prints: Mapping[tuple[str, date], str] | None = None,
) -> list[dict[str, object]]:
    """The return and the three benchmarks at each horizon whose confirmation is in the data.

    The mark waits for the session after the horizon, because that is what proves a print on
    the horizon was not a bad print (prereg §4). Benchmarks run over the same two sessions.
    """
    if not market_days:
        return []
    found: list[dict[str, object]] = []
    positions = {day: index for index, day in enumerate(market_days)}
    index_close = None if index is None else dict(zip(index[0], index[1]))
    cleaned: dict[str, list[float]] = {}

    for entry in open_entries:
        isin = str(entry.get("isin"))
        entry_day = _day(entry.get("session"))
        entry_close = _price(entry.get("close"))
        sequence = _int(entry.get("entry_seq"))
        raw_cost = entry.get("cost")
        if entry_day is None or entry_close is None or sequence is None:
            continue
        if isinstance(raw_cost, bool) or not isinstance(raw_cost, (int, float)):
            continue
        cost = float(raw_cost)
        start = positions.get(entry_day)
        series = prices.get(isin)
        if start is None or series is None:
            continue
        days, closes = series
        if isin not in cleaned:
            cleaned[isin] = (clean_closes(days, closes) if known_prints is None
                             else clean_closes_v2(days, closes, isin, known_prints))
        day_set = set(days)

        written = entry.get("marked")
        done: set[int] = {int(h) for h in written if isinstance(h, int)} \
            if isinstance(written, (list, tuple)) else set()
        signal_day = _day(entry.get("signal_session"))
        if signal_day is None and start > 0:
            signal_day = market_days[start - 1]       # by construction the signal is the session before
        pool = pool_at.get(signal_day, ()) if signal_day is not None else ()

        for horizon in HORIZONS:
            if horizon in done or start + horizon + 1 >= len(market_days):
                continue
            horizon_day = market_days[start + horizon]
            length = bisect_right(days, horizon_day)
            if length == 0:
                continue
            close_h = cleaned[isin][length - 1]
            span = cleaned[isin][bisect_right(days, entry_day):length]
            window = market_days[start + 1:start + horizon + 1]
            stale = sum(1 for day in window if day not in day_set)

            gross = close_h / entry_close - 1.0
            net = (1.0 + gross) / (1.0 + cost) - 1.0
            low, high = (min(span), max(span)) if span else (close_h, close_h)
            rise = any(value >= entry_close * (1.0 + BAD_PRINT_MOVE) * (1.0 + cost) for value in span)
            fall = any(value <= entry_close * (1.0 - BAD_PRINT_MOVE) / (1.0 + cost) for value in span)

            rate = tbill_yield(entry_day)
            tbill = None if rate is None else float(rate) * (horizon_day - entry_day).days / 365.0
            egx30 = None
            if index_close is not None:
                first, last = index_close.get(entry_day), index_close.get(horizon_day)
                if first is not None and last is not None and first > 0:
                    egx30 = last / first - 1.0

            grosses: list[float] = []
            rises = falls = 0
            for other in pool:
                code = str(other)
                other_series = prices.get(code)
                if other_series is None:
                    continue
                other_days, other_closes = other_series
                if code not in cleaned:
                    cleaned[code] = (clean_closes(other_days, other_closes) if known_prints is None
                                     else clean_closes_v2(other_days, other_closes, code, known_prints))
                at_entry = _close_on(other_series, entry_day)
                at_horizon = _close_on(other_series, horizon_day)
                if at_entry is None or at_horizon is None:
                    continue
                grosses.append(at_horizon / at_entry - 1.0)
                path = cleaned[code][bisect_right(other_days, entry_day):bisect_right(other_days, horizon_day)]
                rises += int(any(value >= at_entry * (1.0 + BAD_PRINT_MOVE) * (1.0 + cost) for value in path))
                falls += int(any(value <= at_entry * (1.0 - BAD_PRINT_MOVE) / (1.0 + cost) for value in path))
            counted = len(grosses)

            found.append({
                "event": "mark", "entry_seq": sequence, "isin": isin, "horizon": horizon,
                "session": horizon_day, "close": close_h, "gross": gross, "net": net,
                "low": low, "high": high, "rise_hit": rise, "fall_hit": fall,
                "stale_sessions": stale, "tbill": tbill, "egx30": egx30,
                "pool_ew": sum(grosses) / counted if counted else None,
                "usual_rise": rises / counted if counted else None,
                "usual_fall": falls / counted if counted else None,
            })
    return found


# ---------------------------------------------------------------- the journal


class CardJournal:
    """Append-only, hash-chained events for the C5 forward record (ADR 0054 §1, rule 22)."""

    def __init__(self, path: Path, *,
                 clock: Callable[[], datetime] = lambda: datetime.now(timezone.utc)) -> None:
        self.path, self.clock = path, clock

    def lines(self) -> list[dict[str, object]]:
        if not self.path.exists():
            return []
        return [json.loads(x) for x in self.path.read_text(encoding="utf-8").splitlines() if x.strip()]

    def verify(self) -> list[str]:
        """Every break in the chain, as text; empty means the journal is intact."""
        problems, prev = [], GENESIS
        for n, line in enumerate(self.lines(), 1):
            body = {k: v for k, v in line.items() if k != "hash"}
            if line.get("prev") != prev:
                problems.append(f"line {n}: does not follow line {n - 1} (a line was removed, added or reordered)")
            if _digest(body) != line.get("hash"):
                problems.append(f"line {n}: contents changed after it was written")
            prev = str(line.get("hash"))
        return problems

    def append(self, events: Sequence[dict[str, object]]) -> int:
        """Write the events; returns the number of lines written.

        A signal dated after the clock's day, or any event in a journal whose chain is
        already broken, is refused: a journal that can be written to regardless is not
        evidence.
        """
        if not events:
            return 0
        problems = self.verify()
        if problems:
            raise ValueError(f"the journal is broken, nothing is appended: {problems[0]}")
        now = self.clock()
        today = now.date()
        for event in events:
            if event.get("event") != "signal":
                continue
            session = _day(event.get("session"))
            if session is None:
                raise ValueError("a signal needs the session it fires on")
            if session > today:
                raise ValueError(f"a signal on {session} is after the time of writing ({today})")
        written_at = _stamp(now)
        existing = self.lines()
        prev = str(existing[-1]["hash"]) if existing else GENESIS
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.path.open("a", encoding="utf-8") as f:
            for event in events:
                body = {**{str(k): _plain(v) for k, v in event.items()}, "written_at": written_at,
                        "prev": prev, "seq": len(existing) + 1}
                body["hash"] = prev = _digest(body)
                existing.append(body)
                f.write(json.dumps(body, ensure_ascii=False, sort_keys=True) + "\n")
        self.path.chmod(0o600)
        return len(events)

    def _by_seq(self) -> dict[int, dict[str, object]]:
        return {seq: line for line in self.lines() if (seq := _int(line.get("seq"))) is not None}

    def _marked(self) -> dict[int, set[int]]:
        found: dict[int, set[int]] = {}
        for line in self.lines():
            if line.get("event") != "mark":
                continue
            entry_seq, horizon = _int(line.get("entry_seq")), _int(line.get("horizon"))
            if entry_seq is not None and horizon is not None:
                found.setdefault(entry_seq, set()).add(horizon)
        return found

    def open_signals(self) -> list[dict[str, object]]:
        """Signals that have no entry yet: those still waiting for the next session."""
        entered = {_int(x.get("signal_seq")) for x in self.lines() if x.get("event") == "entry"}
        return [line for line in self.lines() if line.get("event") == "signal"
                and _int(line.get("seq")) not in entered]

    def open_entries(self) -> list[dict[str, object]]:
        """Entries missing at least one horizon mark, with the marks already written.

        ``signal_session`` and ``marked`` are added so the pure :func:`marks` can run
        without reading the journal itself and without rewriting an existing mark.
        """
        marked = self._marked()
        signals = self._by_seq()
        found: list[dict[str, object]] = []
        for line in self.lines():
            if line.get("event") != "entry":
                continue
            seq = _int(line.get("seq"))
            if seq is None or set(HORIZONS) <= marked.get(seq, set()):
                continue
            signal = signals.get(_int(line.get("signal_seq")) or 0)
            found.append({**line, "entry_seq": seq, "marked": sorted(marked.get(seq, set())),
                          "signal_session": signal.get("session") if signal is not None else None})
        return found

    def status(self) -> dict[str, dict[str, int]]:
        """Per tracked type: open, matured at the 60-session mark, and late signals."""
        lines = self.lines()
        entries: dict[int, dict[str, object]] = {}
        for line in lines:
            if line.get("event") == "entry":
                signal_seq = _int(line.get("signal_seq"))
                if signal_seq is not None:
                    entries[signal_seq] = line
        marked = self._marked()

        answer: dict[str, dict[str, int]] = {}
        for type_id in TRACKED:
            opened = matured = late = 0
            for line in lines:
                if line.get("event") != "signal" or line.get("type") != type_id:
                    continue
                if not bool(line.get("on_time")):
                    late += 1
                    continue
                entry = entries.get(_int(line.get("seq")) or 0)
                if entry is None:
                    opened += 1
                    continue
                entry_seq = _int(entry.get("seq"))
                written = marked.get(entry_seq, set()) if entry_seq is not None else set()
                if HORIZONS[-1] in written:
                    matured += 1
                else:
                    opened += 1
            answer[type_id] = {"open": opened, "matured": matured, "late": late}
        return answer

    def status_line(self) -> str:
        """The one line the brief shows (prereg §6); never a chance before the first review."""
        counts = self.status()
        r3, f5 = counts["R3"], counts["F5"]
        return (f"Forward journal: R3 {r3['open']} open, {r3['matured']} matured; "
                f"F5 {f5['open']} open, {f5['matured']} matured. Nothing to act on.")
