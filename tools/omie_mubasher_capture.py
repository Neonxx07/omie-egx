"""Save the JSON Mubasher's own statements or overview page loads, from the owner's profile.

    omie-mubasher-capture login
    omie-mubasher-capture run [TICKER ...] [--headed] [--page statements|overview]

The owner decided on 2026-11-14 to let the page load what it already loads in a
signed-in browser and to keep those answers. This runner adds no API call and
reads no HTML: it registers a response handler and files only 200 answers on
``/api/v1/tadawuly/companyFinancials/``. The fixed limits -- 30 s between
companies, at most 25 per run -- live in :mod:`egxdata.mubasher_capture`. A blocked
page is logged and skipped; the run goes on.

Nothing is retried. A network-idle timeout is not an error: the page may poll.
"""

from __future__ import annotations

import argparse
import sys
import time
from collections.abc import Sequence
from datetime import datetime
from pathlib import Path

from playwright.sync_api import (
    BrowserContext,
    Page,
    Playwright,
    Response,
    TimeoutError as PlaywrightTimeoutError,
    sync_playwright,
)

from egxdata.mubasher_capture import (
    PACE_SECONDS,
    PAGES,
    archive_response,
    plan,
    record_stop,
    should_capture,
    stop_reason,
)

ROOT = Path("egx_data")
PROFILE = ROOT / "mubasher_profile"
TICKERS = ROOT / "reference" / "mubasher_tickers.txt"
START_URL = "https://english.mubasher.info/"
LOAD_TIMEOUT_MS = 45_000
LOGIN_MINUTES = 15            # a login window never waits longer than this


def _open(playwright: Playwright, *, headed: bool) -> BrowserContext:
    """The owner's own profile, so a signed-in session is reused and never faked."""
    return playwright.chromium.launch_persistent_context(str(PROFILE), headless=not headed)


def _page(context: BrowserContext) -> Page:
    return context.pages[0] if context.pages else context.new_page()


def _close(context: BrowserContext) -> None:
    """Close quietly: the owner may already have closed the window themselves."""
    try:
        context.close()
    except Exception:  # noqa: BLE001 - an already-closed browser is the expected case
        pass


def _text(page: Page) -> str:
    """The visible text, or nothing when the page is already gone."""
    try:
        return page.inner_text("body")
    except Exception:  # noqa: BLE001 - a missing body is not a stop signal
        return ""


def login() -> None:
    """Open the profile headed and wait for the owner to finish signing in."""
    with sync_playwright() as playwright:
        context = _open(playwright, headed=True)
        try:
            page = _page(context)
            page.goto(START_URL)
            print(f"Log in in the window, then close it (gives up after {LOGIN_MINUTES} minutes)")
            # Never wait forever: poll gently and stop when the window or browser is gone.
            deadline = time.monotonic() + LOGIN_MINUTES * 60
            while time.monotonic() < deadline:
                try:
                    if page.is_closed() or not context.pages:
                        break
                    page.wait_for_timeout(2_000)    # sleeps; no busy loop
                except Exception:  # noqa: BLE001 - a closed browser surfaces as an error
                    break
        finally:
            _close(context)


def read_tickers(path: Path) -> list[str]:
    """One ticker per line; blank lines and ``#`` comments are skipped."""
    if not path.exists():
        print(f"Ticker list not found: {path}")
        return []
    tickers: list[str] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        ticker = line.split("#", 1)[0].strip()
        if ticker:
            tickers.append(ticker)
    return tickers


BRAVE_CDP = "http://localhost:9222"


def run(
    tickers: Sequence[str],
    *,
    headed: bool,
    cdp: str | None = None,
    page_name: str = "statements",
) -> int:
    """Visit the planned tickers in order and return the exit code.

    With ``cdp``, attach to the owner's own running browser (Brave started with
    ``--remote-debugging-port``) where they signed in by hand, open one new tab,
    and close only that tab: the owner's browser and other tabs are left alone.
    """
    if cdp is not None:
        return _run_attached(tickers, cdp, page_name)
    page_url = PAGES[page_name]
    chosen = plan(ROOT, tickers, datetime.now(), page=page_name)
    visited = 0
    saved_total = 0
    duplicates_total = 0

    if not chosen:
        print("Nothing to visit: every ticker was captured recently.")
    else:
        with sync_playwright() as playwright:
            context = _open(playwright, headed=headed)
            try:
                page = _page(context)
                for ticker in chosen:
                    visited += 1
                    counted = {"saved": 0, "duplicates": 0}

                    def handle(
                        response: Response,
                        ticker: str = ticker,
                        counted: dict[str, int] = counted,
                    ) -> None:
                        if response.status != 200 or not should_capture(response.url):
                            return
                        try:
                            body = response.body()
                        except Exception:  # noqa: BLE001 - a body we cannot read is not kept
                            return
                        target = archive_response(
                            ROOT, ticker, response.url, body, datetime.now(), page=page_name
                        )
                        counted["duplicates" if target is None else "saved"] += 1

                    page.on("response", handle)
                    try:
                        response = page.goto(
                            page_url.format(ticker=ticker), timeout=LOAD_TIMEOUT_MS
                        )
                    except PlaywrightTimeoutError:
                        response = None
                    try:
                        page.wait_for_load_state("networkidle", timeout=LOAD_TIMEOUT_MS)
                    except PlaywrightTimeoutError:
                        pass  # a page that keeps polling is not a failure
                    page.remove_listener("response", handle)

                    saved_total += counted["saved"]
                    duplicates_total += counted["duplicates"]
                    status = response.status if response is not None else None
                    reason = stop_reason(status, page.url, _text(page))
                    if reason is not None:
                        # Logged and skipped; the run goes on to the next ticker.
                        record_stop(ROOT, ticker, reason, datetime.now())
                        print(f"{ticker}: blocked page ({reason}); skipped")
                    elif counted["saved"]:
                        print(
                            f"{ticker}: {counted['saved']} file(s) saved, "
                            f"{counted['duplicates']} duplicate(s)"
                        )
                    else:
                        print(f"{ticker}: no API data")
                    time.sleep(PACE_SECONDS)
            finally:
                _close(context)

    print(
        f"Visited {visited} ticker(s); saved {saved_total} file(s); "
        f"{duplicates_total} duplicate(s)."
    )
    return 0


