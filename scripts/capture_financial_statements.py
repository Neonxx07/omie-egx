"""Capture one real `financial-statements-filter` response from the EGX beta site.

Run:  uv run python scripts/capture_financial_statements.py

A real browser, a **fresh context**, and nothing persisted from it. The point
is to observe what the frontend actually sends and receives, so the bronze
schema is designed against evidence rather than against the parameter names
visible in a JS bundle.

**Nothing about the session is saved.** No cookies, no localStorage, no
storage state, no trace. The context is created empty and discarded; only the
request shape, the response body and a timestamp are written. `egx_recording/`
is gitignored in any case (ADR 0043), because EGX's terms prohibit
redistributing its data.
"""

from __future__ import annotations

import asyncio
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

from playwright.async_api import Response, async_playwright

BASE = "https://beta.egx.com.eg"
ENDPOINT = "financial-statements-filter"
OUT = Path("egx_recording/financial_statements")

#: The route that carries financial statements, and the control that loads
#: them. Both were found by reading the rendered page -- the site's own
#: navigation lists `/en/media-center`, and that page exposes a "Financials"
#: tab. This is following the site's UI, not probing for hidden routes.
ROUTE = "/en/media-center"
TAB_LABELS = ("Financials", "Financial Statements", "البيانات المالية")

#: Header names worth recording. Everything else -- cookie, authorization,
#: anything session-bearing -- is dropped before writing.
SAFE_HEADERS = {
    "accept", "content-type", "x-egx-bff-request", "accept-language",
    "referer", "origin", "sec-fetch-mode", "sec-fetch-site",
}


def _safe(headers: dict[str, str]) -> dict[str, str]:
    return {k: v for k, v in headers.items() if k.lower() in SAFE_HEADERS}


async def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    captured: list[dict[str, object]] = []

    async with async_playwright() as playwright:
        browser = await playwright.chromium.launch(headless=True)
        # Empty context: no stored credentials, no prior session.
        context = await browser.new_context(locale="en-US")
        page = await context.new_page()

        async def on_response(response: Response) -> None:
            if ENDPOINT not in response.url:
                return
            # Taken from the response's own request rather than a separate
            # handler: the first version raced and lost the POST body, which
            # is the single most important thing to capture.
            request = response.request
            headers = await request.all_headers()
            record: dict[str, object] = {
                "request": {
                    "url": request.url,
                    "method": request.method,
                    "headers": _safe(headers),
                    "post_data": request.post_data,
                },
                "status": response.status,
                "content_type": response.headers.get("content-type"),
                "captured_at": datetime.now(timezone.utc).isoformat(),
            }
            try:
                record["body"] = await response.text()
            except Exception as error:  # noqa: BLE001
                record["body_error"] = f"{type(error).__name__}: {error}"
            captured.append(record)
            print(f"  captured {response.status} from {response.url}")

        page.on("response", lambda r: asyncio.create_task(on_response(r)))

        url = BASE + ROUTE
        print(f"visiting {url}")
        response = await page.goto(url, wait_until="domcontentloaded", timeout=60_000)
        print(f"  page status {response.status if response else '?'}")
        await page.wait_for_timeout(3_000)

        # The endpoint fires when the Financials tab is selected. Clicking a
        # visible control the site renders is using the site as intended.
        for label in TAB_LABELS:
            if captured:
                break
            try:
                control = page.get_by_text(label, exact=True).first
                if await control.count() == 0:
                    continue
                print(f"  clicking {label!r}")
                await control.click(timeout=15_000)
                await page.wait_for_timeout(7_000)
            except Exception as error:  # noqa: BLE001
                print(f"  {label!r}: {type(error).__name__}: {error}")

        if not captured:
            # Some builds paginate the tab content; nudge the first page.
            try:
                await page.get_by_text("Next", exact=True).first.click(timeout=8_000)
                await page.wait_for_timeout(6_000)
            except Exception:  # noqa: BLE001
                pass

        await context.close()
        await browser.close()

    if not captured:
        print(
            f"\nNo {ENDPOINT} call was observed on any candidate route.\n"
            "The endpoint is confirmed to exist in the frontend bundles; it is\n"
            "reached by a page or interaction these routes did not trigger.",
            file=sys.stderr,
        )
        return 2

    first = captured[0]
    request = first["request"]
    assert isinstance(request, dict)

    (OUT / "request.json").write_text(
        json.dumps(request, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    body = first.get("body")
    if isinstance(body, str):
        try:
            (OUT / "response.json").write_text(
                json.dumps(json.loads(body), indent=2, ensure_ascii=False), encoding="utf-8"
            )
        except json.JSONDecodeError:
            (OUT / "response.json").write_text(body, encoding="utf-8")
    (OUT / "metadata.json").write_text(
        json.dumps(
            {
                "endpoint": ENDPOINT,
                "method": request.get("method"),
                "captured_at": first["captured_at"],
                "status": first["status"],
                "content_type": first["content_type"],
                "calls_observed": len(captured),
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    print(f"\nwrote {OUT}/request.json, response.json, metadata.json")
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
