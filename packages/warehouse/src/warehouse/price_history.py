"""Per-security daily price history from EGX's own ``price-volume-points``.

**What the endpoint is.** For one ISIN and a look-back in days, it returns
every session's close and traded volume. Measured 2026-10-09: COMI reaches
back to **2005-07-10** (5,097 sessions) with a 12,000-day window, in one
unpaginated response; USD-quoted and barely-traded securities work the same
way. It is public, needs no credential, and answers plain HTTP.

**What it is not.** It is **raw**: each bonus issue is a visible step on its
ex-date (COMI shows four such double-digit one-session falls). That is the right
property for a system of record, and the wrong one to consume as returns.
Every row is therefore stored with ``price_basis = "raw_unadjusted"``, and the
schema refuses a row without it (ADR 0045). It is also **close and volume
only** -- no open, high or low -- and those stay null rather than being
fabricated from the close.

**How a backfill behaves.**

* One security at a time. Memory holds one response, never the universe.
* Each security is fetched, kept raw (gzipped), parsed, validated and written
  to its own bronze file atomically. A failure is recorded for that security
  and the run moves on; one bad response never ends a run.
* Resumable: a checkpoint records what is done, and a re-run the same day
  skips it unless ``refresh`` is asked for.
* **Identity is checked, not assumed.** Every returned row must carry the ISIN
  that was asked for. An endpoint that answered for a different security
  would otherwise write one company's history under another's name.
* Paced at ``egx_http.MIN_INTERVAL``. Being thorough is not a reason to be
  heavy on someone else's server.
"""

from __future__ import annotations

import gzip
import hashlib
import json
import uuid
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable, Iterable

from warehouse.layout import Warehouse

__all__ = [
    "DEFAULT_LOOKBACK_DAYS",
    "BackfillRun",
    "SecurityFetch",
    "backfill",
    "build_silver_daily_prices",
    "parse_price_points",
    "last_refusals",
    "price_url",
]

BETA = "https://beta.egx.com.eg"
SOURCE_NAME = "EGX BFF price-volume-points"
PRICE_BASIS = "raw_unadjusted"

#: Consecutive failures after which a backfill stops on its own. A server
#: that has failed three times running is struggling or refusing; carrying on
#: is the opposite of polite.
MAX_CONSECUTIVE_FAILURES = 3

#: Days back from today. EGX's archive begins in 2005; 12,000 days reaches
#: past it, so the response is the whole archive rather than a window of it.
DEFAULT_LOOKBACK_DAYS = 12_000

#: A security EGX refused is not asked for again for this many days, and after
#: that it waits at the back of the queue. Observed 2026-10-09..11-04: the
#: refusal page came back for OLFI's URL on seven nights out of seven, at the
#: 12th request of a day as readily as the 21st, while other securities
#: answered. Asked first every night (held stocks lead the queue), one refused
#: URL ended every night's collection before any other security was asked.
#: The refusal still ends the night (ADR 0046); only the order changes.
REFUSAL_COOLDOWN_DAYS = 7

#: The windows tried, longest first, when EGX answers ``Server Error: 500``.
#: Measured 2026-10-29 (``EGX_ENDPOINT_INVENTORY.md``, "window probe"): the 500
#: means the window starts before the security's first session -- GOUR answers
#: 264 days (first row 2026-02-10, its listing) and refuses 270. It is EGX's
#: answer for a young security, not a refusal, and a shorter window is a valid
#: request, not a workaround.
WINDOW_LADDER = (3_650, 1_825, 900, 450, 225, 110, 60)

#: Kept for the record of the 2026-10-09 behaviour; the first rung of the ladder.
FALLBACK_LOOKBACK_DAYS = WINDOW_LADDER[0]

#: A first row this many days or more after the window start means the window
#: already reaches past the listing: the history is complete. Wide enough for
#: EGX's longest holiday closures.
COMPLETE_SLACK_DAYS = 10

