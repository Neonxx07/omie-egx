"""The lightest possible fetcher for the EGX BFF: stdlib only, no browser.

**Why this replaced a browser.** The daily job originally drove headless
Chromium, because `EGX_DATA_DISCOVERY.md` recorded that direct HTTP was
WAF-rejected and "everything succeeded only from inside a real Playwright
session". That was measured during Phase 0 and is no longer true: on
2026-10-08 all eight endpoints returned `200` with valid JSON to a plain
`urllib` request carrying a descriptive User-Agent.

The difference is not small. A Chromium launch costs hundreds of megabytes of
resident memory and seconds of CPU to render nothing, for the sake of eight
JSON documents totalling ~220 KB. This module does the same work in a few
megabytes and under five seconds, with no dependency outside the standard
library.

**A block is recorded, not a stop.** If the appliance rejects a request, the
run records it for that item and goes on to the next.

**Politeness is not the same as speed.** The floor between requests is kept
deliberately — being light on *our* machine is no excuse for being heavy on
someone else's server.
"""

from __future__ import annotations

import fcntl
import gzip
import json
import os
import time
import urllib.error
import urllib.request
from datetime import date
from pathlib import Path
from typing import Any, TextIO

USER_AGENT = (
    "OMIE-egxdata/0.1 (Egyptian market microstructure research; "
    "contact: set OMIE_CONTACT)"
)

HEADERS = {
    "User-Agent": USER_AGENT,
    "Accept": "application/json",
    "Accept-Encoding": "gzip",
    "x-egx-bff-request": "1",
}

#: Seconds between requests. Eight endpoints at three seconds is ~24 seconds
#: of mostly-idle waiting, which costs nothing and keeps the request rate far
#: below anything that could burden the host.
MIN_INTERVAL = 3.0

#: Cap on a response we will hold in memory. market-watch is ~210 KB; a
#: multi-megabyte body would mean the endpoint changed, and streaming it into
#: RAM unbounded is how a small job becomes a memory incident.
MAX_BYTES = 32 * 1024 * 1024


#: HTTP statuses that mean "stop asking", not "try again".
BLOCK_STATUSES = frozenset({401, 403, 429})


def is_block(http_status: int | None, body: str, detail: str) -> bool:
    """Did EGX refuse us? A refused item is recorded and skipped.

    Three signatures, each observed or documented on EGX's hosts: an explicit
    refusal status; an HTTP 200 carrying an HTML rejection page instead of
    JSON; and a TCP reset, which is how the F5 appliance refuses
    (ADR 0039). A timeout is *not* a block -- it is recorded and the
    consecutive-failure limit handles a server that is struggling.
    """
    if http_status in BLOCK_STATUSES:
        return True
    if http_status == 200 and body and not body.lstrip().startswith(("{", "[")):
        return True
    return "ConnectionReset" in detail or "Connection reset" in detail


class HttpFetcher:
    """One connection-less fetcher. Holds no state but a pacing clock.

    Shaped like ``BrowserFetcher`` -- same ``fetch`` signature, usable as a
    context manager -- so the daily job can switch between them without
    knowing which it has.
    """

    def __init__(self, *, min_interval: float = MIN_INTERVAL, timeout: float = 45.0,
                 ledger: "RequestLedger | None" = None) -> None:
        self._min_interval = min_interval
        self._timeout = timeout
        self._last = 0.0
        self._ledger = ledger

    def __enter__(self) -> "HttpFetcher":
        return self

    def __exit__(self, *exc: object) -> None:
        """Nothing to tear down. That is the point."""
        return None

    def _pace(self) -> None:
        gap = self._min_interval - (time.monotonic() - self._last)
        if gap > 0:
            time.sleep(gap)
        self._last = time.monotonic()

    def fetch(self, url: str, *, json_body: dict[str, object] | None = None) -> tuple[int | None, str, str]:
        """``(http_status, body, detail)``. Never raises for a bad response.

        ``json_body`` makes it a POST with that JSON, for the few BFF endpoints
        the site itself queries that way. Same identity, same headers otherwise:
        no Referer or other browser-only header is added (ADR 0046).
        """
        self._pace()
        if self._ledger is not None:
            self._ledger.add(1)
        headers = dict(HEADERS)
        data = None
        if json_body is not None:
            data = json.dumps(json_body).encode("utf-8")
            headers["Content-Type"] = "application/json"
        request = urllib.request.Request(url, data=data, headers=headers)
        try:
            with urllib.request.urlopen(request, timeout=self._timeout) as response:
                raw = response.read(MAX_BYTES + 1)
                if len(raw) > MAX_BYTES:
                    return (
                        response.status, "",
                        f"response exceeds {MAX_BYTES} bytes; refusing to buffer it",
                    )
                if response.headers.get("Content-Encoding") == "gzip":
                    raw = gzip.decompress(raw)
                return response.status, raw.decode("utf-8", "replace"), ""
        except urllib.error.HTTPError as error:
            body = ""
            try:
                if error.fp is not None:
                    body = error.read(8192).decode("utf-8", "replace")
            except Exception:  # noqa: BLE001 - the status is what matters
                pass
            return error.code, body, f"HTTP {error.code}"
        except Exception as error:  # noqa: BLE001 - a transport failure is a status
            return None, "", f"{type(error).__name__}: {str(error)[:160]}"


