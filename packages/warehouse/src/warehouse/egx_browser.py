"""A browser-backed fetcher for the EGX BFF, for unattended use.

EGX's edge appliance rejects plain HTTP clients — a TCP reset, or an HTTP 200
carrying a `Request Rejected` page. A real browser context is the access
pattern that works, and the one this project has used since the index history
was collected. Nothing is spoofed: the browser identifies itself as headless
Chromium, which is what it is.

Separated from ``daily`` so that the capture logic is testable with an
injected fetcher and no browser at all.
"""

from __future__ import annotations

import time
from typing import Any

HEADERS = {"accept": "application/json", "x-egx-bff-request": "1"}

LANDING = "https://beta.egx.com.eg/en"

#: Floor between requests. The site publishes no crawl-delay for this path;
#: this is deliberate restraint, not a measured limit.
MIN_INTERVAL = 3.0


class BrowserFetcher:
    """Opens one browser context, serves many requests, closes cleanly.

    Used as a context manager so the browser is always torn down — an
    unattended job that leaks a Chromium process every day will eventually
    take the machine down with it.
    """

    def __init__(self, *, min_interval: float = MIN_INTERVAL, timeout: float = 60.0) -> None:
        self._min_interval = min_interval
        self._timeout = timeout * 1000
        self._last = 0.0
        self._pw: Any = None
        self._browser: Any = None
        self._ctx: Any = None

    def __enter__(self) -> "BrowserFetcher":
        from playwright.sync_api import sync_playwright

        self._pw = sync_playwright().start()
        self._browser = self._pw.chromium.launch(headless=True)
        # Ephemeral context: no profile, no cookie jar persisted to disk.
        self._ctx = self._browser.new_context()
        page = self._ctx.new_page()
        page.goto(LANDING, wait_until="domcontentloaded", timeout=self._timeout)
        time.sleep(2)
        page.close()
        return self

    def __exit__(self, *exc: object) -> None:
        for closer in (self._ctx, self._browser):
            try:
                if closer is not None:
                    closer.close()
            except Exception:  # noqa: BLE001 - teardown must not mask the real error
                pass
        try:
            if self._pw is not None:
                self._pw.stop()
        except Exception:  # noqa: BLE001
            pass

    def _pace(self) -> None:
        gap = self._min_interval - (time.monotonic() - self._last)
        if gap > 0:
            time.sleep(gap)
        self._last = time.monotonic()

    def fetch(self, url: str) -> tuple[int | None, str, str]:
        """``(http_status, body, detail)``. Never raises for a bad response."""
        if self._ctx is None:
            raise RuntimeError("BrowserFetcher must be used as a context manager")
        self._pace()
        try:
            response = self._ctx.request.get(url, headers=HEADERS, timeout=self._timeout)
            return response.status, response.text(), ""
        except Exception as error:  # noqa: BLE001 - a transport failure is a status
            return None, "", f"{type(error).__name__}: {str(error)[:160]}"
