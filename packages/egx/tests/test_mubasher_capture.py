"""Mubasher page-owned API capture: what to keep, when to stop, where it goes.

Everything here runs on made-up bodies in ``tmp_path``. No browser, no request
and no company data: the tool that drives the browser is deliberately not
imported.
"""

from __future__ import annotations

import gzip
import json
from datetime import datetime, timedelta
from pathlib import Path

import pytest

from egxdata.mubasher_capture import (
    API_MARK,
    RAW_DIR,
    archive_response,
    endpoint_name,
    plan,
    record_stop,
    should_capture,
    stop_reason,
)

API_URL = f"https://english.mubasher.info{API_MARK}statementsTree?company=COMI"
CHART_URL = (
    "https://english.mubasher.info/api/v1/tadawuly/companyPrices/chartData?symbol=COMI"
)
INFORMATION_URL = (
    "https://english.mubasher.info/api/v1/tadawuly/companyProfiles/13337/overview/information"
)
NOW = datetime(2026, 11, 14, 12, 0, 0)


def test_should_capture_only_the_statements_api_path() -> None:
    assert should_capture(API_URL)
    assert not should_capture("https://english.mubasher.info/markets/EGX/stocks/COMI")
    # The mark in a query string is not the page's API path.
    assert not should_capture("https://english.mubasher.info/other?next=" + API_MARK)


def test_should_capture_the_two_overview_answers_and_nothing_else() -> None:
    assert should_capture(CHART_URL)
    assert should_capture(INFORMATION_URL)

    assert not should_capture(
        "https://english.mubasher.info/api/v1/tadawuly/companyProfiles/13337/fairValues?companyId=13337"
    )
    assert not should_capture(
        "https://english.mubasher.info/markets/EGX/stocks/COMI/news/all/1"
    )
    # The query string is not the path.
    assert not should_capture(
        "https://english.mubasher.info/other?next=/api/v1/tadawuly/companyPrices/chartData"
    )


def test_endpoint_name_takes_the_segment_after_the_mark() -> None:
    assert endpoint_name(API_URL) == "statementsTree"
    assert endpoint_name(API_URL + "&year=2025") == "statementsTree"
    assert endpoint_name("https://english.mubasher.info/markets/EGX/stocks/COMI") == "unknown"
    assert endpoint_name(f"https://english.mubasher.info{API_MARK}") == "unknown"


def test_endpoint_name_names_the_two_overview_answers() -> None:
    assert endpoint_name(CHART_URL) == "chartData"
    assert endpoint_name(INFORMATION_URL) == "information"


@pytest.mark.parametrize("status", [401, 403, 429])
def test_a_refusal_status_stops_the_run(status: int) -> None:
    assert stop_reason(status, "https://english.mubasher.info/x", "normal page") == (
        "http 401/403/429"
    )


def test_a_sign_in_redirect_stops_the_run() -> None:
    for final_url in (
        "https://english.mubasher.info/signin?next=/x",
        "https://english.mubasher.info/Sign-In",
        "https://english.mubasher.info/login",
    ):
        assert stop_reason(200, final_url, "any page") == "sign-in page"


def test_captcha_and_challenge_text_stop_the_run() -> None:
    assert stop_reason(200, "https://english.mubasher.info/x", "Please solve the CAPTCHA") == (
        "captcha"
    )
    assert stop_reason(200, "https://english.mubasher.info/x", "Just a moment...") == "challenge"
    assert stop_reason(200, "https://english.mubasher.info/x", "cf-challenge") == "challenge"


def test_a_registration_wall_stops_the_run() -> None:
    text = "Complete Your Registration\nTo continue with this action, please complete your account registration."
    assert stop_reason(200, "https://english.mubasher.info/markets/EGX/stocks/COMI", text) == "registration wall"


def test_a_normal_page_does_not_stop_the_run() -> None:
    assert stop_reason(200, "https://english.mubasher.info/x", "Income Statement") is None
    assert stop_reason(None, "https://english.mubasher.info/x", "") is None


