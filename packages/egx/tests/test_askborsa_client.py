"""The AskBorsa test client: no leaks, no quota overruns, no guessed endpoints.

Every test injects a fake transport. Nothing here reaches the network or
needs a real key, so CI never holds one — which is the property that lets
this run at all.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "tools" / "askborsa"))

from client import (  # noqa: E402
    AskBorsaTestClient,
    CredentialNotFound,
    QuotaExhausted,
    Secret,
    describe_schema,
    load_key,
    safe_headers,
)

KEY = "ab_live_THIS_MUST_NEVER_APPEAR_9f3a21"
BODY = {
    "company": {"ticker": "COMI", "isin": "EGS60121C018"},
    "period": {"label": "FY2025", "start": "2025-01-01", "end": "2025-12-31"},
    "statements": [{"line": "Revenue", "value": 123.0, "unit": "EGP", "scale": 1}],
}


def transport_returning(status=200, payload=None, content_type="application/json", error=""):
    seen: list[tuple[str, dict[str, str]]] = []

    def _t(url: str, headers: dict[str, str], timeout: float):
        seen.append((url, headers))
        body = json.dumps(payload if payload is not None else BODY)
        return status, body, content_type, error

    _t.seen = seen  # type: ignore[attr-defined]
    return _t


def client(**kwargs):
    kwargs.setdefault("base_url", "https://api.example.invalid/v1")
    kwargs.setdefault("key", Secret(KEY))
    kwargs.setdefault("transport", transport_returning())
    kwargs.setdefault("min_interval", 0.0)
    return AskBorsaTestClient(**kwargs)


# ------------------------------------------------------------- secret safety


def test_the_key_never_reaches_the_quota_log() -> None:
    c = client()
    c.call("companies/COMI/statements", {"period": "FY2025"}, company="COMI")
    blob = json.dumps(c.quota_log())
    assert KEY not in blob


def test_the_key_never_reaches_a_written_log(tmp_path: Path) -> None:
    c = client()
    c.call("companies/COMI/statements", {"period": "FY2025"}, company="COMI")
    path = c.write_log(tmp_path / "quota.json")
    assert KEY not in path.read_text()


def test_a_query_style_key_is_not_written_into_the_log() -> None:
    """The nastiest leak: a key in the URL, and the URL in a record."""
    c = client(auth_style="query")
    c.call("statements", {"ticker": "COMI"})
    blob = json.dumps(c.quota_log())
    assert KEY not in blob


def test_write_log_refuses_rather_than_leaking(tmp_path: Path) -> None:
    """If redaction ever regressed, the write must fail, not succeed quietly."""
    c = client()
    c.call("x", {})
    c.calls[0].error = f"boom {KEY}"  # simulate a redaction regression
    with pytest.raises(RuntimeError, match="refusing to write"):
        c.write_log(tmp_path / "q.json")


def test_errors_are_scrubbed_of_the_key() -> None:
    c = client(transport=transport_returning(status=None, error=f"failed for key={KEY}"))
    _, record = c.call("x", {})
    assert KEY not in record.error
    assert "***REDACTED***" in record.error


@pytest.mark.parametrize(
    "headers",
    [
        {"Authorization": f"Bearer {KEY}"},
        {"X-API-Key": KEY},
        {"api-key": KEY},
        {"Cookie": f"sid={KEY}"},
    ],
)
def test_sensitive_headers_are_redacted(headers: dict[str, str]) -> None:
    cleaned = safe_headers(headers)
    assert KEY not in json.dumps(cleaned)
    assert "***REDACTED***" in json.dumps(cleaned)


def test_non_sensitive_headers_survive() -> None:
    cleaned = safe_headers({"Accept": "application/json", "Authorization": "Bearer x"})
    assert cleaned["Accept"] == "application/json"


def test_secret_never_renders_itself() -> None:
    secret = Secret(KEY)
    for rendered in (repr(secret), str(secret), f"{secret}", format(secret)):
        assert KEY not in rendered


def test_load_key_prefers_keyring_and_never_prompts() -> None:
    class FakeKeyring:
        def get_password(self, service: str, name: str) -> str | None:
            return KEY if (service, name) == ("omie", "ASKBORSA_API_KEY") else None

    assert load_key(keyring_module=FakeKeyring(), environ={}).reveal() == KEY

    import inspect
    body = inspect.getsource(load_key).split('"""')[-1]
    assert "input(" not in body and "getpass" not in body


