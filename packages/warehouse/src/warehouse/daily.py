"""Unattended daily capture of the EGX data that cannot be back-filled.

**Why this exists.** Most EGX endpoints serve a *current snapshot* with no
date parameter and no history: `investor-statistics` (the Egyptian / Arab /
foreign and individual / institution buy-sell values), `market-summaries`
(breadth), and the open-high-low, turnover and trade-count fields of
`market-watch`. A day not captured is a day gone permanently.

**What `investor-statistics` is not.** It reports buy/sell value by investor nationality and type for all instruments combined — shares, treasury bills and bonds together, not split (verified 2026-10-17: its total equals ESTHMR's shares + bills + bonds for every session 11–15 Oct; shares were only 3–19% of it). It therefore does
**not** answer "who was selling shares": treasury bills dominate it. The
share-only split exists in ESTHMR's ``investor_flows``, not in this feed. Its
``invsetorsStatistics`` block is empty on non-trading days.

**Zero credentials, by design.** Every source here is public. That is not a
coincidence, it is the property that makes unattended operation safe: a
background job that needs the OS keyring can trigger an unlock prompt on
macOS and hang forever, and a job holding a credential is a job that can leak
one. Nothing in this module reads `core.credentials`, and a test asserts it.

**A failure is recorded, never skipped.** Every source returns a status into
the run manifest. A short list of successes must never be mistakable for a
quiet market.

**A capture date is not a session.** A snapshot taken on Saturday describes
Thursday's session; three captures over a holiday weekend are one session
three times. Each successful capture therefore records the session its own
payload names (see ``session_of``), and a perishable failure is *lost* only
while no capture -- earlier or later -- holds that source for that session.
``reconcile`` re-checks open losses after every run and moves the recovered
ones to ``perishable_recovered``; it reads only the run index, never the raw
files, except once for entries written before sessions were recorded.

**Idempotent.** Keyed by (capture date, source). Re-running the same day
rewrites the same files rather than appending duplicates, so a retry after a
partial failure is always safe.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable

from warehouse.egx_http import is_block
from warehouse.layout import Warehouse

__all__ = [
    "ANNOUNCEMENTS",
    "PERISHABLE",
    "POST_BODIES",
    "REFERENCE",
    "CaptureOutcome",
    "DailyRun",
    "capture_all",
    "egx_sources",
    "reconcile",
    "session_of",
]

BETA = "https://beta.egx.com.eg"

#: Sources whose data is a snapshot and cannot be requested for a past date.
#: Missing a day here is permanent loss, which is why they run first.
PERISHABLE = ("market-watch", "investor-statistics", "market-summaries", "index-data", "index-data-egx70")

#: Slow-changing reference snapshots (listing data, liquidity tiers,
#: short-selling eligibility). Also undated, but a missed day almost always
#: equals the next one, so a failure is ordinary rather than a permanent loss.
#: ``stock-info`` lags one session and says so in its own trade date
#: (measured 2026-10-17, EGX_ENDPOINT_INVENTORY.md).
REFERENCE = ("stock-info", "stock-categories")

#: EGX's financial-statement announcements (date, period, net profit, PDF
#: link). The feed keeps only about four months, so it is captured daily or
#: lost; asking for the last STATEMENT_WINDOW_DAYS every day overlaps, so one
#: missed day is recovered by the next run. Not perishable for the same reason.
ANNOUNCEMENTS = ("financial-statements",)
STATEMENT_WINDOW_DAYS = 30


def _statement_window(day: date) -> dict[str, Any]:
    return {"interval": 50, "pageNumber": 1, "pageSize": 100,
            "dateFrom": (day - timedelta(days=STATEMENT_WINDOW_DAYS)).isoformat(),
            "dateTo": day.isoformat()}


#: Sources the site itself asks by POST, with the JSON body built for the
#: capture day. Every other source is a plain GET.
POST_BODIES: dict[str, Callable[[date], dict[str, Any]]] = {"financial-statements": _statement_window}

#: Priority order for naming the session a whole run describes.
_SESSION_WITNESSES = ("index-data", "investor-statistics", "market-watch")


def egx_sources() -> tuple[tuple[str, str], ...]:
    """(name, url) for the public EGX BFF endpoints this job captures.

    Ordered deliberately: perishable first, so a run that dies half way still
    saves what cannot be recovered later.
    """
    return (
        ("market-watch",
         f"{BETA}/api/bff/egx/market-watch?Page=1&PageSize=300&SortBy=Volume&SortDescending=true"),
        ("investor-statistics", f"{BETA}/api/bff/egx/investor-statistics"),
        ("market-summaries", f"{BETA}/api/bff/egx/market-summaries"),
        ("index-data", f"{BETA}/api/bff/egx/index-data?interval=1&indexName=CASE30"),
        # The EGX 70 EWI, the small- and mid-cap benchmark of the paper portfolio
        # (``trader.paper``). EGX's name for it is EGX70_EWI (verified 2026-11-06).
        ("index-data-egx70", f"{BETA}/api/bff/egx/index-data?interval=1&indexName=EGX70_EWI"),
        ("market-status", f"{BETA}/api/bff/egx/market-status"),
        ("indices-summary", f"{BETA}/api/bff/egx/indices-summary?indexName=CASE30"),
        ("egx30-weights", f"{BETA}/api/bff/egx/egx30-weights"),
        ("egx30-usd-now", f"{BETA}/api/bff/egx/egx30-usd-now"),
        ("stock-info", f"{BETA}/api/bff/egx/stock-info"),
        ("stock-categories", f"{BETA}/api/bff/egx/stock-categories"),
        ("financial-statements", f"{BETA}/api/bff/egx/financial-statements-filter"),
    )


def _iso_day(value: Any) -> str | None:
    """``2026-10-15T14:29:58`` or ``202610151535`` -> ``2026-10-15``."""
    if not isinstance(value, str):
        return None
    text = value.strip()
    if len(text) >= 10 and text[4] == "-" and text[7] == "-":
        candidate = text[:10]
    elif len(text) >= 8 and text[:8].isdigit():
        candidate = f"{text[:4]}-{text[4:6]}-{text[6:8]}"
    else:
        return None
    try:
        return date.fromisoformat(candidate).isoformat()
    except ValueError:
        return None


def session_of(source: str, payload: Any) -> str | None:
    """The trading session a snapshot describes, read from the payload itself.

    ``None`` when the payload names no date -- ``market-summaries`` never
    does, and ``investor-statistics`` is empty on non-trading days. Never the
    capture date: that is exactly the confusion this exists to remove.
    """
    data = payload.get("data") if isinstance(payload, dict) else None
    if source == "market-watch" and isinstance(data, dict):
        rows = data.get("data")
        days = {_iso_day(r.get("writeTime")) for r in rows or [] if isinstance(r, dict)}
        days.discard(None)
        return max(d for d in days if d) if days else None
    if source.startswith("index-data") and isinstance(data, dict):
        return _iso_day((data.get("liveIndex") or {}).get("indexDay"))
    if source == "investor-statistics" and isinstance(data, dict):
        return _iso_day((data.get("invsetorsStatistics") or {}).get("tradeDate"))
    if source == "stock-info" and isinstance(data, list):
        counts: dict[str, int] = {}
        for row in data:
            day = _iso_day(row.get("lasT_TRADE_DATE")) if isinstance(row, dict) else None
            if day:
                counts[day] = counts.get(day, 0) + 1
        return max(counts, key=lambda d: (counts[d], d)) if counts else None
    return None


@dataclass(frozen=True)
class CaptureOutcome:
    """What happened for one source. A failure is data, not an exception."""

    source: str
    status: str
    http_status: int | None = None
    bytes_received: int = 0
    rows: int | None = None
    detail: str = ""
    path: str | None = None
    perishable: bool = False
    session: str | None = None

    @property
    def ok(self) -> bool:
        return self.status == "ok"

    def summary(self) -> dict[str, Any]:
        return {
            "source": self.source,
            "status": self.status,
            "http_status": self.http_status,
            "bytes": self.bytes_received,
            "rows": self.rows,
            "detail": self.detail,
            "path": self.path,
            "perishable": self.perishable,
            "session": self.session,
        }


@dataclass
class DailyRun:
    """One unattended run, start to finish."""

    capture_date: str
    started_at: str
    outcomes: list[CaptureOutcome] = field(default_factory=list)
    market_status: str | None = None
    finished_at: str | None = None

    @property
    def captured(self) -> int:
        return sum(1 for o in self.outcomes if o.ok)

    @property
    def failed(self) -> list[CaptureOutcome]:
        return [o for o in self.outcomes if not o.ok]

    @property
    def session(self) -> str | None:
        """The session this run observed, named by the data, not the clock."""
        by_source = {o.source: o.session for o in self.outcomes if o.ok and o.session}
        return next((by_source[s] for s in _SESSION_WITNESSES if s in by_source), None)

    @property
    def sessions(self) -> dict[str, str]:
        """Session held per captured source. Undated perishable payloads
        (``market-summaries``) take the run's session from the dated ones."""
        out = {o.source: o.session for o in self.outcomes if o.ok and o.session}
        run_session = self.session
        if run_session:
            for o in self.outcomes:
                if o.ok and o.perishable and o.source not in out:
                    out[o.source] = run_session
        return out

    @property
    def perishable_lost(self) -> list[CaptureOutcome]:
        """Perishable failures in *this* run.

        Lost as of the run, which is all a run can know: a later capture can
        still hold the same session (a weekend capture holds Thursday). The
        run index is corrected by ``reconcile`` when that happens.
        """
        return [o for o in self.outcomes if not o.ok and o.perishable]

    @property
    def exit_code(self) -> int:
        """0 clean, 1 something failed, 2 perishable data was lost."""
        if self.perishable_lost:
            return 2
        return 1 if self.failed else 0

    def summary(self) -> dict[str, Any]:
        return {
            "capture_date": self.capture_date,
            "started_at": self.started_at,
            "finished_at": self.finished_at,
            "market_status": self.market_status,
            "requested": len(self.outcomes),
            "captured": self.captured,
            "failed": len(self.failed),
            "perishable_lost": [o.source for o in self.perishable_lost],
            "session": self.session,
            "sessions": self.sessions,
            "exit_code": self.exit_code,
            "outcomes": [o.summary() for o in self.outcomes],
            "notes": [
                "Captured without authentication. No credential was read.",
                "Perishable sources have no date parameter; a missed day is "
                "not recoverable.",
            ],
        }


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _row_count(payload: Any) -> int | None:
    """Best-effort row count, for the manifest only."""
    if not isinstance(payload, dict):
        return None
    data = payload.get("data")
    if isinstance(data, list):
        return len(data)
    if isinstance(data, dict) and isinstance(data.get("data"), list):
        return len(data["data"])
    return None