#: Once one window answers and a longer one does not, the first session lies
#: between them. Bisect at most this many times, and stop when the gap is this
#: narrow: a young security needs every session it has for a 200-day test.
REFINE_STEPS = 10
REFINE_PRECISION_DAYS = 4

#: EGX's archive begins here (COMI, measured 2026-10-09). No bisection looks
#: further back than this.
ARCHIVE_START = date(2005, 7, 10)

Fetch = Callable[[str], tuple[int | None, str, str]]


def price_url(isin: str, lookback_days: int = DEFAULT_LOOKBACK_DAYS) -> str:
    return f"{BETA}/api/bff/egx/price-volume-points?isin={isin}&date={lookback_days}"


def parse_price_points(body: str, isin: str) -> tuple[list[dict[str, Any]], str | None]:
    """``(rows, problem)``. A non-empty problem means: write nothing.

    Pure and polars-free, so every rejection path is testable on a string.
    """
    try:
        document = json.loads(body)
    except ValueError:
        return [], "body is not JSON -- possibly a block page"
    if not isinstance(document, dict):
        return [], "body is JSON but not an object"
    if document.get("success") is False:
        return [], f"endpoint reported failure: {document.get('message')!r}"
    data = document.get("data")
    if not isinstance(data, list):
        return [], "no row list under 'data'"

    total = document.get("totalCount")
    if isinstance(total, int) and total != len(data):
        # The endpoint has never paginated in testing. If it starts, a
        # silently-truncated history must not pass for a complete one.
        return [], f"incomplete: totalCount {total} but {len(data)} rows returned"

    rows: list[dict[str, Any]] = []
    for item in data:
        if not isinstance(item, dict):
            return [], "a row is not an object"
        returned = item.get("isinCode")
        if returned != isin:
            return [], f"identity mismatch: asked for {isin}, row carries {returned!r}"
        trade_date = str(item.get("tradeDate") or "")[:10]
        try:
            day = date.fromisoformat(trade_date)
        except ValueError:
            return [], f"unparseable tradeDate {item.get('tradeDate')!r}"
        rows.append({
            "trade_date": day,
            "close": item.get("closePrice"),
            "volume": item.get("tradeVolume"),
        })
    return rows, None


@dataclass(frozen=True)
class SecurityFetch:
    """What happened for one security. A failure is data, not an exception."""

    isin: str
    status: str
    http_status: int | None = None
    rows: int = 0
    first_date: str | None = None
    last_date: str | None = None
    detail: str = ""
    blocked: bool = False

    @property
    def ok(self) -> bool:
        return self.status in ("ok", "already_done", "already_held")

    def summary(self) -> dict[str, object]:
        return {
            "isin": self.isin, "status": self.status,
            "http_status": self.http_status, "rows": self.rows,
            "first_date": self.first_date, "last_date": self.last_date,
            "detail": self.detail,
        }


@dataclass
class BackfillRun:
    run_date: str
    run_id: str
    started_at: str
    outcomes: list[SecurityFetch] = field(default_factory=list)
    finished_at: str | None = None
    silver_rows: int | None = None
    stopped_reason: str | None = None

    @property
    def failed(self) -> list[SecurityFetch]:
        return [o for o in self.outcomes if not o.ok]

    @property
    def exit_code(self) -> int:
        if self.stopped_reason:
            return 2
        return 1 if self.failed else 0

    def summary(self) -> dict[str, object]:
        return {
            "run_date": self.run_date, "run_id": self.run_id,
            "started_at": self.started_at, "finished_at": self.finished_at,
            "requested": len(self.outcomes),
            "fetched": sum(1 for o in self.outcomes if o.status == "ok"),
            "already_done": sum(1 for o in self.outcomes if o.status == "already_done"),
            "already_held": sum(1 for o in self.outcomes if o.status == "already_held"),
            "failed": len(self.failed),
            "silver_rows": self.silver_rows,
            "stopped_reason": self.stopped_reason,
            "outcomes": [o.summary() for o in self.outcomes],
        }


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _checkpoint_path(warehouse: Warehouse, run_date: str) -> Path:
    return warehouse.checkpoints / f"price_backfill_{run_date}.json"


