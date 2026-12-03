"""News Catcher + News Reader, end to end and piece by piece.

SYNTHETIC — every disclosure, feed, company, ticker and ISIN below is
invented for testing. None is market data or a real publication.
"""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from news.bridge import to_event
from news.catcher import Catcher, Request, Response, missing_data_report
from news.dedup import cluster_stories
from news.model import ClaimKind, ClaimStatus, NewsSource, SourceKind, Verdict
from news.parse_egx import CAIRO, parse_news_search
from news.parse_rss import MalformedFeed, parse_feed
from news.reader import Gazetteer, Issuer, isin_is_valid, read_item
from news.store import NewsStore

UTC = timezone.utc


def make_isin(body11: str) -> str:
    """Append the ISO 6166 check digit — for synthetic ISINs only."""
    for d in "0123456789":
        if isin_is_valid(body11 + d):
            return body11 + d
    raise AssertionError("unreachable")


SYN_ISIN = make_isin("EGS0000SYN1")      # synthetic issuer
ONE_ISIN = make_isin("EGS0000ONE1")      # synthetic issuer whose ticker is a common word

GAZ = Gazetteer([
    Issuer(SYN_ISIN, "SYNH", "Synthetic Holding", "شركة سينثتك القابضة", "Industrials"),
    Issuer(ONE_ISIN, "ONE", "One Synthetic Co", "شركة وان", "Real Estate"),
])

EGX = NewsSource("egx_disclosures", SourceKind.EGX_BFF, "https://example.invalid/news-search",
                 "Egyptian Exchange", ("en", "ar"), Verdict.COLLECT_FULLTEXT, "test",
                 authoritative=True, min_interval_s=0.0)
RSS = NewsSource("synthetic_rss", SourceKind.RSS, "https://example.invalid/feed",
                 "Synthetic Daily", ("ar",), Verdict.COLLECT_METADATA, "test", min_interval_s=0.0)


def disclosure(content_en: str, content_ar: str, code: str = "900001",
               stamp: str = "2022-02-28T15:44:23") -> bytes:
    row = {"code": code, "dateStamp": stamp,
           "heading": "Synthetic Holding (SYNH.CA) - Rights Issue",
           "headingArabic": "شركة سينثتك القابضة - حق الاكتتاب في زيادة رأس المال",
           "content": content_en, "contentArabic": content_ar,
           "section": "Capital Change          ", "isin": SYN_ISIN,
           "companyName": "شركة سينثتك القابضة", "companyNameArabic": "Synthetic Holding",
           "attachments": "[]"}
    return json.dumps({"data": [row], "success": True}).encode()


V1_EN = (f"Company: Synthetic Holding ISIN Code: {SYN_ISIN} Subscription Price: 2.50 EGP "
         "Entitled to Rights Issue till 20/03/2022")
V1_AR = "سعر الاكتتاب: ٢٫٥٠ جنيه، الحق في الاكتتاب حتى ٢٠/٠٣/٢٠٢٢"
V2_EN = V1_EN.replace("2.50 EGP", "2.40 EGP")            # the correction
V2_AR = V1_AR.replace("٢٫٥٠", "٢٫٤٠")

FEED = """<?xml version="1.0" encoding="utf-8"?>
<rss version="2.0"><channel><title>Synthetic Daily</title>
<item><title>شركة سينثيتك القابضة: حق الاكتتاب في زيادة رأس المال</title>
<link>https://example.invalid/a/1?utm_source=x</link><guid>syn-1</guid>
<description>تفتح سينثتك باب الاكتتاب، وسهم ONE يرتفع أيضا</description>
<pubDate>Mon, 28 Feb 2022 14:10:00 +0000</pubDate></item>
</channel></rss>""".encode()


class Clock:
    def __init__(self, start: datetime) -> None:
        self.now = start

    def __call__(self) -> datetime:
        return self.now


def catcher(tmp_path: Path, sources, responses, clock: Clock) -> Catcher:
    queue = list(responses)

    def fetch(request: Request) -> Response:
        return queue.pop(0)
    return Catcher(sources, fetch, NewsStore(tmp_path / "news"), clock, lambda s: None,
                   tmp_path / "news" / "health.json")


