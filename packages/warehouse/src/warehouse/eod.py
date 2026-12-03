"""D1: whole-market end-of-day prices from EGX market-watch snapshots.

Why this exists: OMIE had no nightly price table for the whole market; the Mubasher
history is loaded by hand (audit 2026-11-16, A11). EGX's ``market-watch`` answer, held
every evening by the scheduled capture (ADR 0046), lists every listed security with the
session's open, high, low, close, previous close, volume, value, trades and last trade
date: the whole market in one request.

Rules (ADR 0057):

* **Raw stays raw.** Each snapshot file is read with its SHA-256; nothing here edits it.
* **Append-only.** A row is keyed by (ISIN, session, provider). The same values again are
  a duplicate and skipped. Different values for a key already held never replace it:
  they go to ``revisions`` beside it, with both files named.
* **End of day only.** A snapshot captured on its session's day before 15:00 Cairo is
  intraday and is not loaded.
* **Coverage is checked, not assumed.** market-watch lists the securities that traded.
  A session is ``complete`` only when the answer was not cut short: its rows equal EGX's
  ``totalCount`` on one page. Securities that did not trade, and those that left the
  list, are named. A missed session makes the run ``partial``.
* **A missed session is reported, never invented.** When the next snapshot's previous
  close is the only trace of a missed session, that close is kept apart in
  ``recovered_closes`` (close only, flagged), never in the price table.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import polars as pl

from warehouse.daily import TRADING_WEEKDAYS

__all__ = [
    "EOD_SCHEMA",
    "NORMALIZATION_VERSION",
    "PROVIDER",
    "RUN_STATES",
    "Coverage",
    "LoadReport",
    "Snapshot",
    "coverage",
    "expected_session",
    "index_closes",
    "load_eod",
    "parse_snapshot",
    "quality",
    "read_snapshots",
    "run_state",
    "trading_days",
    "universe",
    "validate",
]

PROVIDER = "egx_market_watch"
CAIRO = ZoneInfo("Africa/Cairo")
FINAL_AT = time(15, 0)
EXTREME_MOVE = 0.20             # EGX's widest normal daily limit; beyond it is flagged
HOLIDAY_SETTLED = time(17, 0)   # a capture from then on that still shows an earlier session: holiday
#: How market-watch fields become table columns. Bump it when parse_snapshot changes meaning;
#: every manifest and run record carries it (rows already held keep the version they were
#: loaded under, recorded in the manifests of their load).
NORMALIZATION_VERSION = "eod-v1 (2026-11-17: open None, prev_close_date = lastTradeDate)"
#: The states a load run ends in (ADR 0057 addendum, 2026-11-18).
RUN_STATES = ("success", "partial", "failed", "no_expected_session", "awaiting_source")
#: A security absent from this many held sessions in a row is ``inactive`` (not "delisted":
#: market-watch cannot tell a suspension from a delisting).
INACTIVE_AFTER = 20

EOD_SCHEMA = pl.Schema({
    "isin": pl.Utf8, "ticker": pl.Utf8, "session": pl.Date,
    "open": pl.Float64, "high": pl.Float64, "low": pl.Float64, "close": pl.Float64,
    "prev_close": pl.Float64, "volume": pl.Float64, "value": pl.Float64, "trades": pl.Float64,
    "prev_close_date": pl.Date, "traded": pl.Boolean, "market_cap": pl.Float64,
    "provider": pl.Utf8, "source_file": pl.Utf8, "source_sha256": pl.Utf8,
    "captured_at": pl.Utf8, "flags": pl.Utf8,
})
VALUE_COLUMNS = ("open", "high", "low", "close", "prev_close", "volume", "value", "trades",
                 "prev_close_date", "market_cap")
RECOVERED_SCHEMA = pl.Schema({
    "isin": pl.Utf8, "session": pl.Date, "close": pl.Float64, "from_session": pl.Date,
    "source_sha256": pl.Utf8, "flag": pl.Utf8,
})


@dataclass(frozen=True)
class Snapshot:
    path: str
    sha256: str
    captured_at: datetime
    payload: Any


@dataclass
class Coverage:
    """One session's completeness.

    market-watch lists the securities that traded in the session (checked 2026-11-17:
    every row has volume; 14 of 14 absences checked had no Mubasher row that day). So the
    session is ``complete`` when the answer was not cut short: its rows equal EGX's own
    ``totalCount`` on a single page. ``not_traded`` names the securities of the session
    before that are absent; ``departed`` those of them never seen again (suspended,
    delisted, a rights line ended). Both are information, not gaps.
    """

    session: str
    rows: int
    total_count: int | None
    pages: int | None
    listed_before: int
    traded: int
    not_traded: list[str]
    departed: list[str] = field(default_factory=list)

    @property
    def complete(self) -> bool:
        return self.total_count is not None and self.rows == self.total_count and self.pages == 1


@dataclass
class LoadReport:
    snapshots_read: int = 0
    snapshots_skipped: dict[str, str] = field(default_factory=dict)   # file -> reason
    sessions_loaded: list[str] = field(default_factory=list)
    rows_added: int = 0
    duplicates: int = 0
    revisions: int = 0
    flagged: dict[str, int] = field(default_factory=dict)
    coverage: list[Coverage] = field(default_factory=list)
    missed_sessions: list[str] = field(default_factory=list)
    no_session_days: list[str] = field(default_factory=list)
    recovered_closes: int = 0
    #: The newest end-of-day snapshot read: when it was captured and the session it shows.
    latest_capture: tuple[str, str] | None = None
    #: The same ISIN twice in one snapshot: the first row is kept, the count is reported.
    duplicate_in_snapshot: int = 0

    @property
    def complete(self) -> bool:
        return bool(self.coverage) and all(c.complete for c in self.coverage)

    def summary(self) -> dict[str, Any]:
        return {
            "snapshots_read": self.snapshots_read,
            "snapshots_skipped": self.snapshots_skipped,
            "sessions_loaded": self.sessions_loaded,
            "rows_added": self.rows_added,
            "duplicates": self.duplicates,
            "revisions": self.revisions,
            "flagged": self.flagged,
            "coverage": [{"session": c.session, "rows": c.rows, "total_count": c.total_count,
                          "pages": c.pages, "listed_before": c.listed_before, "traded": c.traded,
                          "not_traded": c.not_traded, "departed": c.departed,
                          "complete": c.complete}
                         for c in self.coverage],
            "missed_sessions": self.missed_sessions,
            "no_session_days": self.no_session_days,
            "recovered_closes": self.recovered_closes,
            "latest_capture": self.latest_capture,
            "duplicate_in_snapshot": self.duplicate_in_snapshot,
            "normalization_version": NORMALIZATION_VERSION,
            "complete": self.complete,
        }


# ---------------------------------------------------------------- reading


def _day(value: Any) -> date | None:
    if value is None:
        return None
    text = str(value)
    try:
        if len(text) >= 8 and text[:8].isdigit():
            return date(int(text[:4]), int(text[4:6]), int(text[6:8]))
        return date.fromisoformat(text[:10])
    except ValueError:
        return None


def _float(value: Any) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number


def read_snapshots(roots: Iterable[Path]) -> list[Snapshot]:
    """Every market-watch file under ``<root>/raw/daily``, once per content, oldest first."""
    seen: set[str] = set()
    found: list[Snapshot] = []
    for root in roots:
        for path in sorted((root / "raw" / "daily").glob("*/market-watch*.json")):
            if path.name.endswith(".meta.json"):
                continue
            body = path.read_bytes()
            digest = hashlib.sha256(body).hexdigest()
            if digest in seen:
                continue
            seen.add(digest)
            meta_path = path.with_name(path.name[:-len(".json")] + ".meta.json")
            captured: datetime | None = None
            try:
                captured = datetime.fromisoformat(
                    json.loads(meta_path.read_text(encoding="utf-8"))["captured_at"])
            except (OSError, ValueError, KeyError):
                captured = datetime.fromtimestamp(path.stat().st_mtime, tz=timezone.utc)
            try:
                payload = json.loads(body)
            except ValueError:
                payload = None
            found.append(Snapshot(str(path), digest, captured, payload))
    return sorted(found, key=lambda s: s.captured_at)


def page_counts(snapshot: Snapshot) -> tuple[int | None, int | None]:
    """EGX's own ``totalCount`` and ``totalPages`` for the answer."""
    data = snapshot.payload.get("data") if isinstance(snapshot.payload, dict) else None
    if not isinstance(data, dict):
        return None, None
    total, pages = data.get("totalCount"), data.get("totalPages")
    return (int(total) if isinstance(total, (int, float)) else None,
            int(pages) if isinstance(pages, (int, float)) else None)


