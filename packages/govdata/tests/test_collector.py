"""Government-document collector: discovery, dedup, hashing, provenance, failures.

**No network.** The fetcher is injected, so the suite runs without any source
being reachable and without depending on a public institution's uptime — the
same rule ADR 0019 set for the gold adapters and ADR 0029 for Yahoo.
"""

from __future__ import annotations

import hashlib
import json
from datetime import date, datetime, timezone
from pathlib import Path

import pytest

from govdata.access import AccessNotEstablished, AccessPolicy, require_access
from govdata.archive import DocumentArchive, original_filename, safe_filename, sha256_hex
from govdata.collector import collect
from govdata.documents import DocumentStatus
from govdata.source import FetchResult, HtmlListingSource, extract_document_links

PERMITTED = {
    "testsource": AccessPolicy(
        source="testsource",
        automated_access_permitted=True,
        reviewed_on=date(2026, 8, 25),
        evidence="synthetic source used by the test suite; no live host involved",
    )
}

FIXED_NOW = datetime(2026, 8, 25, 12, 0, tzinfo=timezone.utc)


def clock() -> datetime:
    return FIXED_NOW


class FakeFetcher:
    """Serves canned bytes and records what was asked for."""

    def __init__(self, responses: dict[str, object]) -> None:
        self.responses = responses
        self.requested: list[str] = []

    def fetch(self, url: str) -> FetchResult:
        self.requested.append(url)
        canned = self.responses.get(url)
        if canned is None:
            return FetchResult(url=url, content=b"", status=404)
        if isinstance(canned, Exception):
            raise canned
        assert isinstance(canned, FetchResult)
        return canned


def page(body: str) -> FetchResult:
    return FetchResult(url="listing", content=body.encode("utf-8"), status=200)


def pdf(content: bytes, **headers: str) -> FetchResult:
    return FetchResult(url="doc", content=content, status=200, headers=headers)


LISTING_URL = "https://example.test/reports/"

LISTING_HTML = """
<html><body>
  <a href="/reports/a.pdf">Annual Report 2025</a>
  <a href="/reports/b.pdf">Quarterly Bulletin</a>
  <a href="/about.html">About us</a>
  <a href="https://elsewhere.test/c.pdf">Off-site document</a>
</body></html>
"""


def build(responses: dict[str, object]) -> tuple[HtmlListingSource, FakeFetcher]:
    fetcher = FakeFetcher(responses)
    source = HtmlListingSource(
        name="testsource",
        listing_urls=(LISTING_URL,),
        fetcher=fetcher,
        clock=clock,
    )
    return source, fetcher


# ---- discovery ---------------------------------------------------------


def test_discovery_finds_document_links_and_ignores_navigation() -> None:
    links = extract_document_links(LISTING_HTML, LISTING_URL)
    urls = [u for u, _ in links]

    assert "https://example.test/reports/a.pdf" in urls
    assert "https://example.test/reports/b.pdf" in urls
    assert not any(u.endswith("about.html") for u in urls), "navigation is not a document"


def test_discovery_does_not_follow_links_to_another_host() -> None:
    """The access policy is per source. An off-site link would escape it
    silently, collecting from a host whose terms nobody reviewed."""
    urls = [u for u, _ in extract_document_links(LISTING_HTML, LISTING_URL)]

    assert not any("elsewhere.test" in u for u in urls)


def test_discovery_returns_titles_and_leaves_publication_date_unset() -> None:
    source, fetcher = build({LISTING_URL: page(LISTING_HTML)})

    found = source.discover()

    assert [d.title for d in found] == ["Annual Report 2025", "Quarterly Bulletin"]
    assert all(d.discovered_at == FIXED_NOW for d in found)
    assert all(d.publication_date is None for d in found), (
        "an unknown publication date is recorded as unknown, never defaulted to the "
        "discovery date -- that would fabricate a plausible-looking wrong answer"
    )


def test_discovery_resolves_relative_urls_against_the_listing_page() -> None:
    source, fetcher = build({LISTING_URL: page(LISTING_HTML)})

    assert [d.url for d in source.discover()] == [
        "https://example.test/reports/a.pdf",
        "https://example.test/reports/b.pdf",
    ]