# ---------------------------------------------------------------- the end-to-end test

def test_end_to_end_disclosure_correction_cluster_claims_event(tmp_path: Path) -> None:
    clock = Clock(datetime(2022, 2, 28, 14, 0, tzinfo=UTC))
    c = catcher(tmp_path, [EGX, RSS],
                [Response(200, disclosure(V1_EN, V1_AR)), Response(200, FEED)], clock)
    runs = c.run()
    assert [(r.source, r.status, r.new) for r in runs] == [("egx_disclosures", "ok", 1),
                                                          ("synthetic_rss", "ok", 1)]

    # 1-2. A correction is a new version; first-seen stays version 1's.
    clock.now += timedelta(hours=3)
    c.fetch = lambda request: Response(200, disclosure(V2_EN, V2_AR))   # type: ignore[assignment]
    c.sources = [EGX]
    assert c.run()[0].updated == 1
    item = c.store.latest(f"egx_disclosures:900001")
    assert item is not None and item.version == 2
    assert item.first_seen_at == datetime(2022, 2, 28, 14, 0, tzinfo=UTC)
    assert item.supersedes_sha256 is not None
    assert [v.version for v in c.store.history() if v.key == item.key] == [1, 2]

    # 3. The RSS copy with an Arabic title variant clusters with the disclosure.
    clusters = cluster_stories(c.store.items())
    assert len(clusters) == 1 and len(clusters[0].members) == 2
    assert clusters[0].links[0][2] == "title_shingles"

    # 4. Claims.
    claims = read_item(item, GAZ)
    isin = [x for x in claims if x.field == "isin"]
    assert isin[0].kind is ClaimKind.REPORTED_FACT and isin[0].value == SYN_ISIN
    etype = [x for x in claims if x.field == "event_type" and x.status is ClaimStatus.ACCEPTED]
    assert [x.value for x in etype] == ["rights_issue"]
    figures = sorted((x.value, x.unit, x.text_field) for x in claims
                     if x.field == "figure" and x.status is ClaimStatus.ACCEPTED)
    assert figures == [(2.4, "EGP", "summary"), (2.4, "EGP", "summary_alt")]
    dates = {(x.value, x.role, x.text_field) for x in claims if x.field == "date"}
    assert ("2022-03-20", "effective", "summary_alt") in dates, "Arabic-Indic date read"
    assert ("2022-03-20", "effective", "summary") in dates
    assert any(x.field == "sector" and x.value == "Industrials" for x in claims)

    rss_item = c.store.latest("synthetic_rss:syn-1")
    assert rss_item is not None
    rss_claims = read_item(rss_item, GAZ)
    one = [x for x in rss_claims if x.field == "ticker"]
    assert one and one[0].status is ClaimStatus.AMBIGUOUS and one[0].value is None
    assert one[0].candidates == (ONE_ISIN,)

    # 5. One event, at publication time (Cairo), with the other times in metadata.
    bridged = to_event(item, claims, EGX, GAZ, cluster_keys=clusters[0].members)
    assert bridged.event is not None, bridged.reason
    event = bridged.event
    assert event.timestamp == datetime(2022, 2, 28, 15, 44, 23, tzinfo=CAIRO)
    assert event.entity is not None and event.entity.ticker == "SYNH"
    assert event.metadata["first_seen_at"] == "2022-02-28T14:00:00+00:00"
    assert event.metadata["effective_at"] == "2022-03-20"
    assert event.metadata["timestamp_basis"].startswith("published_at")
    assert event.metadata["item_version"] == 2

    # The RSS copy alone does not become a second event: no accepted event type.
    assert to_event(rss_item, rss_claims, RSS, GAZ).event is None


# ---------------------------------------------------------------- catcher