def parse_snapshot(snapshot: Snapshot) -> tuple[date | None, list[dict[str, Any]], str | None]:
    """(session, rows, reason not loaded). Rows follow ``EOD_SCHEMA`` minus ``flags``."""
    data = snapshot.payload.get("data") if isinstance(snapshot.payload, dict) else None
    rows = data.get("data") if isinstance(data, dict) else None
    if not isinstance(rows, list) or not rows:
        return None, [], "no rows (not JSON, or an empty answer)"
    days = [d for d in (_day(r.get("writeTime")) for r in rows if isinstance(r, dict)) if d]
    if not days:
        return None, [], "no writeTime: the session cannot be named"
    session = max(days)
    local = snapshot.captured_at.astimezone(CAIRO)
    if local.date() == session and local.time() < FINAL_AT:
        return session, [], "captured during the session (intraday, not end of day)"
    out: list[dict[str, Any]] = []
    for row in rows:
        if not isinstance(row, dict) or not row.get("isin"):
            continue
        # EGX's ``lastTradeDate`` is the session of ``prevClose``, not of this close.
        last = _day(row.get("lastTradeDate"))
        reuters = str(row.get("reuters") or "")
        out.append({
            "isin": str(row["isin"]),
            "ticker": reuters.split(".")[0] if reuters else None,
            "session": session,
            # market-watch's openPrice is always the previous close (checked on every
            # row, 2026-11-17): there is no real open, so none is stored.
            "open": None, "high": _float(row.get("high")),
            "low": _float(row.get("low")), "close": _float(row.get("closePrice")),
            "prev_close": _float(row.get("prevClose")), "volume": _float(row.get("volume")),
            "value": _float(row.get("value")), "trades": _float(row.get("trades")),
            "prev_close_date": last,
            "traded": bool((_float(row.get("volume")) or 0.0) > 0 and (_float(row.get("trades")) or 0.0) > 0),
            "market_cap": _float(row.get("mc")),
            "provider": PROVIDER, "source_file": snapshot.path, "source_sha256": snapshot.sha256,
            "captured_at": snapshot.captured_at.isoformat(timespec="seconds"),
        })
    return session, out, None