def _visit(
    page: Page, ticker: str, counted: dict[str, int], *, page_name: str, page_url: str
) -> str | None:
    """One company: keep the page's API answers; return a block reason or None."""

    def handle(response: Response) -> None:
        if response.status != 200 or not should_capture(response.url):
            return
        try:
            body = response.body()
        except Exception:  # noqa: BLE001 - a body we cannot read is not kept
            return
        target = archive_response(
            ROOT, ticker, response.url, body, datetime.now(), page=page_name
        )
        counted["duplicates" if target is None else "saved"] += 1

    page.on("response", handle)
    try:
        response = page.goto(page_url.format(ticker=ticker), timeout=LOAD_TIMEOUT_MS)
    except PlaywrightTimeoutError:
        response = None
    try:
        page.wait_for_load_state("networkidle", timeout=LOAD_TIMEOUT_MS)
    except PlaywrightTimeoutError:
        pass  # a page that keeps polling is not a failure
    page.remove_listener("response", handle)
    status = response.status if response is not None else None
    return stop_reason(status, page.url, _text(page))


def _run_attached(tickers: Sequence[str], cdp: str, page_name: str) -> int:
    """The same visit loop, inside the owner's own running browser."""
    page_url = PAGES[page_name]
    chosen = plan(ROOT, tickers, datetime.now(), page=page_name)
    if not chosen:
        print("Nothing to visit: every ticker was captured recently.")
        return 0
    saved = duplicates = visited = 0
    with sync_playwright() as playwright:
        try:
            browser = playwright.chromium.connect_over_cdp(cdp)
        except Exception as exc:  # noqa: BLE001 - explain the one setup step instead
            print(f"Could not reach your browser at {cdp} ({type(exc).__name__}). Start Brave with "
                  "--remote-debugging-port=9222 first (see the instructions).")
            return 1
        context = browser.contexts[0] if browser.contexts else browser.new_context()
        page = context.new_page()
        try:
            for ticker in chosen:
                visited += 1
                counted = {"saved": 0, "duplicates": 0}
                reason = _visit(
                    page, ticker, counted, page_name=page_name, page_url=page_url
                )
                if reason == "sign-in page" and sys.stdin.isatty():
                    # The owner signs in by hand in this tab; the tool only waits for them.
                    input("\nMubasher wants you to log in. Log in in the tab that just opened in Brave,\n"
                          "make sure you can see the page, then press Enter here to continue... ")
                    counted = {"saved": 0, "duplicates": 0}
                    reason = _visit(
                        page, ticker, counted, page_name=page_name, page_url=page_url
                    )
                saved += counted["saved"]
                duplicates += counted["duplicates"]
                if reason is not None:
                    # Logged and skipped; the run goes on to the next ticker.
                    record_stop(ROOT, ticker, reason, datetime.now())
                    print(f"{ticker}: blocked page ({reason}); skipped")
                else:
                    print(f"{ticker}: {counted['saved']} file(s) saved, {counted['duplicates']} duplicate(s)"
                          if counted["saved"] else f"{ticker}: no API data")
                if visited < len(chosen):
                    time.sleep(PACE_SECONDS)
        finally:
            try:
                page.close()  # only our tab; the owner's browser stays open
            except Exception:  # noqa: BLE001 - the owner may have closed it
                pass
    print(f"Visited {visited} ticker(s); saved {saved} file(s); {duplicates} duplicate(s).")
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Keep the JSON Mubasher's statements or overview page loads. Private use only."
    )
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("login", help="open the profile so the owner can sign in by hand")

    runner = commands.add_parser("run", help="visit tickers and keep the page's API answers")
    runner.add_argument("tickers", nargs="*", help="tickers to visit; default from the reference file")
    runner.add_argument("--headed", action="store_true", help="show the browser window")
    runner.add_argument("--brave", action="store_true",
                        help=f"use your own running Brave (started with --remote-debugging-port=9222) at {BRAVE_CDP}")
    runner.add_argument("--page", choices=list(PAGES), default="statements",
                        help="page to load: statements (default) or overview")

    args = parser.parse_args(argv)
    if args.command == "login":
        login()
        return 0
    tickers: list[str] = args.tickers or read_tickers(TICKERS)
    return run(
        tickers,
        headed=bool(args.headed),
        cdp=BRAVE_CDP if args.brave else None,
        page_name=str(args.page),
    )


if __name__ == "__main__":
    sys.exit(main())