def write_capture(
    warehouse: Warehouse, capture_date: str, source: str, body: str
) -> Path:
    """Raw bytes, keyed by (date, source). Never overwritten (D1).

    The same bytes again are not written twice. Different bytes for a (date,
    source) already held are kept beside it as ``{source}.v2.json``, ``.v3`` ...
    so a retry can never replace an earlier capture.
    """
    directory = warehouse.raw / "daily" / capture_date
    directory.mkdir(parents=True, exist_ok=True)
    digest = hashlib.sha256(body.encode("utf-8")).hexdigest()
    path = directory / f"{source}.json"
    version = 1
    while path.exists():
        if hashlib.sha256(path.read_bytes()).hexdigest() == digest:
            return path
        version += 1
        path = directory / f"{source}.v{version}.json"
    path.write_text(body, encoding="utf-8")
    meta = directory / (f"{source}.meta.json" if version == 1 else f"{source}.v{version}.meta.json")
    meta.write_text(
        json.dumps(
            {
                "source": source,
                "capture_date": capture_date,
                "captured_at": _now(),
                "sha256": digest,
                "authenticated": False,
            },
            indent=1,
        ),
        encoding="utf-8",
    )
    return path


def capture_all(
    warehouse: Warehouse,
    fetch: Callable[..., tuple[int | None, str, str]],
    *,
    capture_date: date | None = None,
    sources: tuple[tuple[str, str], ...] | None = None,
) -> DailyRun:
    """Capture every source through an injected fetcher.

    ``fetch(url) -> (http_status, body, detail)``, called with
    ``json_body=`` for the sources in ``POST_BODIES``. Injected so the whole
    run is testable without a browser or a network.
    """
    day = (capture_date or datetime.now(timezone.utc).date()).isoformat()
    run = DailyRun(capture_date=day, started_at=_now())
    warehouse.ensure()

    for name, url in (sources or egx_sources()):
        perishable = name in PERISHABLE
        try:
            if name in POST_BODIES:
                http_status, body, detail = fetch(url, json_body=POST_BODIES[name](date.fromisoformat(day)))
            else:
                http_status, body, detail = fetch(url)
        except Exception as error:  # noqa: BLE001 - a dead source must not end the run
            run.outcomes.append(CaptureOutcome(
                source=name, status="error", detail=f"{type(error).__name__}: {error}",
                perishable=perishable))
            continue

        if is_block(http_status, body, detail):
            # Recorded for this source; the other sources are still asked.
            run.outcomes.append(CaptureOutcome(
                source=name, status="blocked", http_status=http_status,
                bytes_received=len(body.encode("utf-8")),
                detail=(detail or "EGX refused the request") + "; skipped",
                perishable=perishable))
            continue

        if http_status != 200 or not body:
            run.outcomes.append(CaptureOutcome(
                source=name, status="unreachable", http_status=http_status,
                detail=detail or f"HTTP {http_status}", perishable=perishable))
            continue

        try:
            payload = json.loads(body)
        except ValueError:
            # A WAF block arrives as HTTP 200 carrying HTML. Recording this as
            # success would turn a block into an empty market.
            run.outcomes.append(CaptureOutcome(
                source=name, status="invalid_response", http_status=http_status,
                bytes_received=len(body.encode("utf-8")),
                detail="body is not JSON — possibly a block page or an interstitial",
                perishable=perishable))
            continue

        path = write_capture(warehouse, day, name, body)
        session = session_of(name, payload)
        if name == "market-status":
            status = (payload.get("data") or {}).get("status")
            run.market_status = status

        run.outcomes.append(CaptureOutcome(
            source=name, status="ok", http_status=http_status,
            bytes_received=len(body.encode("utf-8")), rows=_row_count(payload),
            path=str(path), perishable=perishable, session=session))

    run.finished_at = _now()
    _write_manifest(warehouse, run)
    reconcile(warehouse)
    return run