def validate(row: dict[str, Any], today: date) -> list[str]:
    """Problems with one row, as short tags. A flagged row is kept, never dropped."""
    flags: list[str] = []
    session: date = row["session"]
    close, prev = row.get("close"), row.get("prev_close")
    high, low = row.get("high"), row.get("low")
    if session > today:
        flags.append("future_session")
    if close is None:
        flags.append("missing_close")
    elif close <= 0:
        flags.append("nonpositive_close")
    if row.get("traded"):
        if high is None or low is None:
            flags.append("missing_high_low")
        elif high < low:
            flags.append("high_below_low")
        elif close is not None and not (low <= close <= high):
            flags.append("close_outside_range")    # EGX's official close can be (audit A4)
    if close and prev and prev > 0 and abs(close / prev - 1.0) > EXTREME_MOVE:
        flags.append("extreme_move")
    for name in ("volume", "value", "trades"):
        value = row.get(name)
        if value is not None and value < 0:
            flags.append(f"negative_{name}")
    return flags


def trading_days(first: date, last: date) -> list[date]:
    days, day = [], first
    while day <= last:
        if day.weekday() in TRADING_WEEKDAYS:
            days.append(day)
        day += timedelta(days=1)
    return days


def coverage(session: date, rows: Sequence[dict[str, Any]], before: set[str],
             later: set[str] | None, total_count: int | None, pages: int | None) -> Coverage:
    """``before``: ISINs of the previous session; ``later``: ISINs seen after this one
    (None for the newest session, whose absentees cannot be called departed yet)."""
    present = {r["isin"] for r in rows}
    absent = before - present
    departed = sorted(absent - later) if later is not None else []
    return Coverage(session.isoformat(), len(rows), total_count, pages, len(before),
                    sum(1 for r in rows if r.get("traded")), sorted(absent - set(departed)), departed)