def test_a_block_is_recorded_and_the_next_page_is_asked(tmp_path: Path) -> None:
    calls: list[Request] = []

    def fetch(request: Request) -> Response:
        calls.append(request)
        return Response(200, b"<html><title>Request Rejected</title></html>")
    c = Catcher([EGX], fetch, NewsStore(tmp_path), Clock(datetime(2026, 1, 4, tzinfo=UTC)),
                lambda s: None, tmp_path / "h.json", egx_pages=3)
    run = c.run()[0]
    assert run.status == "blocked" and len(calls) == 3


def test_timeouts_are_retried_with_backoff_then_recorded(tmp_path: Path) -> None:
    sleeps: list[float] = []
    queue = [Response(None, b"", "TimeoutError"), Response(503, b""), Response(200, FEED)]
    slow = NewsSource("slow", SourceKind.RSS, "https://example.invalid/f", "S", ("ar",),
                      Verdict.COLLECT_METADATA, "test", min_interval_s=2.0)
    c = Catcher([slow], lambda r: queue.pop(0), NewsStore(tmp_path),
                Clock(datetime(2026, 1, 4, tzinfo=UTC)), sleeps.append, tmp_path / "h.json")
    run = c.run()[0]
    assert run.status == "ok" and run.requests == 3 and sleeps == [2.0, 4.0]


def test_a_source_without_a_feed_is_not_fetched(tmp_path: Path) -> None:
    home = NewsSource("u", SourceKind.RSS, "https://example.invalid", "U", ("en",),
                      Verdict.COLLECT_METADATA, "test", feed=False)

    def fetch(request: Request) -> Response:
        raise AssertionError("must not fetch")
    c = Catcher([home], fetch, NewsStore(tmp_path), Clock(datetime(2026, 1, 4, tzinfo=UTC)),
                lambda s: None, tmp_path / "h.json")
    assert c.run()[0].status == "no_feed"


def test_an_outage_is_reported_by_source_health(tmp_path: Path) -> None:
    clock = Clock(datetime(2026, 1, 4, tzinfo=UTC))
    c = catcher(tmp_path, [RSS], [Response(200, FEED)], clock)
    c.run()
    clock.now += timedelta(days=3)
    c.fetch = lambda r: Response(None, b"", "TimeoutError")   # type: ignore[assignment]
    c.retries = 0
    c.run()
    report = missing_data_report([RSS], c.health, clock.now)
    flags = report[0]["flags"]
    assert any("consecutive failure" in f for f in flags)
    assert any("staleness" in f for f in flags)
    reloaded = Catcher([RSS], c.fetch, c.store, clock, lambda s: None, tmp_path / "news" / "health.json")
    assert reloaded.health["synthetic_rss"].consecutive_failures == 1, "health persists"


def test_a_malformed_feed_is_a_recorded_failure(tmp_path: Path) -> None:
    c = catcher(tmp_path, [RSS], [Response(200, b"<rss><channel><item>")],
                Clock(datetime(2026, 1, 4, tzinfo=UTC)))
    run = c.run()[0]
    assert run.status == "malformed" and run.new == 0


# ---------------------------------------------------------------- parsers and store

def test_entity_declarations_are_refused() -> None:
    bomb = b'<?xml version="1.0"?><!DOCTYPE x [<!ENTITY a "aaaa">]><rss><channel/></rss>'
    with pytest.raises(MalformedFeed, match="refused"):
        parse_feed(bomb, keep_body=False)


def test_rss_full_text_is_never_read_and_offsetless_dates_are_not_assumed() -> None:
    feed = b"""<rss version="2.0" xmlns:content="http://purl.org/rss/1.0/modules/content/"><channel>
    <item><title>T</title><link>https://example.invalid/x</link><guid>g</guid>
    <description>Short excerpt.</description><content:encoded>FULL ARTICLE TEXT</content:encoded>
    <pubDate>28 Feb 2022 14:10:00</pubDate></item></channel></rss>"""
    [draft] = parse_feed(feed, keep_body=False)
    assert draft.body is None and "FULL ARTICLE" not in draft.summary
    assert draft.published_at is None and draft.published_at_raw == "28 Feb 2022 14:10:00"


