"""Keep the JSON Mubasher's own statements or overview page loads, without asking for more.

The owner decided on 2026-11-14 to let the page fetch what it already fetches
in a logged-in browser, and to save those answers as evidence. This module is
the pure part: which URLs are worth keeping, when to stop, and where a body
goes. It touches no browser and no network, so the fixed limits (pace, run
size, stop signals) can be tested without spending a request.

The body is stored byte for byte, gzipped: a parse can be redone later, but a
request cannot be undone.
"""

from __future__ import annotations

import gzip
import hashlib
import json
import os
from collections.abc import Sequence
from datetime import datetime, timedelta
from pathlib import Path
from urllib.parse import urlsplit

__all__ = [
    "API_MARK",
    "CHART_MARK",
    "MAX_PER_RUN",
    "PACE_SECONDS",
    "PAGES",
    "PAGE_URL",
    "PROFILE_MARK",
    "RAW_DIR",
    "RECENT_DAYS",
    "archive_response",
    "endpoint_name",
    "plan",
    "record_stop",
    "should_capture",
    "stop_reason",
]

API_MARK = "/api/v1/tadawuly/companyFinancials/"
CHART_MARK = "/api/v1/tadawuly/companyPrices/chartData"
PROFILE_MARK = "/api/v1/tadawuly/companyProfiles/"
_STOCK_URL = "https://english.mubasher.info/markets/EGX/stocks/{ticker}"
PAGES = {
    "statements": f"{_STOCK_URL}/financial-statements",
    "overview": f"{_STOCK_URL}/overview",
}
PAGE_URL = PAGES["statements"]
PACE_SECONDS = 30.0
MAX_PER_RUN = 25
RECENT_DAYS = 80
RAW_DIR = Path("raw") / "mubasher_api"

_INDEX = "index.jsonl"
_STOPS = "stops.jsonl"
_STOP_STATUSES = (401, 403, 429)
_SIGN_IN_MARKS = ("signin", "sign-in", "login", "signup", "sign-up")
_CHALLENGE_MARKS = ("just a moment", "cf-challenge")
# Seen 2026-11-15: stock pages behind a "Complete Your Registration" wall.
_REGISTRATION_MARKS = ("complete your registration",)


def should_capture(url: str) -> bool:
    """True only for the API paths the statements and overview pages load.

    The mark is looked for in the path, not the whole URL, so a query string
    that happens to contain it cannot widen what is captured. The share
    snapshot is the one ``companyProfiles`` answer the overview page shows, so
    other answers under that prefix (fair values, for instance) stay out.
    """
    path = urlsplit(url).path
    if API_MARK in path or CHART_MARK in path:
        return True
    return PROFILE_MARK in path and path.endswith("/overview/information")


def stop_reason(status: int | None, final_url: str, page_text: str) -> str | None:
    """Why this page means the run must stop, or None when it is a normal page.

    The checks are ordered from the most certain signal to the least: a refusal
    status, a redirect to sign in, a CAPTCHA, then an interstitial challenge.
    """
    if status in _STOP_STATUSES:
        return "http 401/403/429"
    lowered_url = final_url.lower()
    if any(mark in lowered_url for mark in _SIGN_IN_MARKS):
        return "sign-in page"
    lowered_text = page_text.lower()
    if "captcha" in lowered_text:
        return "captcha"
    if any(mark in lowered_text for mark in _CHALLENGE_MARKS):
        return "challenge"
    if any(mark in lowered_text for mark in _REGISTRATION_MARKS):
        return "registration wall"
    return None


def endpoint_name(url: str) -> str:
    """The API endpoint a captured URL names, e.g. ``statementsTree``.

    ``unknown`` when nothing follows the mark: an unnamed body is still worth
    keeping, but it cannot be filed under an endpoint.
    """
    path = urlsplit(url).path
    if CHART_MARK in path:
        return "chartData"
    if PROFILE_MARK in path and path.endswith("/overview/information"):
        return "information"
    after = path.split(API_MARK, 1)[1] if API_MARK in path else ""
    segment = after.split("/", 1)[0].strip()
    return segment or "unknown"


def _raw(root: Path) -> Path:
    return root / RAW_DIR


def _write_gzip(target: Path, body: bytes) -> None:
    """Write the compressed body atomically; a crash cannot leave half a file."""
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = target.with_name(target.name + ".tmp")
    temporary.write_bytes(gzip.compress(body, mtime=0))
    os.replace(temporary, target)


def _append_line(path: Path, line: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        handle.write(line + "\n")


def archive_response(
    root: Path,
    ticker: str,
    url: str,
    body: bytes,
    now: datetime,
    page: str = "statements",
) -> Path | None:
    """Store one API answer and index it; None when this exact body is already filed.

    The file name is the endpoint plus the body hash, so a repeated answer is a
    duplicate rather than a second request's worth of noise. The page is
    indexed with the answer because the same company is visited twice and each
    visit has its own "recently captured" window.
    """
    endpoint = endpoint_name(url)
    digest = hashlib.sha256(body).hexdigest()
    target = _raw(root) / ticker.upper() / f"{endpoint}_{digest[:12]}.json.gz"
    if target.exists():
        return None

    _write_gzip(target, body)
    record = {
        "ticker": ticker,
        "url": url,
        "endpoint": endpoint,
        "sha256": digest,
        "bytes": len(body),
        "captured_at": now.isoformat(),
        "page": page,
    }
    _append_line(_raw(root) / _INDEX, json.dumps(record))
    return target


def _naive(value: datetime) -> datetime:
    """Drop the offset so a wall-clock ``now`` and a stored stamp can be compared."""
    return value.replace(tzinfo=None)


def _last_captures(root: Path) -> dict[tuple[str, str], datetime]:
    """(ticker, page) -> its latest capture, from the index; bad lines are ignored.

    Lines written before the page was recorded count as statements, because
    that was the only page then.
    """
    path = _raw(root) / _INDEX
    if not path.exists():
        return {}
    latest: dict[tuple[str, str], datetime] = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        try:
            record = json.loads(line)
            ticker = str(record["ticker"])
            page = str(record.get("page") or "statements")
            captured = _naive(datetime.fromisoformat(str(record["captured_at"])))
        except (ValueError, KeyError, TypeError):
            continue
        key = (ticker, page)
        if key not in latest or captured > latest[key]:
            latest[key] = captured
    return latest


def plan(
    root: Path,
    tickers: Sequence[str],
    now: datetime,
    max_per_run: int = MAX_PER_RUN,
    recent_days: int = RECENT_DAYS,
    page: str = "statements",
) -> list[str]:
    """The tickers to visit now: recent ones skipped, order kept, run size capped.

    A company captured inside the window is left alone: its statements change
    quarterly, and every visit costs a request. The window is per page, so an
    overview visit does not cancel the next statements visit.
    """
    latest = _last_captures(root)
    cutoff = timedelta(days=recent_days)
    chosen: list[str] = []
    for ticker in tickers:
        captured = latest.get((ticker, page))
        if captured is not None and _naive(now) - captured < cutoff:
            continue
        chosen.append(ticker)
        if len(chosen) >= max_per_run:
            break
    return chosen


def record_stop(root: Path, ticker: str, reason: str, now: datetime) -> None:
    """File the signal that ended a run, so the next run knows why it stopped."""
    record = {"ticker": ticker, "reason": reason, "at": now.isoformat()}
    _append_line(_raw(root) / _STOPS, json.dumps(record))