# ---------------------------------------------------------------- loading


def _read(path: Path, schema: pl.Schema) -> pl.DataFrame:
    return pl.read_parquet(path) if path.exists() else pl.DataFrame(schema=schema)


def _same(a: dict[str, Any], b: dict[str, Any]) -> bool:
    return all(a.get(name) == b.get(name) for name in VALUE_COLUMNS)


def load_eod(roots: Sequence[Path], silver: Path, *, equities: Iterable[str] = (),
             today: date | None = None) -> LoadReport:
    """Load every held snapshot not loaded yet into ``silver``; never overwrite."""
    today = today or datetime.now(CAIRO).date()
    report = LoadReport()
    silver.mkdir(parents=True, exist_ok=True)
    table_path = silver / "eod_prices.parquet"
    table = _read(table_path, EOD_SCHEMA)
    held: dict[tuple[str, date], dict[str, Any]] = {
        (r["isin"], r["session"]): r for r in table.iter_rows(named=True)}

    snapshots = read_snapshots(roots)
    report.snapshots_read = len(snapshots)
    parsed: list[tuple[Snapshot, date, list[dict[str, Any]]]] = []
    for snap in snapshots:
        session, rows, reason = parse_snapshot(snap)
        if reason or session is None:
            report.snapshots_skipped[snap.path] = reason or "no session"
            continue
        parsed.append((snap, session, rows))
    if parsed:
        newest = parsed[-1]                      # snapshots are read oldest first
        report.latest_capture = (newest[0].captured_at.isoformat(timespec="seconds"),
                                 newest[1].isoformat())

    del equities    # kept in the signature for callers; the universe is market-watch's own
    by_session: dict[date, list[dict[str, Any]]] = {}
    for _, session, rows in parsed:
        by_session.setdefault(session, rows)
    ordered = sorted(by_session)
    new_rows: list[dict[str, Any]] = []
    revisions: list[dict[str, Any]] = []
    sessions_seen: dict[date, list[dict[str, Any]]] = {}
    for snap, session, rows in parsed:
        sessions_seen.setdefault(session, rows)
        added_here = 0
        in_this: set[str] = set()
        for row in rows:
            if row["isin"] in in_this:
                report.duplicate_in_snapshot += 1    # first row of the snapshot is kept
                continue
            in_this.add(row["isin"])
            flags = validate(row, today)
            for flag in flags:
                report.flagged[flag] = report.flagged.get(flag, 0) + 1
            row = {**row, "flags": ";".join(flags)}
            key = (row["isin"], session)
            if key in held:
                if _same(held[key], row):
                    report.duplicates += 1
                else:
                    revisions.append({**row, "replaces_source": held[key].get("source_file")})
                continue
            held[key] = row
            new_rows.append(row)
            added_here += 1
        if added_here:
            report.sessions_loaded.append(session.isoformat())
            position = ordered.index(session)
            before = ({r["isin"] for r in by_session[ordered[position - 1]]}
                      if position else {r["isin"] for r in rows})
            later_sessions = ordered[position + 1:]
            later = ({r["isin"] for s in later_sessions for r in by_session[s]}
                     if later_sessions else None)
            report.coverage.append(coverage(session, rows, before, later, *page_counts(snap)))
        report.rows_added += added_here

    if new_rows:
        table = pl.concat([table, pl.DataFrame(new_rows, schema=EOD_SCHEMA)], how="vertical")
        table.sort(["session", "isin"]).write_parquet(table_path)
    if revisions:
        revision_path = silver / "revisions.parquet"
        frame = pl.DataFrame(revisions, schema={**EOD_SCHEMA, "replaces_source": pl.Utf8})
        old = _read(revision_path, frame.schema)
        pl.concat([old, frame], how="vertical").write_parquet(revision_path)
        report.revisions = len(revisions)

    # A session exists when a snapshot holds it or a later snapshot's previous close is
    # dated on it. Existing but not held = missed; a Sunday-Thursday in neither = no session.
    held_sessions = {s for _, s in held}
    named = {r["prev_close_date"] for rows in by_session.values() for r in rows
             if r.get("prev_close_date")}
    if held_sessions:
        first, last = min(held_sessions), max(held_sessions)
        existing = held_sessions | {d for d in named if first <= d <= last}
        report.missed_sessions = sorted(d.isoformat() for d in existing - held_sessions)
        report.no_session_days = [d.isoformat() for d in trading_days(first, last) if d not in existing]
    report.recovered_closes = _recover(silver, report.missed_sessions, parsed)
    return report