def _write_manifest(warehouse: Warehouse, run: DailyRun) -> Path:
    warehouse.manifests.mkdir(parents=True, exist_ok=True)
    path = warehouse.manifests / f"daily_{run.capture_date}.json"
    path.write_text(json.dumps(run.summary(), indent=1), encoding="utf-8")

    # A rolling index, so "what did we miss" is one file read rather than a
    # directory scan.
    index_path = warehouse.manifests / "daily_index.json"
    try:
        index = json.loads(index_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        index = {}
    index[run.capture_date] = {
        "captured": run.captured,
        "failed": len(run.failed),
        "perishable_lost": [o.source for o in run.perishable_lost],
        "perishable_recovered": {},
        "session": run.session,
        "sessions": run.sessions,
        "market_status": run.market_status,
        "finished_at": run.finished_at,
    }
    index_path.write_text(json.dumps(index, indent=1, sort_keys=True), encoding="utf-8")
    return path


def _legacy_sessions(warehouse: Warehouse, day: str) -> dict[str, str]:
    """Sessions for an index entry written before they were recorded.

    Reads that day's perishable raw files once; ``reconcile`` then stores the
    result in the index so the files are never read again.
    """
    directory = warehouse.raw / "daily" / day
    found: dict[str, str] = {}
    for source in PERISHABLE:
        try:
            payload = json.loads((directory / f"{source}.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        session = session_of(source, payload)
        if session:
            found[source] = session
    run_session = next((found[s] for s in _SESSION_WITNESSES if s in found), None)
    if run_session:
        for source in PERISHABLE:
            if source not in found and (directory / f"{source}.json").exists():
                found[source] = run_session
    return found


def reconcile(warehouse: Warehouse) -> list[tuple[str, str, str]]:
    """Close perishable losses that another capture actually holds.

    For each day whose run lost a perishable source, the session that run
    observed is looked up; if any other capture holds that source for that
    session, the loss moves to ``perishable_recovered`` (source -> the
    capture date that holds it). A loss whose session cannot be named stays
    lost: nothing is assumed. Returns (day, source, recovered_in) triples.
    """
    index_path = warehouse.manifests / "daily_index.json"
    try:
        index = json.loads(index_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    if not isinstance(index, dict):
        return []

    changed = False
    for day, entry in index.items():
        if isinstance(entry, dict) and "sessions" not in entry:
            entry["sessions"] = _legacy_sessions(warehouse, day)
            entry.setdefault("session", next(
                (entry["sessions"][s] for s in _SESSION_WITNESSES if s in entry["sessions"]),
                None))
            entry.setdefault("perishable_recovered", {})
            changed = True

    holders: dict[tuple[str, str], str] = {}
    for day in sorted(index):
        entry = index[day]
        for source, session in (entry.get("sessions") or {}).items():
            holders.setdefault((source, session), day)

    recovered: list[tuple[str, str, str]] = []
    for day in sorted(index):
        entry = index[day]
        session = entry.get("session")
        lost = list(entry.get("perishable_lost") or [])
        if not lost or not session:
            continue
        still_lost = []
        for source in lost:
            holder = holders.get((source, session))
            if holder and holder != day:
                entry.setdefault("perishable_recovered", {})[source] = holder
                recovered.append((day, source, holder))
            else:
                still_lost.append(source)
        if still_lost != lost:
            entry["perishable_lost"] = still_lost
            _amend_day_manifest(warehouse, day, entry)
            changed = True

    if changed:
        index_path.write_text(json.dumps(index, indent=1, sort_keys=True), encoding="utf-8")
    return recovered


def _amend_day_manifest(warehouse: Warehouse, day: str, entry: dict[str, Any]) -> None:
    """Carry a recovery into that day's own manifest, keeping the original
    run record (outcomes, exit code) untouched as evidence."""
    path = warehouse.manifests / f"daily_{day}.json"
    try:
        manifest = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return
    manifest["perishable_lost"] = entry["perishable_lost"]
    manifest["perishable_recovered"] = entry.get("perishable_recovered", {})
    manifest["session"] = entry.get("session")
    path.write_text(json.dumps(manifest, indent=1), encoding="utf-8")


def missing_days(warehouse: Warehouse, since: date, until: date) -> list[str]:
    """Days in the window with no capture. Weekends included deliberately —
    EGX trades Sunday to Thursday, and a Friday with no file is expected,
    but this function reports facts and lets the caller judge."""
    index_path = warehouse.manifests / "daily_index.json"
    try:
        index = json.loads(index_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        index = {}
    out: list[str] = []
    current = since
    while current <= until:
        if current.isoformat() not in index:
            out.append(current.isoformat())
        current = date.fromordinal(current.toordinal() + 1)
    return out


# ---------------------------------------------------------------- D1: when a session is due

#: EGX trades Sunday to Thursday (Python weekday: Mon=0 ... Sun=6).
TRADING_WEEKDAYS = (6, 0, 1, 2, 3)
#: After this Cairo time on a trading day, market-watch holds that day's final session.
SESSION_FINAL = (15, 0)
#: A capture from this Cairo time still showing an earlier session means a holiday.
HOLIDAY_SETTLED = (17, 0)
#: From this Cairo time on a trading day, market-watch starts showing the new session.
SESSION_OPENS = (9, 30)


def read_index(warehouse: Warehouse) -> dict[str, Any]:
    try:
        index = json.loads((warehouse.manifests / "daily_index.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return index if isinstance(index, dict) else {}


def session_due(index: dict[str, Any], now: datetime) -> str | None:
    """The session the scheduled capture should hold now, or ``None`` if nothing is due.

    ``None`` while a session is trading (a capture then is intraday, not end of day),
    when the latest finished session's market-watch is already held, and when a
    market-watch captured after that session's close already exists (a holiday: EGX
    still showed the session before). Anything else is due, so a run missed at 17:30
    is made up by the next hourly run, up to the next session's open.
    """
    from zoneinfo import ZoneInfo

    cairo = ZoneInfo("Africa/Cairo")
    local = now.astimezone(cairo)
    hm = (local.hour, local.minute)
    if local.weekday() in TRADING_WEEKDAYS and SESSION_OPENS <= hm < SESSION_FINAL:
        return None
    day = local.date()
    while day.weekday() not in TRADING_WEEKDAYS or (
            day == local.date() and hm < SESSION_FINAL):
        day -= timedelta(days=1)
    # EGX writes the final market-watch at about 15:35; only a capture from 17:00 on that
    # still shows an earlier session is taken as a holiday.
    settled = datetime(day.year, day.month, day.day, *HOLIDAY_SETTLED, tzinfo=cairo)
    for entry in index.values():
        if not isinstance(entry, dict):
            continue
        held = (entry.get("sessions") or {}).get("market-watch")
        if held == day.isoformat():
            return None
        finished = entry.get("finished_at")
        if held and finished:
            try:
                if datetime.fromisoformat(str(finished)) >= settled:
                    return None        # captured after the close: that was the session (holiday)
            except ValueError:
                pass
    return day.isoformat()