def test_egx_time_is_cairo_local_and_the_swapped_name_fields_are_ignored() -> None:
    [draft] = parse_news_search(json.loads(disclosure(V1_EN, V1_AR)))
    assert draft.published_at is not None and draft.published_at.utcoffset() == timedelta(hours=2)
    assert "Africa/Cairo" in draft.timezone_basis
    assert draft.title.startswith("Synthetic Holding") and draft.title_alt and "سينثتك" in draft.title_alt


def test_a_row_without_an_id_is_counted_not_silently_lost(tmp_path: Path) -> None:
    payload = {"data": [{"heading": "no code"}, json.loads(disclosure(V1_EN, V1_AR))["data"][0]]}
    c = catcher(tmp_path, [EGX], [Response(200, json.dumps(payload).encode())],
                Clock(datetime(2026, 1, 4, tzinfo=UTC)))
    run = c.run()[0]
    assert run.new == 1 and run.skipped_rows == 1


def test_a_metadata_source_never_stores_a_body(tmp_path: Path) -> None:
    from news.model import ItemDraft
    store = NewsStore(tmp_path)
    draft = ItemDraft("x", "https://example.invalid/x", "en", "T", "S", "BODY", None, None, "n/a")
    [item] = store.record(RSS, [draft], datetime(2026, 1, 4, tzinfo=UTC)).new
    assert item.body is None and item.licence_basis == "collect_metadata"


def test_the_store_answers_what_was_known_at_a_moment(tmp_path: Path) -> None:
    clock = Clock(datetime(2022, 2, 28, 14, 0, tzinfo=UTC))
    c = catcher(tmp_path, [EGX], [Response(200, disclosure(V1_EN, V1_AR)),
                                  Response(200, disclosure(V2_EN, V2_AR))], clock)
    c.run()
    clock.now += timedelta(hours=3)
    c.run()
    early = c.store.known_at(datetime(2022, 2, 28, 15, 0, tzinfo=UTC))
    assert [i.version for i in early] == [1], "a later correction is invisible before it arrived"
    assert [i.version for i in c.store.known_at(clock.now)] == [2]


def test_reopening_the_store_keeps_versions(tmp_path: Path) -> None:
    clock = Clock(datetime(2022, 2, 28, 14, 0, tzinfo=UTC))
    c = catcher(tmp_path, [EGX], [Response(200, disclosure(V1_EN, V1_AR))], clock)
    c.run()
    again = NewsStore(tmp_path / "news")
    result = again.record(EGX, parse_news_search(json.loads(disclosure(V1_EN, V1_AR))), clock.now)
    assert result.unchanged == 1 and not result.new


# ---------------------------------------------------------------- reader

def item_with(summary: str, title: str = "T", isin: str | None = None, section: str | None = None):
    from news.model import NewsItem
    now = datetime(2026, 1, 4, tzinfo=UTC)
    return NewsItem("s", "1", 1, "https://example.invalid/1", "P", "en", title, summary, None, None,
                    None, "n/a", now, now, "h", None, "collect_metadata", isin=isin, section=section)


def test_isin_check_digit() -> None:
    assert isin_is_valid("US0378331005")          # the textbook example (ISO 6166)
    assert not isin_is_valid("US0378331006")
    bad = SYN_ISIN[:-1] + str((int(SYN_ISIN[-1]) + 1) % 10)
    claims = read_item(item_with(f"ISIN {bad}"), GAZ)
    assert [c.status for c in claims if c.field == "isin"] == [ClaimStatus.REJECTED]


def test_a_ticker_shared_by_two_issuers_is_ambiguous() -> None:
    twin = make_isin("EGS0000TWN1")
    gaz = Gazetteer([*GAZ.issuers, Issuer(twin, "SYNH", "Twin", "توأم")])
    [t] = [c for c in read_item(item_with("SYNH rose"), gaz) if c.field == "ticker"]
    assert t.status is ClaimStatus.AMBIGUOUS and set(t.candidates) == {SYN_ISIN, twin}


