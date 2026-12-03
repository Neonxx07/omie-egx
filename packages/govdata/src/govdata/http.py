"""The real, rate-limited fetcher. Not used by any test.

Two behaviours worth stating rather than burying.

**It waits between requests, and the delay is not optional.** These are public
institutions running modest infrastructure. ``min_interval_seconds`` defaults
to 2.0 and the sleep happens between requests to the *same* fetcher, so a
collection pass over 200 documents takes several minutes by construction.

**It identifies itself.** The User-Agent names the project and carries a
contact placeholder the operator is expected to fill in. This is the opposite
of the technique ADR 0026 recorded as disqualifying the ``egx`` PyPI package,
which spoofed a browser User-Agent and forged a ``google.com`` Referer to get
past a block. A fetcher that has to disguise itself is a fetcher operating
somewhere it has not been permitted.
"""

from __future__ import annotations

import time
from typing import Mapping

import requests

from govdata.source import FetchResult

DEFAULT_MIN_INTERVAL_SECONDS = 2.0

#: Fill in a real contact before running against any live source. An
#: unattributed automated client gives an administrator no way to ask us to
#: stop, which is the least they are owed.
DEFAULT_USER_AGENT = (
    "OMIE-govdata/0.1 (open market intelligence research; contact: set OMIE_CONTACT)"
)


class RateLimitedFetcher:
    """``requests`` behind the ``Fetcher`` Protocol, with a floor on interval."""

    def __init__(
        self,
        session: requests.Session | None = None,
        min_interval_seconds: float = DEFAULT_MIN_INTERVAL_SECONDS,
        user_agent: str = DEFAULT_USER_AGENT,
        timeout: float = 30.0,
    ) -> None:
        if min_interval_seconds < DEFAULT_MIN_INTERVAL_SECONDS:
            # A caller that wants to go faster than the documented floor is
            # almost certainly not the person who will field the complaint.
            raise ValueError(
                f"min_interval_seconds must be at least {DEFAULT_MIN_INTERVAL_SECONDS} "
                f"seconds; got {min_interval_seconds}"
            )
        self._session = session or requests.Session()
        self._min_interval = min_interval_seconds
        self._user_agent = user_agent
        self._timeout = timeout
        self._last_request_at: float | None = None

    def fetch(self, url: str) -> FetchResult:
        self._wait()
        response = self._session.get(
            url,
            headers={"User-Agent": self._user_agent},
            timeout=self._timeout,
            allow_redirects=True,
        )
        self._last_request_at = time.monotonic()
        headers: Mapping[str, str] = dict(response.headers)
        return FetchResult(
            url=str(response.url),
            content=response.content,
            status=response.status_code,
            headers=headers,
        )

    def _wait(self) -> None:
        if self._last_request_at is None:
            return
        elapsed = time.monotonic() - self._last_request_at
        remaining = self._min_interval - elapsed
        if remaining > 0:
            time.sleep(remaining)