def _read_checkpoint(path: Path) -> set[str]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return set()
    return set(value.get("done", [])) if isinstance(value, dict) else set()


def _write_checkpoint(path: Path, done: set[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".json.tmp")
    temporary.write_text(json.dumps({"done": sorted(done)}, indent=1), encoding="utf-8")
    temporary.replace(path)


def _write_raw(warehouse: Warehouse, run_date: str, isin: str, url: str,
               http_status: int | None, body: str) -> Path:
    path = warehouse.raw_price_history(run_date, isin)
    path.parent.mkdir(parents=True, exist_ok=True)
    encoded = body.encode("utf-8")
    temporary = path.with_suffix(".tmp")
    temporary.write_bytes(gzip.compress(encoded, compresslevel=6))
    temporary.replace(path)
    path.with_name(f"{isin}.meta.json").write_text(json.dumps({
        "isin": isin, "url": url, "http_status": http_status,
        "fetched_at": _now(), "bytes": len(encoded),
        "sha256": hashlib.sha256(encoded).hexdigest(),
        "authenticated": False,
    }, indent=1), encoding="utf-8")
    return path


def _write_refusal(warehouse: Warehouse, run_date: str, isin: str, url: str,
                   http_status: int | None, body: str, detail: str) -> None:
    """Keep what EGX said when it refused. It is the only evidence of the
    block's shape, and the next decision about collection depends on it."""
    folder = warehouse.raw_price_history(run_date, isin).parent
    folder.mkdir(parents=True, exist_ok=True)
    (folder / f"{isin}.refusal.json").write_text(json.dumps({
        "isin": isin, "url": url, "http_status": http_status, "detail": detail,
        "observed_at": _now(), "body_head": body[:4000],
    }, indent=1), encoding="utf-8")


def last_refusals(warehouse: Warehouse) -> dict[str, date]:
    """Each security's most recent refusal, from the evidence ``_write_refusal`` keeps."""
    out: dict[str, date] = {}
    for path in (warehouse.raw / "bff" / "egx" / "price-volume-points").glob("*/*.refusal.json"):
        try:
            day = date.fromisoformat(path.parent.name)
        except ValueError:
            continue
        isin = path.name.removesuffix(".refusal.json")
        out[isin] = max(day, out.get(isin, day))
    return out


def _refusals_last(warehouse: Warehouse, securities: Iterable[tuple[str, str | None]], run_date: str
                   ) -> tuple[list[tuple[str, str | None]], dict[str, date]]:
    """The queue with every refused security at the back, and those still cooling down."""
    refused = last_refusals(warehouse)
    today = date.fromisoformat(run_date)
    cooling = {i: d for i, d in refused.items() if (today - d).days < REFUSAL_COOLDOWN_DAYS}
    queue = list(securities)
    return [q for q in queue if q[0] not in refused] + [q for q in queue if q[0] in refused], cooling


def _write_bronze(warehouse: Warehouse, isin: str, currency: str | None,
                  rows: list[dict[str, Any]], run_id: str) -> tuple[str, str]:
    import polars as pl

    from warehouse.validation.price_schemas import validate_daily_prices

    frame = pl.DataFrame(
        {
            "isin": [isin] * len(rows),
            "trade_date": [r["trade_date"] for r in rows],
            "open": [None] * len(rows),
            "high": [None] * len(rows),
            "low": [None] * len(rows),
            "close": [r["close"] for r in rows],
            "volume": [r["volume"] for r in rows],
            "value": [None] * len(rows),
            "trades": [None] * len(rows),
            "price_basis": [PRICE_BASIS] * len(rows),
            "currency": [currency] * len(rows),
            "source": [SOURCE_NAME] * len(rows),
            "ingestion_run_id": [run_id] * len(rows),
        },
        schema={
            "isin": pl.Utf8, "trade_date": pl.Date,
            "open": pl.Float64, "high": pl.Float64, "low": pl.Float64,
            "close": pl.Float64, "volume": pl.Float64,
            "value": pl.Float64, "trades": pl.Float64,
            "price_basis": pl.Utf8, "currency": pl.Utf8,
            "source": pl.Utf8, "ingestion_run_id": pl.Utf8,
        },
    ).sort("trade_date")
    validated = validate_daily_prices(frame)

    target = warehouse.bronze_egx_prices(isin)
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = target.with_suffix(".parquet.tmp")
    validated.write_parquet(temporary)
    temporary.replace(target)
    dates = validated["trade_date"]
    return str(dates.min()), str(dates.max())


def _window_too_long(outcome: SecurityFetch) -> bool:
    return outcome.status == "rejected" and "Server Error" in outcome.detail


def _reaches_listing(outcome: SecurityFetch, run_date: str, days: int) -> bool:
    """True when the first row lies clearly after the window start: the security
    is younger than the window, so nothing older exists to ask for."""
    if not outcome.first_date:
        return False
    start = date.fromisoformat(run_date) - timedelta(days=days)
    return (date.fromisoformat(outcome.first_date) - start).days >= COMPLETE_SLACK_DAYS


def fetch_one(warehouse: Warehouse, fetch: Fetch, isin: str, currency: str | None,
              run_date: str, run_id: str, lookback_days: int,
              room: Callable[[], bool] | None = None) -> SecurityFetch:
    """Fetch, keep raw, parse, validate, write. Never raises.

    A ``Server Error: 500`` means the window starts before the security's first
    session, so the window steps down ``WINDOW_LADDER`` until one answers. If
    the answer starts at the window's edge, older sessions may exist below the
    window that failed: the gap is bisected (``REFINE_STEPS``) and the longest
    window that answers is kept. Nothing else is retried. ``room()`` is asked
    before every request after the first; when it says no, the best answer so
    far stands.
    """
    def ask(days: int) -> SecurityFetch:
        return _fetch_one(warehouse, fetch, isin, currency, run_date, run_id, days)

    outcome = ask(lookback_days)
    failed_at: int | None = None
    days = lookback_days
    for rung in (r for r in WINDOW_LADDER if r < lookback_days):
        if not _window_too_long(outcome):
            break
        if room is not None and not room():
            return _with(outcome, "the daily EGX budget ended the step-down; resume tomorrow")
        failed_at, days = days, rung
        outcome = ask(days)
    if failed_at is None:
        return outcome
    if _window_too_long(outcome):
        return _with(outcome, f"no window answered, down to {days} days "
                              "(suspended, or no trades in that time?)")
    if outcome.status != "ok" or _reaches_listing(outcome, run_date, days):
        return _with(outcome, f"{failed_at} days is before its first session; "
                              f"{days} days holds its whole history")

    best, good = outcome, days
    failed_at = min(failed_at, (date.fromisoformat(run_date) - ARCHIVE_START).days)
    for _ in range(REFINE_STEPS):
        if failed_at - good <= REFINE_PRECISION_DAYS or (room is not None and not room()):
            break
        middle = (good + failed_at) // 2
        tried = ask(middle)
        if tried.status == "ok":
            best, good = tried, middle
            if _reaches_listing(tried, run_date, middle):
                failed_at = good
                break
        elif _window_too_long(tried):
            failed_at = middle
        else:
            break
    if _reaches_listing(best, run_date, good):
        return _with(best, f"{failed_at} days is before its first session; "
                           f"{good} days holds its whole history")
    if failed_at - good <= REFINE_PRECISION_DAYS:
        return _with(best, f"history starts {best.first_date}: {good} days answers, "
                           f"{failed_at} days does not")
    return _with(best, f"history before {best.first_date} is unconfirmed: {good} days "
                       f"answers, {failed_at} days does not")


def _with(outcome: SecurityFetch, detail: str) -> SecurityFetch:
    return SecurityFetch(outcome.isin, outcome.status, outcome.http_status, outcome.rows,
                         outcome.first_date, outcome.last_date,
                         detail=detail if not outcome.detail or outcome.status == "ok"
                         else f"{outcome.detail}; {detail}",
                         blocked=outcome.blocked)


def _fetch_one(warehouse: Warehouse, fetch: Fetch, isin: str, currency: str | None,
               run_date: str, run_id: str, lookback_days: int) -> SecurityFetch:
    url = price_url(isin, lookback_days)
    try:
        http_status, body, detail = fetch(url)
    except Exception as error:  # noqa: BLE001 - one dead request must not end a run
        return SecurityFetch(isin, "error", detail=f"{type(error).__name__}: {error}")
    from warehouse.egx_http import is_block

    blocked = is_block(http_status, body, detail)
    if blocked:
        _write_refusal(warehouse, run_date, isin, url, http_status, body, detail)
    if http_status != 200 or not body:
        return SecurityFetch(isin, "blocked" if blocked else "unreachable", http_status,
                             detail=detail or f"HTTP {http_status}", blocked=blocked)

    rows, problem = parse_price_points(body, isin)
    if problem and problem.startswith("body is not JSON"):
        return SecurityFetch(isin, "blocked", http_status, detail=problem, blocked=True)
    # Kept even when rejected: a truncated or mislabelled response is
    # evidence about the endpoint, and the only copy of it. A window that
    # starts before the listing is the exception: its answer is a fixed
    # two-field error, and writing it would replace the raw copy of a
    # longer window that answered in the same step-down.
    if not (problem and "Server Error" in problem):
        _write_raw(warehouse, run_date, isin, url, http_status, body)
    if problem:
        return SecurityFetch(isin, "rejected", http_status, detail=problem)
    if not rows:
        return SecurityFetch(isin, "empty", http_status,
                             detail="the endpoint returned no sessions for this ISIN")
    try:
        first, last = _write_bronze(warehouse, isin, currency, rows, run_id)
    except AssertionError as error:
        return SecurityFetch(isin, "schema_error", http_status, len(rows),
                             detail=str(error)[:300])
    return SecurityFetch(isin, "ok", http_status, len(rows), first, last)


def backfill(
    warehouse: Warehouse,
    fetch: Fetch,
    securities: Iterable[tuple[str, str | None]],
    *,
    run_date: str | None = None,
    lookback_days: int = DEFAULT_LOOKBACK_DAYS,
    refresh: bool = False,
    run_id: str | None = None,
    on_progress: Callable[[int, SecurityFetch], None] | None = None,
    skip_held: bool = False,
    ledger: Any = None,
    budget: int | None = None,
) -> BackfillRun:
    """Fetch every ``(isin, currency)`` and rebuild silver from bronze.

    ``fetch(url) -> (http_status, body, detail)`` is injected, so the whole
    run is testable with no network.

    ``skip_held`` resumes across days: a security whose bronze history
    already exists is not asked for again (``already_held``). ``ledger`` and
    ``budget`` bound the *combined* requests of every OMIE job today: before
    each security, if two more requests would pass the budget, the run stops
    and says so; inside a step-down every further request is checked again.

    A security refused before is asked after every other security. A refusal is
    recorded for that security and the run goes on.
    """
    run_date = run_date or datetime.now(timezone.utc).date().isoformat()
    run = BackfillRun(run_date=run_date, run_id=run_id or uuid.uuid4().hex[:12],
                      started_at=_now())
    warehouse.ensure()
    checkpoint = _checkpoint_path(warehouse, run_date)
    done = _read_checkpoint(checkpoint)

    def room() -> bool:
        return ledger is None or budget is None or ledger.today() + 1 <= budget

    securities, _ = _refusals_last(warehouse, securities, run_date)
    consecutive_failures = 0
    for position, (isin, currency) in enumerate(securities, start=1):
        if skip_held and not refresh and warehouse.bronze_egx_prices(isin).exists():
            run.outcomes.append(SecurityFetch(isin, "already_held",
                                              detail="history already held; pass refresh to re-fetch"))
            if on_progress:
                on_progress(position, run.outcomes[-1])
            continue
        if ledger is not None and budget is not None and ledger.today() + 2 > budget:
            run.stopped_reason = (f"daily EGX request budget reached ({ledger.today()} of {budget} "
                                  "today, all OMIE jobs combined); resume tomorrow")
            break
        if not refresh and isin in done and warehouse.bronze_egx_prices(isin).exists():
            outcome = SecurityFetch(isin, "already_done",
                                    detail="in today's checkpoint; pass refresh to re-fetch")
        else:
            outcome = fetch_one(warehouse, fetch, isin, currency, run_date,
                                run.run_id, lookback_days, room=room)
            if outcome.status == "ok":
                done.add(isin)
                _write_checkpoint(checkpoint, done)
                consecutive_failures = 0
            elif not outcome.blocked and not _window_too_long(outcome):
                # A server that answers "before its first session" for every
                # window is answering; only silence and garbage count here.
                consecutive_failures += 1
        run.outcomes.append(outcome)
        if on_progress:
            on_progress(position, outcome)

        # A refusal is recorded on that security's outcome; the run goes on.
        if consecutive_failures >= MAX_CONSECUTIVE_FAILURES:
            run.stopped_reason = (f"{consecutive_failures} consecutive failures; "
                                  "stopped rather than keep asking a struggling server")
            break

    if any(warehouse.bronze_egx_prices(o.isin).exists() for o in run.outcomes):
        run.silver_rows = build_silver_daily_prices(warehouse, run.run_id)
    run.finished_at = _now()
    _write_run_log(warehouse, run)
    return run


def _write_run_log(warehouse: Warehouse, run: BackfillRun) -> Path:
    warehouse.manifests.mkdir(parents=True, exist_ok=True)
    path = warehouse.manifests / f"price_backfill_{run.run_date}.json"
    path.write_text(json.dumps(run.summary(), indent=1), encoding="utf-8")
    return path


def build_silver_daily_prices(warehouse: Warehouse, run_id: str | None = None) -> int:
    """Union every bronze security file into ``silver_daily_prices``.

    Always rebuilt from bronze, so silver is a pure function of what was
    collected and a re-fetched security replaces its own rows only.
    """
    import polars as pl

    from warehouse.manifest import DatasetManifest, now_iso
    from warehouse.validation.price_schemas import validate_daily_prices

    parts = sorted((warehouse.bronze / "prices" / "source=egx_bff").glob("isin=*/data.parquet"))
    if not parts:
        raise FileNotFoundError("no bronze price files; run a backfill first")
    frame = pl.concat([pl.read_parquet(p) for p in parts]).sort(["isin", "trade_date"])
    validated = validate_daily_prices(frame)

    target = warehouse.silver_daily_prices()
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = target.with_suffix(".parquet.tmp")
    validated.write_parquet(temporary)
    temporary.replace(target)

    dates = validated["trade_date"]
    usd = validated.filter(pl.col("currency") == "USD")["isin"].n_unique()
    DatasetManifest(
        dataset="daily_prices_egx",
        source=SOURCE_NAME,
        layer="silver",
        path=str(target),
        rows=validated.height,
        validated=True,
        ingestion_run_id=run_id or "rebuild",
        collected_at=now_iso(),
        first_date=str(dates.min()),
        last_date=str(dates.max()),
        duplicates=0,
        columns=tuple(validated.columns),
        notes=(
            f"{validated['isin'].n_unique()} securities.",
            "RAW, UNADJUSTED: bonus issues and splits appear as steps on the "
            "ex-date. Do not compute returns from this table without applying "
            "a corporate-action set (ADR 0045).",
            "Close and volume only. open, high, low, value and trades are null "
            "because the source does not publish them, not because they were lost.",
            f"{usd} securities are quoted in USD; see the currency column.",
            "Rows appear only for sessions the endpoint lists, observed to be "
            "the sessions a security traded (NDRL: 88 rows in ten years). A "
            "missing date is therefore not evidence of a collection gap.",
            "Universe is today's listing: survivor-biased (ADR 0041).",
        ),
    ).write(warehouse.manifests)
    return validated.height