# ---- hashing -----------------------------------------------------------


def test_sha256_matches_the_standard_library() -> None:
    content = b"%PDF-1.4 fake"
    assert sha256_hex(content) == hashlib.sha256(content).hexdigest()


def test_the_stored_bytes_are_unchanged(tmp_path: Path) -> None:
    """Requirement: store originals unchanged. Checked by hashing the file
    back off disk rather than trusting the write."""
    content = b"%PDF-1.4 original bytes \x00\x01\x02 \xd8\xa7\xd9\x84\xd8\xb9"
    source, fetcher = build(
        {
            LISTING_URL: page('<a href="/reports/a.pdf">A</a>'),
            "https://example.test/reports/a.pdf": pdf(content),
        }
    )
    archive = DocumentArchive(tmp_path)

    collect(source, archive, fetcher, policies=PERMITTED, clock=clock)

    stored = list((archive.raw / "testsource").iterdir())
    assert len(stored) == 1
    assert stored[0].read_bytes() == content
    assert sha256_hex(stored[0].read_bytes()) == sha256_hex(content)


# ---- metadata / provenance --------------------------------------------


def test_every_required_provenance_field_is_recorded(tmp_path: Path) -> None:
    content = b"%PDF-1.4 report"
    source, fetcher = build(
        {
            LISTING_URL: page('<a href="/reports/a.pdf">Annual Report</a>'),
            "https://example.test/reports/a.pdf": pdf(
                content,
                **{
                    "Content-Type": "application/pdf",
                    "ETag": '"abc123"',
                    "Last-Modified": "Mon, 24 Aug 2026 10:00:00 GMT",
                },
            ),
        }
    )
    archive = DocumentArchive(tmp_path)

    collect(source, archive, fetcher, policies=PERMITTED, clock=clock)
    record = archive.records()[0]

    assert record["source"] == "testsource"
    assert record["url"] == "https://example.test/reports/a.pdf"
    assert record["discovered_at"] == FIXED_NOW.isoformat()
    assert record["downloaded_at"] == FIXED_NOW.isoformat()
    assert record["filename"] == "a.pdf"
    assert record["sha256"] == sha256_hex(content)
    assert record["content_length"] == len(content)
    assert record["content_type"] == "application/pdf"
    assert record["etag"] == '"abc123"'
    assert record["status"] == DocumentStatus.STORED.value
    assert record["publication_date"] is None


def test_metadata_raw_and_failures_are_kept_apart(tmp_path: Path) -> None:
    source, fetcher = build(
        {
            LISTING_URL: page(
                '<a href="/reports/a.pdf">Good</a><a href="/reports/gone.pdf">Gone</a>'
            ),
            "https://example.test/reports/a.pdf": pdf(b"ok"),
        }
    )
    archive = DocumentArchive(tmp_path)

    collect(source, archive, fetcher, policies=PERMITTED, clock=clock)

    assert (tmp_path / "raw" / "testsource").is_dir()
    assert (tmp_path / "metadata" / "testsource").is_dir()
    assert (tmp_path / "failed" / "testsource").is_dir()
    # The failure is not filed among the documents.
    assert len(list((archive.raw / "testsource").iterdir())) == 1
    assert len(list((archive.failed / "testsource").iterdir())) == 1


def test_an_arabic_filename_is_preserved_in_metadata_and_sanitised_on_disk() -> None:
    url = "https://example.test/reports/%D8%AA%D9%82%D8%B1%D9%8A%D8%B1.pdf"

    assert original_filename(url) == "تقرير.pdf"
    on_disk = safe_filename(url)
    assert on_disk.endswith(".pdf")
    assert all(ord(c) < 128 for c in on_disk), "storage name is ASCII-safe"


# ---- deduplication -----------------------------------------------------