def test_load_key_error_names_the_variable_and_carries_no_value() -> None:
    class Empty:
        def get_password(self, service: str, name: str) -> None:
            return None

    with pytest.raises(CredentialNotFound) as caught:
        load_key(keyring_module=Empty(), environ={})
    message = str(caught.value)
    assert "ASKBORSA_API_KEY" in message
    assert "never read from a file" in message


# ------------------------------------------------------------------- quota


def test_the_call_ceiling_is_enforced() -> None:
    c = client(max_calls=3)
    for i in range(3):
        c.call(f"endpoint/{i}", {})
    assert c.used == 3 and c.remaining == 0
    with pytest.raises(QuotaExhausted):
        c.call("endpoint/4", {})


def test_a_repeated_call_is_served_from_cache_and_costs_nothing() -> None:
    """§14: never re-query a successful endpoint."""
    t = transport_returning()
    c = client(transport=t, max_calls=2)
    c.call("companies/COMI", {"period": "FY2025"})
    c.call("companies/COMI", {"period": "FY2025"})
    assert len(t.seen) == 1, "the second call must not reach the network"
    assert c.used == 1
    assert c.calls[1].from_cache is True


def test_different_params_are_different_calls() -> None:
    t = transport_returning()
    c = client(transport=t, max_calls=5)
    c.call("companies/COMI", {"period": "FY2025"})
    c.call("companies/COMI", {"period": "Q1-2026"})
    assert len(t.seen) == 2
    assert c.used == 2


def test_a_failed_call_is_not_cached() -> None:
    """A 500 must be retryable; caching it would hide a transient failure."""
    t = transport_returning(status=500)
    c = client(transport=t, max_calls=5)
    c.call("x", {})
    c.call("x", {})
    assert len(t.seen) == 2


def test_the_quota_log_records_what_the_brief_asks_for() -> None:
    c = client()
    c.call("companies/COMI/statements", {"period": "FY2025"},
           company="COMI", period="FY2025")
    row = c.quota_log()[0]
    for key in ("call", "endpoint", "company", "period", "status", "latency_ms"):
        assert key in row
    assert row["company"] == "COMI" and row["period"] == "FY2025"


# ------------------------------------------------------------------ schema


def test_schema_description_carries_types_not_values() -> None:
    shape = describe_schema(BODY)
    blob = json.dumps(shape)
    assert "COMI" not in blob, "a schema must not carry licensed values"
    assert "123" not in blob
    assert shape["company"]["ticker"] == "str"
    assert shape["statements"][0]["value"] == "float"


def test_schema_description_marks_list_length_without_the_contents() -> None:
    shape = describe_schema({"rows": [{"a": 1}, {"a": 2}, {"a": 3}]})
    assert shape["rows"][1] == "<3 items>"


def test_schema_description_distinguishes_null_from_absent() -> None:
    assert describe_schema({"x": None})["x"] == "null"


def test_schema_description_is_depth_bounded() -> None:
    deep: dict = {"a": {"b": {"c": {"d": {"e": {"f": 1}}}}}}
    assert "..." in json.dumps(describe_schema(deep))


# -------------------------------------------------------------- no guessing


def test_the_client_contains_no_endpoint_list() -> None:
    """§1: endpoints come from AskBorsa's documentation, never from us."""
    source = Path(__file__).resolve().parents[3] / "tools" / "askborsa" / "client.py"
    text = source.read_text()
    for invented in ("/financials", "/statements/", "/v1/companies", "ENDPOINTS = "):
        assert invented not in text, f"{invented!r} looks like a guessed endpoint"


def test_a_non_json_response_is_reported_not_parsed() -> None:
    c = client(transport=transport_returning(content_type="text/html"))
    payload, record = c.call("x", {})
    # The fake transport still returns JSON text; assert the content type is kept.
    assert record.content_type == "text/html"


def test_html_body_yields_no_payload_and_an_explanatory_error() -> None:
    def html_transport(url, headers, timeout):
        return 200, "<html>login</html>", "text/html", ""

    c = client(transport=html_transport)
    payload, record = c.call("x", {})
    assert payload is None
    assert "not JSON" in record.error