def test_archive_response_keeps_the_exact_bytes_and_indexes_them(tmp_path: Path) -> None:
    body = b'{"statements": [{"name": "Income Statement"}]}'

    saved = archive_response(tmp_path, "comi", API_URL, body, NOW)

    assert saved is not None
    assert saved.parent == tmp_path / RAW_DIR / "COMI"
    assert gzip.decompress(saved.read_bytes()) == body

    lines = (tmp_path / RAW_DIR / "index.jsonl").read_text(encoding="utf-8").splitlines()
    assert len(lines) == 1
    record = json.loads(lines[0])
    assert record["ticker"] == "comi"
    assert record["url"] == API_URL
    assert record["endpoint"] == "statementsTree"
    assert len(record["sha256"]) == 64
    assert record["bytes"] == len(body)
    assert record["captured_at"] == NOW.isoformat()


def test_archive_response_records_which_page_was_visited(tmp_path: Path) -> None:
    saved = archive_response(
        tmp_path, "COMI", INFORMATION_URL, b'{"data": {}}', NOW, page="overview"
    )

    assert saved is not None
    lines = (tmp_path / RAW_DIR / "index.jsonl").read_text(encoding="utf-8").splitlines()
    record = json.loads(lines[0])
    assert record["page"] == "overview"
    assert record["endpoint"] == "information"


def test_the_same_body_is_a_duplicate_with_no_second_index_line(tmp_path: Path) -> None:
    body = b'{"statements": []}'

    assert archive_response(tmp_path, "COMI", API_URL, body, NOW) is not None
    assert archive_response(tmp_path, "COMI", API_URL, body, NOW) is None

    lines = (tmp_path / RAW_DIR / "index.jsonl").read_text(encoding="utf-8").splitlines()
    assert len(lines) == 1


def test_plan_skips_recent_captures_keeps_order_and_caps_the_run(tmp_path: Path) -> None:
    archive_response(tmp_path, "RECENT", API_URL, b'"recent"', NOW - timedelta(days=10))
    archive_response(tmp_path, "OLD", API_URL, b'"old"', NOW - timedelta(days=100))

    tickers = ["RECENT", "OLD", "NEVER1", "NEVER2"]
    assert plan(tmp_path, tickers, NOW) == ["OLD", "NEVER1", "NEVER2"]
    assert plan(tmp_path, tickers, NOW, max_per_run=2) == ["OLD", "NEVER1"]


def test_plan_is_per_page(tmp_path: Path) -> None:
    archive_response(
        tmp_path, "COMI", API_URL, b'"statements"', NOW - timedelta(days=10)
    )

    assert plan(tmp_path, ["COMI"], NOW, page="statements") == []
    assert plan(tmp_path, ["COMI"], NOW, page="overview") == ["COMI"]


def test_an_index_line_without_a_page_counts_as_statements(tmp_path: Path) -> None:
    index = tmp_path / RAW_DIR / "index.jsonl"
    index.parent.mkdir(parents=True)
    index.write_text(
        json.dumps(
            {"ticker": "COMI", "captured_at": (NOW - timedelta(days=10)).isoformat()}
        )
        + "\n",
        encoding="utf-8",
    )

    assert plan(tmp_path, ["COMI"], NOW, page="statements") == []
    assert plan(tmp_path, ["COMI"], NOW, page="overview") == ["COMI"]


def test_record_stop_appends_a_parseable_line(tmp_path: Path) -> None:
    record_stop(tmp_path, "COMI", "captcha", NOW)

    lines = (tmp_path / RAW_DIR / "stops.jsonl").read_text(encoding="utf-8").splitlines()
    assert len(lines) == 1
    assert json.loads(lines[0]) == {
        "ticker": "COMI",
        "reason": "captcha",
        "at": NOW.isoformat(),
    }