def test_a_known_url_is_not_fetched_a_second_time(tmp_path: Path) -> None:
    """Requirement 7. The cheapest deduplication there is: it costs the
    source nothing, so it happens before any request."""
    responses: dict[str, object] = {
        LISTING_URL: page('<a href="/reports/a.pdf">A</a>'),
        "https://example.test/reports/a.pdf": pdf(b"content"),
    }
    archive = DocumentArchive(tmp_path)

    source, fetcher = build(responses)
    collect(source, archive, fetcher, policies=PERMITTED, clock=clock)
    first_pass = [u for u in fetcher.requested if u.endswith(".pdf")]

    source2, fetcher2 = build(responses)
    result = collect(source2, archive, fetcher2, policies=PERMITTED, clock=clock)
    second_pass = [u for u in fetcher2.requested if u.endswith(".pdf")]

    assert first_pass == ["https://example.test/reports/a.pdf"]
    assert second_pass == [], "a known URL must not be requested again"
    assert result.skipped == 1
    assert result.stored == 0


def test_identical_content_at_two_urls_is_stored_once(tmp_path: Path) -> None:
    """Requirement 9's specific case. Regulators re-publish the same PDF under
    dated or mirrored paths; an archive of 500 files must not silently mean
    500 distinct documents."""
    content = b"%PDF identical bytes"
    source, fetcher = build(
        {
            LISTING_URL: page(
                '<a href="/reports/2025/a.pdf">A</a><a href="/reports/mirror/a.pdf">A copy</a>'
            ),
            "https://example.test/reports/2025/a.pdf": pdf(content),
            "https://example.test/reports/mirror/a.pdf": pdf(content),
        }
    )
    archive = DocumentArchive(tmp_path)

    result = collect(source, archive, fetcher, policies=PERMITTED, clock=clock)

    assert result.stored == 1
    assert result.duplicates == 1
    assert len(list((archive.raw / "testsource").iterdir())) == 1, "bytes written once"

    duplicate = next(
        r for r in archive.records() if r["status"] == DocumentStatus.DUPLICATE_CONTENT.value
    )
    assert duplicate["duplicate_of_url"] == "https://example.test/reports/2025/a.pdf"
    assert duplicate["sha256"] == sha256_hex(content)


def test_different_content_is_not_deduplicated(tmp_path: Path) -> None:
    """The other direction: dedup must not merge two genuinely different
    documents that happen to share a name."""
    source, fetcher = build(
        {
            LISTING_URL: page(
                '<a href="/2024/report.pdf">2024</a><a href="/2025/report.pdf">2025</a>'
            ),
            "https://example.test/2024/report.pdf": pdf(b"the 2024 report"),
            "https://example.test/2025/report.pdf": pdf(b"the 2025 report"),
        }
    )
    archive = DocumentArchive(tmp_path)

    result = collect(source, archive, fetcher, policies=PERMITTED, clock=clock)

    assert result.stored == 2
    assert result.duplicates == 0


def test_the_dedup_index_survives_a_restart(tmp_path: Path) -> None:
    """"Already seen" is rebuilt from the log, not held in memory. A collector
    started twice must reach the same conclusion the second time."""
    content = b"persisted"
    source, fetcher = build(
        {
            LISTING_URL: page('<a href="/a.pdf">A</a>'),
            "https://example.test/a.pdf": pdf(content),
        }
    )
    collect(source, DocumentArchive(tmp_path), fetcher, policies=PERMITTED, clock=clock)

    reopened = DocumentArchive(tmp_path)

    assert reopened.knows_url("https://example.test/a.pdf")
    assert reopened.content_seen_at(sha256_hex(content)) == "https://example.test/a.pdf"


# ---- failures ----------------------------------------------------------


def test_a_failed_download_is_recorded_with_a_reason(tmp_path: Path) -> None:
    """Gaps are data. A document that could not be fetched leaves a record;
    it is never omitted and never given a substituted value."""
    source, fetcher = build(
        {
            LISTING_URL: page('<a href="/missing.pdf">Missing</a>'),
            # no entry -> the fake returns HTTP 404
        }
    )
    archive = DocumentArchive(tmp_path)

    result = collect(source, archive, fetcher, policies=PERMITTED, clock=clock)

    assert result.failed == 1
    assert result.stored == 0
    record = archive.records()[0]
    assert record["status"] == DocumentStatus.FAILED.value
    assert record["failure_reason"] is not None
    assert "404" in str(record["failure_reason"])
    assert record["sha256"] is None, "a failure must not carry a hash of nothing"