def test_two_specific_event_types_are_ambiguous_not_chosen() -> None:
    claims = read_item(item_with("Board approves cash dividend and stock split"), GAZ)
    [e] = [c for c in claims if c.field == "event_type"]
    assert e.status is ClaimStatus.AMBIGUOUS and set(e.candidates) == {"cash_dividend", "stock_split"}


def test_generic_types_yield_to_a_specific_one() -> None:
    claims = read_item(item_with("Board of directors approves a rights issue"), GAZ)
    assert [c.value for c in claims if c.field == "event_type"] == ["rights_issue"]


def test_an_egx_section_is_a_reported_event_type() -> None:
    claims = read_item(item_with("x", section="Insider Trading Executions/Treasury Stocks   "), GAZ)
    [e] = [c for c in claims if c.field == "event_type"]
    assert e.kind is ClaimKind.REPORTED_FACT and e.value == "insider_trade"


def test_arabic_month_names_and_arabic_indic_digits() -> None:
    claims = read_item(item_with("اجتماع مجلس الإدارة المنعقد في ١٦ مارس ٢٠٢٢"), GAZ)
    [d] = [c for c in claims if c.field == "date"]
    assert d.value == "2022-03-16" and d.role == "event"


def test_an_impossible_date_is_rejected() -> None:
    [d] = [c for c in read_item(item_with("on 31/02/2022"), GAZ) if c.field == "date"]
    assert d.status is ClaimStatus.REJECTED and d.value is None


def test_an_ambiguous_number_is_not_guessed() -> None:
    [f] = [c for c in read_item(item_with("price EGP 1,234"), GAZ) if c.field == "figure"]
    assert f.status is ClaimStatus.AMBIGUOUS and f.value is None and f.unit == "EGP"


def test_a_market_wide_event_needs_no_issuer_and_uses_first_seen_when_not_authoritative() -> None:
    it = item_with("The monetary policy committee kept the overnight deposit rate unchanged")
    claims = read_item(it, GAZ)
    bridged = to_event(it, claims, RSS, GAZ)
    assert bridged.event is not None and bridged.event.entity is None
    assert bridged.event.event_type == "rate_decision"
    assert bridged.event.timestamp == it.first_seen_at
    assert bridged.event.metadata["timestamp_basis"].startswith("first_seen_at")


def test_unrelated_stories_do_not_cluster(tmp_path: Path) -> None:
    a, b = item_with("x", title="Synthetic Holding rights issue"), item_with("y", title="Weather in Aswan")
    from dataclasses import replace
    b = replace(b, source="other", source_item_id="2", url="https://example.invalid/2", content_sha256="h2")
    assert len(cluster_stories([a, b])) == 2


# ---------------------------------------------------------------- lessons from the genuine sample (2026-10-18)
# Patterns observed in a real EGX disclosure page, reproduced with SYNTHETIC text.

def test_a_bond_coupon_is_not_an_equity_dividend() -> None:
    it = item_with("x", title="Synthetic Securitization 1st Iss Tranche A (EGBSYN1P1ACV) Declares Bond Dividends")
    [e] = [c for c in read_item(it, GAZ) if c.field == "event_type"]
    assert e.value == "bond_coupon"
    assert to_event(it, read_item(it, GAZ), EGX, GAZ).reason == "bond_coupon is not an equity event"


def test_the_egx_section_outranks_wording_in_the_body() -> None:
    it = item_with("Disclosure form for the Board of Directors and shareholders", isin=SYN_ISIN,
                   section="Shareholding Structure   ")
    [e] = [c for c in read_item(it, GAZ) if c.field == "event_type"]
    assert e.kind is ClaimKind.REPORTED_FACT and e.value == "shareholding_disclosure"


def test_an_isin_outside_the_equity_listing_master_is_not_bridged() -> None:
    fund = make_isin("EGF0000FND1")
    it = item_with("Synthetic fund declares cash dividend", isin=fund)
    assert to_event(it, read_item(it, GAZ), EGX, GAZ).reason == "ISIN not in the equity listing master"
