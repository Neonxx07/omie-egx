"""A quota-disciplined, secret-safe test client for the AskBorsa API.

**This is a discovery tool, not a provider.** It lives in ``tools/`` and
nothing in ``packages/`` imports it. It becomes a provider only if the
evaluation in ``docs/ASKBORSA_API_EVALUATION.md`` passes.

Three things it is built to guarantee:

1. **The key never escapes.** It is read through ``core.credentials`` into a
   ``Secret``, which refuses to render itself in ``repr``, ``str`` or an
   f-string. Every header block is redacted before it can be logged, and
   every exception message is passed through ``redact`` twice — once for the
   key and once for any header that carried it. A test asserts the key
   appears in no artifact this client writes.

2. **The quota is finite and enforced in code.** ``max_calls`` is a hard
   ceiling; the client raises rather than exceeding it. A successful call is
   never repeated — responses are cached by (endpoint, params) for the life
   of the run, so re-asking a question costs nothing. This exists because the
   allowance is small and a loop that retries successes would burn it in
   seconds.

3. **Endpoints are never guessed.** ``call`` takes a path the operator
   supplies from AskBorsa's own documentation. There is no endpoint list in
   this file, no path construction, and no discovery-by-enumeration —
   AskBorsa's terms of use prohibit automated collection, and guessing paths
   against an undocumented API is exactly that.
"""

from __future__ import annotations

import json
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

_REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_REPO / "packages" / "core" / "src"))

from core.credentials import (  # noqa: E402
    REDACTED,
    CredentialNotFound,
    Secret,
    redact,
)

__all__ = [
    "AskBorsaTestClient",
    "CallRecord",
    "CredentialNotFound",
    "QuotaExhausted",
    "Secret",
    "describe_schema",
    "load_key",
    "safe_headers",
]

KEY_NAME = "ASKBORSA_API_KEY"

#: Header names whose values are never written anywhere, whatever they hold.
_SENSITIVE_HEADERS = frozenset(
    {"authorization", "x-api-key", "api-key", "cookie", "set-cookie", "proxy-authorization"}
)


class QuotaExhausted(RuntimeError):
    """The configured call ceiling was reached. Not an API error — ours."""


def load_key(
    *,
    environ: dict[str, str] | None = None,
    keyring_module: Any | None = None,
) -> Secret:
    """The API key, from the keyring or the environment. Never prompts."""
    import os

    env = dict(os.environ if environ is None else environ)
    if keyring_module is None:
        try:
            import keyring as keyring_module  # type: ignore[no-redef]
        except ImportError:
            keyring_module = None
    if keyring_module is not None:
        try:
            stored = keyring_module.get_password("omie", KEY_NAME)
        except Exception:  # noqa: BLE001 - a locked keyring is not an error
            stored = None
        if stored:
            return Secret(stored)
    value = env.get(KEY_NAME)
    if value:
        return Secret(value)
    raise CredentialNotFound(
        f"{KEY_NAME} is not set. Store it in the OS keyring "
        f"(python -c \"import keyring; keyring.set_password('omie','{KEY_NAME}','<key>')\") "
        "or export it for this session only. It is never read from a file in "
        "this repository."
    )


def safe_headers(headers: dict[str, str]) -> dict[str, str]:
    """Headers with every credential-bearing value replaced."""
    return {
        name: (REDACTED if name.lower() in _SENSITIVE_HEADERS else value)
        for name, value in headers.items()
    }


def describe_schema(payload: Any, *, depth: int = 0, max_depth: int = 4) -> Any:
    """The *shape* of a response: keys and types, never values.

    Recorded instead of the body so a schema can be reviewed, and pasted into
    a document, without carrying anybody's licensed data with it.
    """
    if depth >= max_depth:
        return "..."
    if isinstance(payload, dict):
        return {k: describe_schema(v, depth=depth + 1, max_depth=max_depth)
                for k, v in list(payload.items())[:60]}
    if isinstance(payload, list):
        if not payload:
            return ["<empty>"]
        return [describe_schema(payload[0], depth=depth + 1, max_depth=max_depth),
                f"<{len(payload)} items>"]
    if payload is None:
        return "null"
    return type(payload).__name__


@dataclass
class CallRecord:
    """One request, for the quota log. Carries no secret and no body."""

    call_number: int
    endpoint: str
    params: dict[str, Any]
    company: str | None
    period: str | None
    status: int | None
    latency_ms: float
    content_type: str = ""
    error: str = ""
    bytes_received: int = 0
    from_cache: bool = False
    at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())

    def summary(self) -> dict[str, Any]:
        return {
            "call": self.call_number,
            "endpoint": self.endpoint,
            "params": self.params,
            "company": self.company,
            "period": self.period,
            "status": self.status,
            "latency_ms": round(self.latency_ms, 1),
            "content_type": self.content_type,
            "bytes": self.bytes_received,
            "from_cache": self.from_cache,
            "error": self.error,
            "at": self.at,
        }


