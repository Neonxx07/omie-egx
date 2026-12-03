"""The narrow HTTP surface every adapter depends on, instead of importing
``requests`` directly into each adapter. Tests inject a fake satisfying this
Protocol instead of hitting the network — this repo ships code that
acquires data, never data itself (docs/BRIEF.md §3), and never depends on a
live external endpoint or a real credential to be tested (ADR 0019).
"""

from typing import Any, Protocol


class HttpResponse(Protocol):
    def raise_for_status(self) -> None: ...
    def json(self) -> Any: ...


class HttpClient(Protocol):
    def get(self, url: str, params: dict[str, str] | None = None) -> HttpResponse: ...
