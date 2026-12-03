"""Every candidate news source. Sources with a feed are polled; the verdict only
says whether bodies or metadata are stored. Notes in ``docs/data-sources/news-sources.md``.
"""

from __future__ import annotations

from news.model import NewsSource, SourceKind, Verdict

__all__ = ["SOURCES", "permitted"]

_CHECKED = "checked 2026-10-18; see docs/data-sources/news-sources.md"

SOURCES: tuple[NewsSource, ...] = (
    NewsSource(
        "egx_disclosures", SourceKind.EGX_BFF, "https://beta.egx.com.eg/api/bff/egx/news-search",
        "Egyptian Exchange", ("en", "ar"), Verdict.COLLECT_FULLTEXT,
        "EGX BFF news-search (ADR 0046): private collection, never displayed or redistributed.",
        authoritative=True, min_interval_s=3.0, expected_items_per_day=20.0),
    NewsSource(
        "daily_news_egypt", SourceKind.RSS, "https://www.dailynewsegypt.com/feed/",
        "Daily News Egypt", ("en",), Verdict.COLLECT_METADATA,
        f"{_CHECKED}: title, link, time and excerpt kept privately; content:encoded is not read",
        min_interval_s=5.0, expected_items_per_day=10.0),
    NewsSource("masrawy_economy", SourceKind.RSS, "https://www.masrawy.com/rss/feed/206",
               "Masrawy", ("ar",), Verdict.COLLECT_METADATA,
               f"{_CHECKED}: feed format unverified"),
    NewsSource("mubasher_egx_en", SourceKind.RSS, "http://feeds.mubasher.info/en/EGX/news",
               "Mubasher", ("en",), Verdict.COLLECT_METADATA, f"{_CHECKED}: Mubasher EGX feed"),
    NewsSource("mubasher_egx_ar", SourceKind.RSS, "http://feeds.mubasher.info/ar/EGX/news",
               "Mubasher", ("ar",), Verdict.COLLECT_METADATA, f"{_CHECKED}: Mubasher EGX feed"),
    NewsSource("cbe", SourceKind.RSS, "https://www.cbe.org.eg/", "Central Bank of Egypt",
               ("ar", "en"), Verdict.COLLECT_METADATA, f"{_CHECKED}: no feed known",
               authoritative=True, feed=False),
    NewsSource("capmas", SourceKind.RSS, "https://www.capmas.gov.eg/", "CAPMAS", ("ar",),
               Verdict.COLLECT_METADATA, f"{_CHECKED}: no feed; pages need JavaScript",
               authoritative=True, feed=False),
    NewsSource("mof", SourceKind.RSS, "https://www.mof.gov.eg/", "Ministry of Finance", ("ar",),
               Verdict.COLLECT_METADATA, f"{_CHECKED}: no feed; pages need JavaScript",
               authoritative=True, feed=False),
    NewsSource("petroleum", SourceKind.RSS, "https://www.petroleum.gov.eg/",
               "Ministry of Petroleum", ("ar", "en"), Verdict.COLLECT_METADATA,
               f"{_CHECKED}: the only feed returns a SharePoint error",
               authoritative=True, feed=False),
    NewsSource("cabinet", SourceKind.RSS, "https://www.cabinet.gov.eg/", "Cabinet of Egypt",
               ("ar",), Verdict.COLLECT_METADATA, f"{_CHECKED}: no feed known",
               authoritative=True, feed=False),
    NewsSource("zawya", SourceKind.RSS, "https://www.zawya.com/", "Zawya (LSEG)", ("en", "ar"),
               Verdict.COLLECT_METADATA, f"{_CHECKED}: no feed known", feed=False),
    NewsSource("bloomberg", SourceKind.RSS, "https://www.bloomberg.com/", "Bloomberg", ("en",),
               Verdict.COLLECT_METADATA, f"{_CHECKED}: no feed known", feed=False),
)


def permitted() -> tuple[NewsSource, ...]:
    return tuple(s for s in SOURCES if s.feed)