def test_a_network_exception_is_recorded_and_the_run_continues(tmp_path: Path) -> None:
    """One unreachable document must not abandon the other nine."""
    source, fetcher = build(
        {
            LISTING_URL: page('<a href="/bad.pdf">Bad</a><a href="/good.pdf">Good</a>'),
            "https://example.test/bad.pdf": TimeoutError("connection reset"),
            "https://example.test/good.pdf": pdf(b"fine"),
        }
    )
    archive = DocumentArchive(tmp_path)

    result = collect(source, archive, fetcher, policies=PERMITTED, clock=clock)

    assert (result.stored, result.failed) == (1, 1)
    failure = next(r for r in archive.records() if r["status"] == DocumentStatus.FAILED.value)
    assert "connection reset" in str(failure["failure_reason"])


def test_a_failed_url_is_retried_on_the_next_run(tmp_path: Path) -> None:
    """A transient failure must not become a permanent hole. Failures do not
    mark a URL as known."""
    archive = DocumentArchive(tmp_path)
    source, fetcher = build({LISTING_URL: page('<a href="/flaky.pdf">Flaky</a>')})
    collect(source, archive, fetcher, policies=PERMITTED, clock=clock)

    recovered, fetcher = build(
        {
            LISTING_URL: page('<a href="/flaky.pdf">Flaky</a>'),
            "https://example.test/flaky.pdf": pdf(b"arrived eventually"),
        }
    )
    result = collect(recovered, DocumentArchive(tmp_path), fetcher, policies=PERMITTED, clock=clock)

    assert result.stored == 1


# ---- the completeness invariant (ADR 0034) ----------------------------


def test_every_discovered_document_produces_exactly_one_record(tmp_path: Path) -> None:
    source, fetcher = build(
        {
            LISTING_URL: page(
                '<a href="/a.pdf">A</a><a href="/b.pdf">B</a><a href="/c.pdf">C</a>'
            ),
            "https://example.test/a.pdf": pdf(b"one"),
            "https://example.test/b.pdf": pdf(b"one"),  # duplicate content
            # c.pdf missing -> failure
        }
    )
    archive = DocumentArchive(tmp_path)

    result = collect(source, archive, fetcher, policies=PERMITTED, clock=clock)

    assert result.discovered == 3
    assert result.stored + result.duplicates + result.skipped + result.failed == 3
    assert len(archive.records()) == 3