def _recover(silver: Path, missed: Sequence[str], parsed: Sequence[tuple[Snapshot, date, list[dict[str, Any]]]]) -> int:
    """Close-only traces of a missed session: a later snapshot's previous close whose
    ``prev_close_date`` is that session. Kept apart and flagged; never a price row."""
    if not missed:
        return 0
    wanted = {date.fromisoformat(d) for d in missed}
    rows: list[dict[str, Any]] = []
    for snap, session, snap_rows in parsed:
        for row in snap_rows:
            day = row.get("prev_close_date")
            if day in wanted and row.get("prev_close"):
                rows.append({"isin": row["isin"], "session": day, "close": row["prev_close"],
                             "from_session": session, "source_sha256": snap.sha256,
                             "flag": "close_only_from_next_prev_close"})
    if not rows:
        return 0
    path = silver / "recovered_closes.parquet"
    old = _read(path, RECOVERED_SCHEMA)
    frame = pl.DataFrame(rows, schema=RECOVERED_SCHEMA).unique(["isin", "session"], keep="first")
    merged = pl.concat([old, frame], how="vertical").unique(["isin", "session"], keep="first")
    merged.sort(["session", "isin"]).write_parquet(path)
    return merged.height - old.height


def index_closes(roots: Iterable[Path]) -> dict[date, float]:
    """EGX30 close per session from the nightly ``index-data`` snapshots (``liveIndex``).

    Only snapshots captured after that session's close count, as for prices. Price index,
    not total return. The first value held for a session is kept.
    """
    closes: dict[date, float] = {}
    found: list[tuple[datetime, date, float]] = []
    for root in roots:
        for path in sorted((root / "raw" / "daily").glob("*/index-data.json")):
            try:
                live = json.loads(path.read_text(encoding="utf-8"))["data"]["liveIndex"]
                meta = json.loads(path.with_name("index-data.meta.json").read_text(encoding="utf-8"))
                captured = datetime.fromisoformat(meta["captured_at"])
            except (OSError, ValueError, KeyError, TypeError):
                continue
            day, close = _day(live.get("indexDay")), _float(live.get("indexClose"))
            if day is None or close is None or close <= 0:
                continue
            local = captured.astimezone(CAIRO)
            if local.date() == day and local.time() < FINAL_AT:
                continue
            found.append((captured, day, close))
    for _, day, close in sorted(found):
        closes.setdefault(day, close)
    return closes