# ---------------------------------------------------------------- coordination
# The daily collector and the price backfill talk to the same server. They
# share one lock, so they never run at once, and one request ledger, so their
# *combined* requests per day stay bounded. Both live in the staging root,
# which the scheduled job (outside ~/Documents, see staging.py) and a terminal
# run can both reach.

#: Combined EGX requests per local calendar day, across every OMIE job. EGX
#: has refused a run after ~25 requests at 3 s pacing; the daily collector
#: uses 10. The backfill stops itself before this is reached.
DAILY_REQUEST_BUDGET = 40


def coordination_root() -> Path:
    override = os.environ.get("OMIE_STAGING_ROOT")
    return Path(override) if override else Path(os.environ["HOME"]) / "Library" / "Application Support" / "OMIE"


class CollectionLock:
    """An exclusive, process-wide lock on ``<root>/egx.lock`` (``flock``).

    ``acquire(wait_seconds=0)`` returns False instead of raising when another
    job holds it; ``wait_seconds > 0`` polls politely until then. Released on
    exit, and by the OS if the process dies -- a crashed job never leaves a
    stale lock behind.
    """

    def __init__(self, root: Path | None = None) -> None:
        self.path = (root or coordination_root()) / "egx.lock"
        self._handle: TextIO | None = None

    def acquire(self, wait_seconds: float = 0.0, poll: float = 5.0) -> bool:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        handle = self.path.open("a+")
        deadline = time.monotonic() + wait_seconds
        while True:
            try:
                fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                self._handle = handle
                return True
            except BlockingIOError:
                if time.monotonic() >= deadline:
                    handle.close()
                    return False
                time.sleep(poll)

    def release(self) -> None:
        if self._handle is not None:
            fcntl.flock(self._handle.fileno(), fcntl.LOCK_UN)
            self._handle.close()
            self._handle = None


class RequestLedger:
    """Requests made to EGX per local day, shared by every job. Written under
    the collection lock, so increments do not race."""

    def __init__(self, root: Path | None = None) -> None:
        self.path = (root or coordination_root()) / "egx_requests.json"

    def _read(self) -> dict[str, int]:
        try:
            value = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}
        return {str(k): int(v) for k, v in value.items()} if isinstance(value, dict) else {}

    def today(self, day: date | None = None) -> int:
        return self._read().get((day or date.today()).isoformat(), 0)

    def add(self, n: int = 1, day: date | None = None) -> int:
        counts = self._read()
        key = (day or date.today()).isoformat()
        counts[key] = counts.get(key, 0) + n
        recent = dict(sorted(counts.items())[-60:])          # keep two months
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(recent, indent=1, sort_keys=True), encoding="utf-8")
        tmp.replace(self.path)
        return recent[key]


def make_fetcher(prefer_browser: bool = False) -> Any:
    """The fetcher the daily job should use.

    Plain HTTP by default because it is two orders of magnitude cheaper.
    The browser is never a route around a block (ADR 0046).
    """
    if prefer_browser:
        from warehouse.egx_browser import BrowserFetcher

        return BrowserFetcher()
    return HttpFetcher()