@dataclass
class AskBorsaTestClient:
    """A deliberately small client. Every call is counted and logged."""

    base_url: str
    key: Secret
    auth_style: str = "bearer"
    """``bearer`` (Authorization: Bearer …), ``x-api-key``, or ``query``.
    Supplied by the operator from AskBorsa's documentation — not guessed."""

    auth_param: str = "api_key"
    max_calls: int = 12
    min_interval: float = 2.0
    timeout: float = 30.0
    transport: Callable[[str, dict[str, str], float], tuple[int | None, str, str, str]] | None = None

    calls: list[CallRecord] = field(default_factory=list)
    _cache: dict[tuple[str, str], Any] = field(default_factory=dict)
    _last_request: float = 0.0

    @property
    def used(self) -> int:
        return sum(1 for c in self.calls if not c.from_cache)

    @property
    def remaining(self) -> int:
        return max(0, self.max_calls - self.used)

    def _headers(self) -> dict[str, str]:
        headers = {
            "Accept": "application/json",
            "User-Agent": "OMIE-egxdata/0.1 (EGX research; contact: set OMIE_CONTACT)",
        }
        if self.auth_style == "bearer":
            headers["Authorization"] = f"Bearer {self.key.reveal()}"
        elif self.auth_style == "x-api-key":
            headers["X-API-Key"] = self.key.reveal()
        return headers

    def _url(self, endpoint: str, params: dict[str, Any]) -> str:
        query = dict(params)
        if self.auth_style == "query":
            query[self.auth_param] = self.key.reveal()
        base = self.base_url.rstrip("/") + "/" + endpoint.lstrip("/")
        return f"{base}?{urllib.parse.urlencode(query)}" if query else base

    def _scrub(self, text: str) -> str:
        """Remove the key from any string bound for a log or a record."""
        return redact(text, self.key)

    def _default_transport(
        self, url: str, headers: dict[str, str], timeout: float
    ) -> tuple[int | None, str, str, str]:
        request = urllib.request.Request(url, headers=headers)
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:
                body = response.read().decode("utf-8", "replace")
                return response.status, body, response.headers.get("content-type", ""), ""
        except urllib.error.HTTPError as error:
            body = error.read().decode("utf-8", "replace") if error.fp else ""
            return error.code, body, error.headers.get("content-type", "") if error.headers else "", f"HTTP {error.code}"
        except Exception as error:  # noqa: BLE001
            return None, "", "", f"{type(error).__name__}: {error}"

    def call(
        self,
        endpoint: str,
        params: dict[str, Any] | None = None,
        *,
        company: str | None = None,
        period: str | None = None,
    ) -> tuple[Any, CallRecord]:
        """One documented endpoint. Cached, counted, paced, and redacted."""
        params = dict(params or {})
        cache_key = (endpoint, json.dumps(params, sort_keys=True))
        if cache_key in self._cache:
            record = CallRecord(
                call_number=len(self.calls) + 1, endpoint=endpoint, params=params,
                company=company, period=period, status=200, latency_ms=0.0,
                from_cache=True,
            )
            self.calls.append(record)
            return self._cache[cache_key], record

        if self.used >= self.max_calls:
            raise QuotaExhausted(
                f"the {self.max_calls}-call test ceiling is reached. Raise it "
                "deliberately if the evaluation genuinely needs more; do not "
                "loop past it."
            )

        gap = self.min_interval - (time.monotonic() - self._last_request)
        if gap > 0:
            time.sleep(gap)

        url = self._url(endpoint, params)
        transport = self.transport or self._default_transport
        started = time.monotonic()
        status, body, content_type, error = transport(url, self._headers(), self.timeout)
        latency = (time.monotonic() - started) * 1000
        self._last_request = time.monotonic()

        payload: Any = None
        if body:
            try:
                payload = json.loads(body)
            except ValueError:
                payload = None
                if not error:
                    error = f"response was not JSON ({content_type or 'no content-type'})"

        record = CallRecord(
            call_number=len(self.calls) + 1, endpoint=endpoint, params=params,
            company=company, period=period, status=status, latency_ms=latency,
            content_type=content_type, error=self._scrub(error),
            bytes_received=len(body.encode("utf-8")) if body else 0,
        )
        self.calls.append(record)
        if status == 200 and payload is not None:
            self._cache[cache_key] = payload
        return payload, record

    def quota_log(self) -> list[dict[str, Any]]:
        return [c.summary() for c in self.calls]

    def write_log(self, path: Path) -> Path:
        """Write the quota log. Refuses if anything resembling the key is in it."""
        blob = json.dumps(self.quota_log(), ensure_ascii=False, indent=1)
        if self.key.reveal() in blob:
            raise RuntimeError(
                "refusing to write a log containing the API key. This is a bug "
                "in redaction, not a condition to work around."
            )
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(blob, encoding="utf-8")
        return path
