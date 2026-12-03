# EGX — the Egyptian Exchange (egx.com.eg)

**Status: RESOLVED — scraping and redistribution are PROHIBITED.**

This closes the open question left by the Phase 4a investigation (commit
`13b9fbd`), which could not read the site's terms. The terms have since been
retrieved by the repository owner and are recorded below.

**Operative conclusions:**

1. **Do not scrape `egx.com.eg`.** Not with a descriptive User-Agent, not
   rate-limited, not for research, not for open source.
2. **Do not redistribute EGX data or datasets derived from it.**
3. Anything beyond personal viewing requires **written permission**, via
   `info@egx.com.eg`.
4. EGX prices for this project come from a **licensed vendor** instead — see
   [`eodhd.md`](eodhd.md).

---

## 1. The terms

EGX's Disclaimer page functions as its Terms of Use, and binds by access:

> "Access to this website is confirmation that you have understood and
> accepted these terms."

The permission granted is narrow: **viewing, and printing one copy, for
personal non-commercial use only.** The terms then explicitly forbid:

- **storing in an electronic retrieval system** — which is precisely what an
  ingestion pipeline does, and what this project's bitemporal store is;
- **reproducing**;
- **creating derivative works**;
- **distributing to any third person** *"whether for commercial or monetary
  gain or otherwise"*.

### The clause that settles it

The phrase **"or otherwise"** is decisive. A licence restricted only to
*commercial* redistribution would leave room for a non-commercial,
open-source research corpus. "Whether for commercial or monetary gain **or
otherwise**" closes that room deliberately: non-commercial and open-source
redistribution are covered by the prohibition just as commercial
redistribution is.

There is therefore no reading of these terms under which this project may
publish an EGX-derived dataset, however transformed, without written
permission.

"Storing in an electronic retrieval system" is equally decisive for
acquisition. Even a purely local, never-published database of scraped EGX
prices is outside what the terms permit.

## 2. How this was established

The site could not be read from the development environment during the
original Phase 4a investigation. That record is retained because it explains
why the question stayed open, and because the technical finding is still
true:

| Step | Result |
|---|---|
| DNS `www.egx.com.eg` | Resolves — `102.223.144.2`, `.145.2`, `.146.2`, `.147.2` |
| TCP + TLS to `:443` | Connects; TLSv1.2 handshake completes; certificate verifies |
| `GET /robots.txt` over HTTPS | **Connection reset by peer** after the request is seen |
| `GET /robots.txt` over HTTP | `302` to the HTTPS URL, which resets |
| Controls (`pypi.org`, `www.gold.org`) | `200` — the failure is host-specific |

The block was **not** circumvented: no browser User-Agent was substituted,
no Referer forged, no proxy used. The terms were subsequently obtained by
the repository owner and supplied for the record.

`robots.txt` itself remains unread. It is now moot for acquisition — the
Terms of Use are more restrictive than any `robots.txt` could be, and they
govern.

## 3. Python libraries that access EGX

### `egxpy` — does not exist

`docs/BRIEF.md` §3 instructs evaluating `egxpy` on PyPI first. It is not
published. Checked via the PyPI JSON API (`404` = absent): `egxpy`,
`egx-py`, `EGXPy`, `pyegx`, `egx-api`, `egypt-exchange`. The brief's
reference is stale or inaccurate.

### `egx` 0.3.0 — exists, and must not be used

MIT licensed, `github.com/abed8080/egx`. Three findings, each independently
disqualifying:

1. **It scrapes `egx.com.eg`** — `BASE_URL =
   "https://www.egx.com.eg/WebService.asmx"`, an undocumented internal ASMX
   endpoint, from a module named `scraper.py`. Per §1, this is prohibited by
   EGX's terms regardless of how politely it is done.
2. **It disguises its origin** — a spoofed Chrome User-Agent and a forged
   `Referer: https://www.google.com/`, making requests appear to be organic
   search traffic. It also has no rate limiting of any kind. This is
   contrary to `docs/BRIEF.md` §4 and `RESEARCH_ETHICS.md` §6.
3. **It returns index data only** — `EGX30`, `EGX70_EWI`, `EGX100_EWI` and
   similar, not per-ticker OHLCV. It could not serve this project's needs
   even if the first two points did not apply.

No criticism of its author is intended; it is simply unusable under this
project's constraints.

## 4. What this means for the project

- **No scraper will be written.** Not for EGX, and the same reasoning
  applies to any source whose terms forbid automated retrieval.
- **No EGX data is committed to this repository**, and none may be. The
  committed fixtures are synthetic and labelled (`fixtures/README.md`).
- **Derived datasets are not publishable** without written permission —
  which affects any future public deployment, and reinforces the gate
  already recorded in [`GOVERNANCE.md`](../../GOVERNANCE.md) §5.
- **The route to more is a conversation, not a technique.** Written
  permission via `info@egx.com.eg` is the only path to broader use of
  EGX-sourced data. That is an owner decision (`GOVERNANCE.md` §1).

## 5. Where EGX prices now come from

[EODHD](eodhd.md), a licensed vendor, under the repository owner's own
subscription. Its own terms permit local storage and analysis but forbid
redistribution and display — see that document for what this project may and
may not publish as a result.

`docs/BRIEF.md` §4 requires ingesting from **two independent sources and
reconciling**. Only one is subscribed, so that requirement is currently
**unmet and recorded as a known gap** — see [`eodhd.md`](eodhd.md) §5. It
has not been silently dropped.
