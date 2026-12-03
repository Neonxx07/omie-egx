"""Scrape pages with Scrapling, bounded so nothing hangs or heats the machine (ADR 0056).

Three modes:

* ``http``    plain HTTP with a real browser's TLS fingerprint (Scrapling ``Fetcher``).
  Light: no browser. Use it first.
* ``browser`` headless Chromium for pages built by JavaScript (``StealthyFetcher``),
  with images, fonts and media dropped to save CPU and memory.
* ``stealth`` the same browser with Scrapling's anti-detection options on, including
  Cloudflare challenge solving.

Every fetch has a time limit, pages are paced, a run has a page cap, and the browser
is closed after each page (AGENTS.md rule 9). A failed or refused page is recorded on
its :class:`Page` and the run goes on (ADR 0055).
"""

from __future__ import annotations

import time
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any

__all__ = [
    "BROWSER_TIMEOUT_MS",
    "HTTP_TIMEOUT_S",
    "MAX_PAGES",
    "MODES",
    "PACE_SECONDS",
    "Page",
    "fetch",
    "fetch_many",
]

MODES = ("http", "browser", "stealth")
HTTP_TIMEOUT_S = 30
BROWSER_TIMEOUT_MS = 45_000
PACE_SECONDS = 3.0
MAX_PAGES = 50

#: (url, mode) -> (status, final url, html). Injected in tests; Scrapling by default.
Fetch = Callable[[str, str], tuple[int | None, str, str]]


@dataclass(frozen=True)
class Page:
    url: str
    mode: str
    status: int | None
    final_url: str
    html: str
    fetched_at: str
    error: str | None = None

    @property
    def ok(self) -> bool:
        return self.error is None and self.status == 200 and bool(self.html)

    def css(self, selector: str) -> list[str]:
        """Text of every element matching ``selector`` (parsed with Scrapling)."""
        from scrapling.parser import Selector

        return [str(text) for text in Selector(self.html, url=self.final_url).css(selector).getall()]


def _scrapling(url: str, mode: str) -> tuple[int | None, str, str]:
    if mode == "http":
        from scrapling.fetchers import Fetcher

        response: Any = Fetcher.get(url, timeout=HTTP_TIMEOUT_S, retries=1, stealthy_headers=True)
    else:
        from scrapling.fetchers import StealthyFetcher

        stealth = mode == "stealth"
        response = StealthyFetcher.fetch(
            url,
            headless=True,
            timeout=BROWSER_TIMEOUT_MS,
            disable_resources=True,
            block_ads=True,
            network_idle=True,
            retries=1,
            solve_cloudflare=stealth,
            hide_canvas=stealth,
            block_webrtc=stealth,
        )
    status = getattr(response, "status", None)
    return (int(status) if status is not None else None, str(response.url),
            str(response.html_content))


def fetch(url: str, *, mode: str = "http", fetcher: Fetch | None = None) -> Page:
    """One page. Never raises for a network or site failure: it is recorded on the page."""
    if mode not in MODES:
        raise ValueError(f"mode must be one of {MODES}, not {mode!r}")
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    try:
        status, final_url, html = (fetcher or _scrapling)(url, mode)
    except Exception as error:  # noqa: BLE001 - one bad page must not end a run
        return Page(url, mode, None, url, "", now, f"{type(error).__name__}: {error}"[:300])
    return Page(url, mode, status, final_url or url, html, now)


def fetch_many(
    urls: Iterable[str],
    *,
    mode: str = "http",
    fetcher: Fetch | None = None,
    sleep: Callable[[float], None] = time.sleep,
    pace: float = PACE_SECONDS,
    limit: int = MAX_PAGES,
) -> list[Page]:
    """Pages one at a time, ``pace`` seconds apart, at most ``limit`` per run."""
    pages: list[Page] = []
    for url in urls:
        if len(pages) >= limit:
            break
        if pages:
            sleep(pace)
        pages.append(fetch(url, mode=mode, fetcher=fetcher))
    return pages
