#!/usr/bin/env python3
"""Capture the JSON the public EGX.news homepage receives (owner's script, ADR 0058).

    .venv/bin/python tools/omie_egxnews_capture.py --seconds 60

Opens the page in headless Chromium and appends to
``egx_data/raw/egxnews/YYYY-MM-DD/capture.ndjson`` one JSON line per event:

* ``embedded_initial_data``: the page's own Next.js ``initialData`` snapshot (plain JSON);
* ``http_json``: readable JSON responses, payload unchanged under ``raw_body``;
* ``websocket_json``: JSON WebSocket frames, unchanged under ``raw_frame``.

Encrypted answers (``{"iv": ..., "ciphertext": ...}``) are counted, not stored, and never
decrypted. Nothing is signed in or submitted. Bounded (AGENTS.md rule 9): one page, a hard
time limit, low priority, the browser closed in ``finally``. Private use; nothing here is an
input to a registered result.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import os
from datetime import date, datetime, timezone
from html.parser import HTMLParser
from pathlib import Path
from typing import Any

from playwright.async_api import async_playwright

ROOT = Path(__file__).resolve().parent.parent / "egx_data"
#: Not market data: Cloudflare checks, ad trackers, and the session token (never stored).
SKIP = ("/cdn-cgi/", "/api/session", "adtrafficquality", "doubleclick", "googlesyndication",
        "google-analytics")
MAX_SECONDS = 600


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def parse_json(text: str) -> Any | None:
    try:
        return json.loads(text)
    except (json.JSONDecodeError, TypeError):
        return None


def encrypted(data: Any) -> bool:
    return isinstance(data, dict) and "ciphertext" in data and "iv" in data


class InlineScripts(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.in_script = False
        self.current: list[str] = []
        self.scripts: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag.lower() == "script":
            self.in_script = True
            self.current = []

    def handle_data(self, data: str) -> None:
        if self.in_script:
            self.current.append(data)

    def handle_endtag(self, tag: str) -> None:
        if tag.lower() == "script" and self.in_script:
            self.scripts.append("".join(self.current))
            self.in_script = False


def extract_next_initial_data(html: str) -> tuple[Any, str] | None:
    """Read the initialData object embedded in Next.js Flight scripts."""
    parser = InlineScripts()
    parser.feed(html)
    decoder = json.JSONDecoder()
    for script in parser.scripts:
        marker = "self.__next_f.push([1,"
        pos = 0
        while True:
            start = script.find(marker, pos)
            if start < 0:
                break
            encoded_start = start + len(marker)
            try:
                flight_text, _ = decoder.raw_decode(script[encoded_start:])
            except json.JSONDecodeError:
                pos = encoded_start
                continue
            data_marker = '"initialData":'
            data_start = flight_text.find(data_marker) if isinstance(flight_text, str) else -1
            if data_start >= 0:
                raw_start = data_start + len(data_marker)
                try:
                    data, end = decoder.raw_decode(flight_text[raw_start:])
                    return data, flight_text[raw_start:raw_start + end]
                except json.JSONDecodeError:
                    pass
            pos = encoded_start
    return None


async def capture(duration: int, output: Path, url: str) -> dict[str, int]:
    output.parent.mkdir(parents=True, exist_ok=True)
    pending: set[asyncio.Task[Any]] = set()
    counts = {"embedded_initial_data": 0, "http_json": 0, "websocket_json": 0,
              "encrypted_skipped": 0, "capture_error": 0}

    def write_event(event: dict[str, Any]) -> None:
        counts[event["type"]] = counts.get(event["type"], 0) + 1
        with output.open("a", encoding="utf-8") as stream:
            stream.write(json.dumps(event, ensure_ascii=False, separators=(",", ":")) + "\n")

    async with async_playwright() as playwright:
        browser = await playwright.chromium.launch(headless=True)
        try:
            page = await (await browser.new_context()).new_page()

            async def save_response(response: Any) -> None:
                try:
                    headers = await response.all_headers()
                    content_type = headers.get("content-type", "")
                    response_url = response.url
                    lowered = response_url.lower()
                    same_site = "egx.news" in lowered
                    looks_like_api = "/api/" in lowered or "graphql" in lowered
                    is_html = "text/html" in content_type.lower()
                    if any(part in lowered for part in SKIP) or not same_site:
                        return
                    if not (is_html or "json" in content_type.lower() or (same_site and looks_like_api)):
                        return
                    raw = (await response.body()).decode("utf-8", errors="replace")
                    if is_html and same_site:
                        embedded = extract_next_initial_data(raw)
                        if embedded is not None:
                            data, raw_json = embedded
                            write_event({"type": "embedded_initial_data", "received_at": utc_now(),
                                         "url": response_url, "content_type": content_type,
                                         "data": data, "raw_json": raw_json})
                        return
                    data = parse_json(raw)
                    if data is None:
                        return
                    if encrypted(data):
                        counts["encrypted_skipped"] += 1
                        return
                    write_event({"type": "http_json", "received_at": utc_now(), "url": response_url,
                                 "status": response.status, "content_type": content_type,
                                 "data": data, "raw_body": raw})
                except Exception as error:  # noqa: BLE001 - one bad response must not end it
                    if "No data found for resource" in str(error):
                        return              # a redirect or cached response has no body to keep
                    write_event({"type": "capture_error", "received_at": utc_now(),
                                 "message": str(error)[:300]})

            def on_response(response: Any) -> None:
                task = asyncio.create_task(save_response(response))
                pending.add(task)
                task.add_done_callback(pending.discard)

            def on_websocket(websocket: Any) -> None:
                def on_frame(payload: Any) -> None:
                    if not isinstance(payload, str):
                        return
                    data = parse_json(payload)
                    if data is None:
                        return
                    if encrypted(data):
                        counts["encrypted_skipped"] += 1
                        return
                    write_event({"type": "websocket_json", "received_at": utc_now(),
                                 "url": websocket.url, "data": data, "raw_frame": payload})
                websocket.on("framereceived", on_frame)

            page.on("response", on_response)
            page.on("websocket", on_websocket)
            await page.goto(url, wait_until="domcontentloaded", timeout=60_000)
            await asyncio.sleep(duration)
            if pending:
                await asyncio.wait(pending, timeout=30)
        finally:
            await browser.close()
    return counts


def main() -> None:
    parser = argparse.ArgumentParser(description="Capture JSON received by the EGX.news homepage.")
    parser.add_argument("--seconds", type=int, default=60, help=f"how long to listen (1-{MAX_SECONDS})")
    parser.add_argument("--url", default="https://egx.news/", help="EGX.news page to open")
    parser.add_argument("--output", type=Path, default=None)
    args = parser.parse_args()
    if not 1 <= args.seconds <= MAX_SECONDS:
        parser.error(f"--seconds must be between 1 and {MAX_SECONDS}")
    try:
        os.nice(10)
    except OSError:
        pass
    output = args.output or ROOT / "raw" / "egxnews" / date.today().isoformat() / "capture.ndjson"
    counts = asyncio.run(asyncio.wait_for(capture(args.seconds, output, args.url),
                                          timeout=args.seconds + 120))
    print(f"{output}: " + ", ".join(f"{k} {v}" for k, v in counts.items()))


if __name__ == "__main__":
    main()