# ---------------------------------------------------------------- run state


def expected_session(now: datetime) -> date:
    """The latest Sunday-Thursday whose session has finished at ``now`` (Cairo, 15:00).

    A calendar answer: a holiday is recognised only from the data (``run_state``).
    """
    local = now.astimezone(CAIRO)
    day = local.date()
    while day.weekday() not in TRADING_WEEKDAYS or (day == local.date() and local.time() < FINAL_AT):
        day -= timedelta(days=1)
    return day


def run_state(report: LoadReport | None, latest_held: date | None, now: datetime, *,
              new_gaps: Sequence[str] = (), error: str | None = None) -> tuple[str, str]:
    """(state, reason) for one load run; ``state`` is one of ``RUN_STATES``.

    * ``failed``: the run raised (``error``) or there is no table at all.
    * ``partial``: a session loaded now was cut short, or a session was newly found missed.
    * ``success``: the latest finished trading session is held, complete.
    * ``no_expected_session``: today is Friday/Saturday with the last session held, or the
      expected session was a holiday (a capture after 17:00 still showed an earlier one).
    * ``awaiting_source``: the expected session is not held yet and nothing shows it was a
      holiday: the capture has not run, or EGX has not published the final answer.
    Weekends and holidays are never ``partial``.
    """
    if error:
        return "failed", error
    if report is None or latest_held is None:
        return "failed", "no end-of-day table"
    cut = [c.session for c in report.coverage if not c.complete]
    if cut or new_gaps:
        return "partial", "; ".join(
            ([f"cut short: {', '.join(cut)}"] if cut else [])
            + ([f"newly missed: {', '.join(new_gaps)}"] if new_gaps else []))
    expected = expected_session(now)
    local = now.astimezone(CAIRO)
    if latest_held >= expected:
        if local.date().weekday() not in TRADING_WEEKDAYS:
            return "no_expected_session", f"no session on {local.date():%A}; {expected} held"
        return "success", f"{expected} held"
    if report.latest_capture is not None:
        captured = datetime.fromisoformat(report.latest_capture[0]).astimezone(CAIRO)
        shown = date.fromisoformat(report.latest_capture[1])
        settled = datetime.combine(expected, HOLIDAY_SETTLED, tzinfo=CAIRO)
        if captured >= settled and shown < expected:
            return "no_expected_session", (f"{expected} looks like a holiday: EGX still showed "
                                           f"{shown} at {captured:%Y-%m-%d %H:%M}")
    return "awaiting_source", f"{expected} not held yet (latest held {latest_held})"


def universe(table: pl.DataFrame, securities: pl.DataFrame | None, as_of: date) -> pl.DataFrame:
    """The dated security universe as of a session, from what market-watch listed.

    One row per ISIN ever held: first and last session traded, sessions traded, held
    sessions since it last traded, currency and type from the securities master when
    known, and ``status``: ``traded`` (on ``as_of``), ``not_traded`` (absent for fewer than
    ``INACTIVE_AFTER`` held sessions) or ``inactive`` (longer: suspended or delisted;
    market-watch cannot say which). Derived, never edited: write one file per ``as_of``.
    """
    held = table.filter(pl.col("session") <= as_of)
    sessions = sorted(set(held["session"].to_list()))
    position = {d: i for i, d in enumerate(sessions)}
    last_index = len(sessions) - 1
    per = (held.sort("session").group_by("isin")
           .agg(pl.col("ticker").drop_nulls().last().alias("ticker"),
                pl.col("session").min().alias("first_session"),
                pl.col("session").max().alias("last_session"),
                pl.len().alias("sessions_traded")))
    absent = [last_index - position[d] for d in per["last_session"].to_list()]
    per = per.with_columns(pl.Series("sessions_absent", absent, dtype=pl.Int64))
    per = per.with_columns(
        pl.when(pl.col("sessions_absent") == 0).then(pl.lit("traded"))
        .when(pl.col("sessions_absent") < INACTIVE_AFTER).then(pl.lit("not_traded"))
        .otherwise(pl.lit("inactive")).alias("status"),
        pl.lit(as_of).alias("as_of"))
    if securities is not None and not securities.is_empty():
        master = securities.select("isin", "currency", "security_type").unique("isin", keep="last")
        per = per.join(master, on="isin", how="left")
    else:
        per = per.with_columns(pl.lit(None, pl.Utf8).alias("currency"),
                               pl.lit(None, pl.Utf8).alias("security_type"))
    return per.sort("isin")