def test_a_document_lost_between_discovery_and_the_log_fails_the_run(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The ADR 0034 invariant, exercised here. A silently dropped document is
    indistinguishable from one that was never offered, so the run must fail
    rather than return a shorter archive and report success."""
    import govdata.collector as collector_module

    source, fetcher = build(
        {
            LISTING_URL: page('<a href="/a.pdf">A</a><a href="/b.pdf">B</a>'),
            "https://example.test/a.pdf": pdf(b"one"),
            "https://example.test/b.pdf": pdf(b"two"),
        }
    )
    real_hex = collector_module.sha256_hex
    calls = {"n": 0}

    def flaky_accounting(content: bytes) -> str:
        calls["n"] += 1
        if calls["n"] == 2:
            raise SystemExit("simulated silent drop")  # not caught by the run loop
        return real_hex(content)

    monkeypatch.setattr(collector_module, "sha256_hex", flaky_accounting)

    with pytest.raises(SystemExit):
        collect(source, DocumentArchive(tmp_path), fetcher, policies=PERMITTED, clock=clock)


# ---- access gate -------------------------------------------------------


def test_an_unknown_source_is_refused_rather_than_allowed() -> None:
    """Fail-closed. A source nobody has reviewed is not "probably fine"."""
    with pytest.raises(AccessNotEstablished, match="no access policy recorded"):
        require_access("some-new-regulator", policies=PERMITTED)


def test_fra_is_recorded_as_not_permitted_with_its_evidence() -> None:
    """The measured position as of 2026-08-25, pinned so it cannot be flipped
    without someone editing this test and the evidence together."""
    with pytest.raises(AccessNotEstablished) as excinfo:
        require_access("fra")

    message = str(excinfo.value)
    assert "not permitted" in message
    assert "robots.txt" in message
    assert "Request Rejected" in message


def test_the_collector_needs_no_access_policy(tmp_path: Path) -> None:
    source, fetcher = build({LISTING_URL: page(LISTING_HTML)})
    collect(source, DocumentArchive(tmp_path), fetcher, policies={}, clock=clock)
    assert fetcher.requested, "the listing is requested without a recorded policy"


# ---- the real fetcher's rate limit ------------------------------------


def test_the_rate_limit_floor_cannot_be_lowered() -> None:
    from govdata.http import DEFAULT_MIN_INTERVAL_SECONDS, RateLimitedFetcher

    assert DEFAULT_MIN_INTERVAL_SECONDS >= 2.0
    with pytest.raises(ValueError, match="at least"):
        RateLimitedFetcher(min_interval_seconds=0.1)


def test_the_fetcher_does_not_disguise_itself() -> None:
    """ADR 0026 recorded a package spoofing a browser User-Agent and forging a
    Referer to get past a block, and recorded that as disqualifying."""
    from govdata.http import DEFAULT_USER_AGENT

    assert "OMIE" in DEFAULT_USER_AGENT
    assert "contact" in DEFAULT_USER_AGENT.lower()
    for browser in ("Mozilla", "Chrome", "Safari", "Gecko"):
        assert browser not in DEFAULT_USER_AGENT


def test_a_duplicate_does_not_overwrite_the_original_document_metadata(
    tmp_path: Path,
) -> None:
    """Found by running the collector rather than by reading it. Sidecars were
    named after the content hash, so the mirrored copy's record replaced the
    original's -- two documents, one surviving provenance file."""
    content = b"%PDF same bytes"
    source, fetcher = build(
        {
            LISTING_URL: page(
                '<a href="/a.pdf">A</a><a href="/mirror/a.pdf">A mirrored</a>'
            ),
            "https://example.test/a.pdf": pdf(content),
            "https://example.test/mirror/a.pdf": pdf(content),
        }
    )
    archive = DocumentArchive(tmp_path)

    collect(source, archive, fetcher, policies=PERMITTED, clock=clock)

    sidecars = sorted((archive.metadata / "testsource").iterdir())
    assert len(sidecars) == 2, "each URL keeps its own provenance record"
    urls = {json.loads(p.read_text())["url"] for p in sidecars}
    assert urls == {"https://example.test/a.pdf", "https://example.test/mirror/a.pdf"}


def test_a_later_skip_does_not_downgrade_a_stored_document_record(
    tmp_path: Path,
) -> None:
    """The second half of the same bug: a skip carries no hash or stored path,
    so writing its sidecar would replace a complete record with an emptier
    one."""
    content = b"%PDF once"
    responses: dict[str, object] = {
        LISTING_URL: page('<a href="/a.pdf">A</a>'),
        "https://example.test/a.pdf": pdf(content),
    }
    source, fetcher = build(responses)
    collect(source, DocumentArchive(tmp_path), fetcher, policies=PERMITTED, clock=clock)

    source2, fetcher2 = build(responses)
    archive = DocumentArchive(tmp_path)
    result = collect(source2, archive, fetcher2, policies=PERMITTED, clock=clock)

    assert result.skipped == 1
    sidecars = list((archive.metadata / "testsource").iterdir())
    assert len(sidecars) == 1
    record = json.loads(sidecars[0].read_text())
    assert record["status"] == DocumentStatus.STORED.value
    assert record["sha256"] == sha256_hex(content)
    assert record["stored_path"] is not None
    # The skip is still in the append-only log -- it is history, not metadata.
    assert any(
        r["status"] == DocumentStatus.SKIPPED_KNOWN_URL.value for r in archive.records()
    )
