"""The News Catcher: poll permitted sources, record what is new, report health.

**Feeds only.** A source with no known feed is reported ``no_feed`` and not
fetched.

**Politeness.** One request at a time per source, ``min_interval_s`` between
requests (the injected ``sleep``), and bounded retries with exponential
backoff — only for transient failures (timeouts, 5xx).

**A refusal is recorded and skipped.** 401/403/429, a firewall page or a
connection reset is recorded as ``blocked`` for that request and the source's
next request is still made. The block test mirrors
``warehouse.egx_http.is_block`` without importing the warehouse stack.
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Callable, Protocol

from news.model import ItemDraft, NewsSource, SourceKind, Verdict
from news.parse_egx import parse_news_search, request_body
from news.parse_rss import MalformedFeed, parse_feed
from news.store import NewsStore

__all__ = ["Catcher", "Fetch", "Request", "Response", "SourceHealth", "SourceRun", "is_block",
           "missing_data_report"]

BLOCK_STATUSES = {401, 403, 429}
BLOCK_MARKERS = (b"Request Rejected", b"Access Denied", b"Attention Required")


@dataclass(frozen=True)
class Request:
    method: str
    url: str
    json_body: dict[str, Any] | None = None


@dataclass(frozen=True)
class Response:
    status: int | None
    body: bytes
    detail: str = ""


class Fetch(Protocol):
    def __call__(self, request: Request) -> Response: ...


def is_block(response: Response) -> bool:
    if response.status in BLOCK_STATUSES:
        return True
    if "ConnectionReset" in response.detail or "Connection reset" in response.detail:
        return True
    return any(marker in response.body[:4096] for marker in BLOCK_MARKERS)


def _transient(response: Response) -> bool:
    return response.status is None or (response.status is not None and response.status >= 500)


@dataclass
class SourceRun:
    source: str
    status: str                 # ok | blocked | failed | no_feed | malformed
    requests: int = 0
    new: int = 0
    updated: int = 0
    unchanged: int = 0
    skipped_rows: int = 0
    detail: str = ""


@dataclass
class SourceHealth:
    source: str
    last_attempt: str | None = None
    last_success: str | None = None
    last_new_item: str | None = None
    consecutive_failures: int = 0
    last_status: str | None = None
    last_error: str = ""
    items_total: int = 0


@dataclass
class Catcher:
    sources: list[NewsSource]
    fetch: Fetch
    store: NewsStore
    clock: Callable[[], datetime]
    sleep: Callable[[float], None]
    health_path: Path
    retries: int = 2
    egx_pages: int = 1
    egx_date_from: str | None = None
    egx_date_to: str | None = None
    health: dict[str, SourceHealth] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if self.health_path.exists():
            raw = json.loads(self.health_path.read_text(encoding="utf-8"))
            self.health = {k: SourceHealth(**v) for k, v in raw.items()}

    def _requests(self, source: NewsSource) -> list[Request]:
        if source.kind is SourceKind.EGX_BFF:
            return [Request("POST", source.url, request_body(
                page, date_from=self.egx_date_from, date_to=self.egx_date_to))
                for page in range(1, self.egx_pages + 1)]
        return [Request("GET", source.url)]

    def _parse(self, source: NewsSource, response: Response) -> tuple[list[ItemDraft], int]:
        if source.kind is SourceKind.EGX_BFF:
            payload = json.loads(response.body.decode("utf-8"))
            rows = payload.get("data") if isinstance(payload, dict) else None
            total = len(rows) if isinstance(rows, list) else 0
            drafts = parse_news_search(payload)
            return drafts, total - len(drafts)
        return parse_feed(response.body, keep_body=source.verdict is Verdict.COLLECT_FULLTEXT), 0

    def _get(self, request: Request, run: SourceRun, source: NewsSource) -> Response:
        response = Response(None, b"", "not attempted")
        for attempt in range(self.retries + 1):
            if run.requests:
                # Politeness between requests; on a retry, back off: 1x, 2x, 4x ...
                self.sleep(source.min_interval_s * (2 ** (attempt - 1) if attempt else 1))
            run.requests += 1
            try:
                response = self.fetch(request)
            except Exception as error:  # noqa: BLE001 - a dead source is data, not a crash
                response = Response(None, b"", f"{type(error).__name__}: {error}")
            if is_block(response) or not _transient(response):
                return response
        return response

    def run_source(self, source: NewsSource) -> SourceRun:
        run = SourceRun(source.name, "ok")
        health = self.health.setdefault(source.name, SourceHealth(source.name))
        now = self.clock()
        health.last_attempt = now.isoformat()
        if not source.feed:
            run.status, run.detail = "no_feed", "only a home page is known"
            health.last_status = run.status
            return run
        for request in self._requests(source):
            response = self._get(request, run, source)
            if is_block(response):
                run.status, run.detail = "blocked", response.detail or f"HTTP {response.status}"
                continue
            if response.status != 200:
                run.status, run.detail = "failed", response.detail or f"HTTP {response.status}"
                break
            try:
                drafts, skipped = self._parse(source, response)
            except (MalformedFeed, ValueError) as error:
                run.status, run.detail = "malformed", str(error)[:200]
                break
            run.skipped_rows += skipped
            result = self.store.record(source, drafts, self.clock())
            run.new += len(result.new)
            run.updated += len(result.updated)
            run.unchanged += result.unchanged
        health.last_status = run.status
        if run.status == "ok":
            health.last_success, health.consecutive_failures, health.last_error = now.isoformat(), 0, ""
            if run.new:
                health.last_new_item = now.isoformat()
            health.items_total += run.new
        else:
            health.consecutive_failures += 1
            health.last_error = run.detail
        return run

    def run(self) -> list[SourceRun]:
        """Every source once. A blocked or failed source never stops the others."""
        runs = [self.run_source(source) for source in self.sources]
        self.health_path.parent.mkdir(parents=True, exist_ok=True)
        self.health_path.write_text(json.dumps({k: asdict(v) for k, v in self.health.items()},
                                               indent=1, sort_keys=True), encoding="utf-8")
        return runs


def missing_data_report(sources: list[NewsSource], health: dict[str, SourceHealth],
                        now: datetime, *, stale_after: timedelta = timedelta(days=2)) -> list[dict[str, Any]]:
    """Per source: is it permitted, when did it last succeed, is it overdue
    for new items given its expected cadence? Facts only; no judgement on why."""
    rows: list[dict[str, Any]] = []
    for source in sources:
        h = health.get(source.name, SourceHealth(source.name))
        flags: list[str] = []
        if not source.feed:
            flags.append("not collected: no feed known")
        else:
            if h.last_success is None:
                flags.append("never succeeded")
            elif now - datetime.fromisoformat(h.last_success) > stale_after:
                flags.append("no successful capture within the staleness window")
            if h.consecutive_failures:
                flags.append(f"{h.consecutive_failures} consecutive failure(s): {h.last_error}")
            if source.expected_items_per_day and h.last_new_item:
                quiet = now - datetime.fromisoformat(h.last_new_item)
                if quiet > timedelta(days=3 / source.expected_items_per_day):
                    flags.append(f"no new item for {quiet.days} day(s) against an expected "
                                 f"{source.expected_items_per_day:g}/day")
        rows.append({"source": source.name, "verdict": source.verdict.value,
                     "last_success": h.last_success, "items_total": h.items_total, "flags": flags})
    return rows