#: A day's volume this many times the stock's median of its previous 20 traded sessions.
VOLUME_SPIKE = 20.0
#: value / volume may sit this far outside [low, high] (rounding of EGX's value field).
VWAP_SLACK = 0.01


def quality(table: pl.DataFrame, currencies: dict[str, str] | None = None) -> dict[str, Any]:
    """Whole-table checks, recomputed from scratch; nothing is written or changed.

    Counts and the (ISIN, session) keys of: duplicate keys, high below low, non-positive
    close, close outside [low, high] (EGX's official close can be, audit A4), moves beyond
    20%, value/volume outside [low, high] (traded value inconsistent with the prices),
    volume spikes, and rows repeated unchanged from the stock's previous held row (stale).
    Securities quoted in US dollars (``currencies``) carry prices in USD and traded value in
    EGP: their value/volume check is skipped and they are counted apart.
    """
    currencies = currencies or {}
    t = table.sort(["isin", "session"])
    usd = [isin for isin, cur in currencies.items() if cur == "USD"]
    out: dict[str, Any] = {"rows": t.height, "sessions": t["session"].n_unique(),
                           "usd_quoted_rows": t.filter(pl.col("isin").is_in(usd)).height}

    def keys(frame: pl.DataFrame) -> list[list[str]]:
        return [[str(a), str(b)] for a, b in frame.select("isin", "session").iter_rows()]

    dup = t.group_by("isin", "session").len().filter(pl.col("len") > 1)
    traded = t.filter(pl.col("traded"))
    lagged = t.with_columns(
        *(pl.col(c).shift(1).over("isin").alias(f"prev_{c}")
          for c in ("close", "high", "low", "volume", "value")),
        pl.col("volume").shift(1).rolling_median(window_size=20, min_samples=5)
        .over("isin").alias("median_volume"))
    vwap = traded.filter(~pl.col("isin").is_in(usd) & (pl.col("volume") > 0)).with_columns(
        (pl.col("value") / pl.col("volume")).alias("vwap"))
    checks = {
        "duplicate_key": dup,
        "high_below_low": traded.filter(pl.col("high") < pl.col("low")),
        "nonpositive_close": t.filter(pl.col("close") <= 0),
        "close_outside_range": traded.filter((pl.col("close") < pl.col("low")) | (pl.col("close") > pl.col("high"))),
        "extreme_move": t.filter(((pl.col("close") / pl.col("prev_close")) - 1.0).abs() > EXTREME_MOVE),
        "value_outside_range": vwap.filter((pl.col("vwap") < pl.col("low") * (1 - VWAP_SLACK))
                                           | (pl.col("vwap") > pl.col("high") * (1 + VWAP_SLACK))),
        "volume_spike": lagged.filter(pl.col("traded") & (pl.col("volume") > VOLUME_SPIKE * pl.col("median_volume"))),
    }
    same = pl.all_horizontal(*(pl.col(c) == pl.col(f"prev_{c}") for c in ("close", "high", "low", "volume", "value")))
    checks["repeated_row"] = lagged.filter(same.fill_null(False))
    for name, frame in checks.items():
        out[name] = {"count": frame.height, "keys": keys(frame)[:50]}
    return out
