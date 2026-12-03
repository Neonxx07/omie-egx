# News sources — access verdicts (checked 2026-10-18)

> **2026-11-17 (ADR 0055):** the verdicts below are a record of what each site said; they no longer decide what is polled. Every source with a feed is polled.

Each site's robots.txt read first, then its terms; public pages only, no
login, at most four requests per domain; a firewall rejection recorded and
not retried. Quotes reached us through a summarising fetch tool (≈125
characters) and should be re-checked by hand before being relied on. The
registry in code is `news.sources.SOURCES`; **provisional verdicts are coded
as `unknown`** and do not run.

| source | robots.txt | feed | terms | verdict |
|---|---|---|---|---|
| **EGX disclosures** (`beta.egx.com.eg` BFF `news-search`) | not re-fetched (WAF-rejected 2026-10-17) | JSON API | EGX forbids storage; **ADR 0046** owner decision permits private collection | `collect_fulltext` (private only, ADR 0046) |
| **Daily News Egypt** | `Disallow: /wp-admin/` only | `/feed/` RSS 2.0, UTC offsets, excerpt + full text in `content:encoded` | "personal, non-commercial and internal use only"; may not "publish, copy, reproduce, distribute" | `collect_metadata` — title, link, time, excerpt; `content:encoded` never read |
| Masrawy (economy) | `Allow: /`; `/rss` allowed | `/rss/feed/206` (not opened) | no terms page found | `unknown` until the feed is opened and terms found |
| Mubasher EGX news (EN/AR) | main hosts `Crawl-delay: 5`; feed host not read | `feeds.mubasher.info/{en,ar}/EGX/news` (not opened) | "personal use only"; "no right to reproduce or publish or distribute" | `unknown` until the feed host's robots.txt is read |
| CBE | F5 "Request Rejected" | — | — | `blocked` |
| CAPMAS | allows all | none; pages need JavaScript | none found | `unknown` — a person enters CPI releases |
| Ministry of Finance | no rules | none; pages need JavaScript | none found | `unknown` |
| Ministry of Petroleum | 404 | SharePoint feed returns an error | "All Rights Reserved" only | `unknown` |
| Cabinet | HTTP 500 → treated as disallowed (RFC 9309) | — | — | `manual_only` |
| IDSC, SIS | IDSC allows all; SIS TLS error | none | none found | not registered (no feed) |
| Ahram Online / Al-Ahram, Al Mal, Amwal Al Ghad, Enterprise | various, mostly permissive | none usable | no terms found; Enterprise paywalled | not registered |
| Zawya | blocks `python-requests` and AI bots | — | Refinitiv terms | `manual_only` |
| Bloomberg, Reuters | blocks bots / fetch refused | — | Bloomberg forbids robots and databases | `manual_only` |

## Consequences

* **Official macro events (CBE rate decisions, CAPMAS CPI, fuel-price
  decisions) have no permitted automated source.** They need manual entry —
  with the operator's own first-seen time — or a licensed feed.
* The rich, permitted, authoritative source is EGX's disclosure feed.
* Two news feeds can be activated after one manual check each (Masrawy,
  Mubasher); both would be metadata-only, personal use.
