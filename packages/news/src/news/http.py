"""The real fetcher: plain HTTP, honest identity, bounded size, no cookies.

Standard library only. No browser, no retries here (the catcher owns retry
policy), no cookie jar, no credential. The User-Agent names the project, as
ADR 0046 condition 3 requires; a source that refuses it is recorded as
blocked, never approached differently.
"""

from __future__ import annotations

import gzip
import json
import urllib.error
import urllib.request

from news.catcher import Request, Response

__all__ = ["MAX_BYTES", "USER_AGENT", "http_fetch"]

USER_AGENT = "OMIE-news/0.1 (Egyptian market research; private, non-commercial; contact: set OMIE_CONTACT)"
MAX_BYTES = 5_000_000


def http_fetch(request: Request, *, timeout: float = 30.0) -> Response:
    headers = {"User-Agent": USER_AGENT, "Accept-Encoding": "gzip",
               "Accept": "application/json" if request.json_body is not None else
               "application/rss+xml, application/atom+xml, application/xml;q=0.9, */*;q=0.1"}
    data = None
    if request.json_body is not None:
        data = json.dumps(request.json_body).encode("utf-8")
        headers["Content-Type"] = "application/json"
        headers["x-egx-bff-request"] = "1"      # what the site's own client sends; not an auth token
    req = urllib.request.Request(request.url, data=data, headers=headers, method=request.method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:  # noqa: S310 - fixed https URLs
            body = resp.read(MAX_BYTES + 1)
            if len(body) > MAX_BYTES:
                return Response(None, b"", f"response larger than {MAX_BYTES} bytes")
            if resp.headers.get("Content-Encoding") == "gzip":
                body = gzip.decompress(body)
            return Response(resp.status, body)
    except urllib.error.HTTPError as error:
        return Response(error.code, error.read(4096), f"HTTP {error.code}")
    except (urllib.error.URLError, TimeoutError, ConnectionError, OSError) as error:
        return Response(None, b"", f"{type(error).__name__}: {error}")
