# FRA — Egypt's Financial Regulatory Authority (fra.gov.eg)

**Status: BLOCKED — automated access is not established.** The collector is
built and tested; it refuses to run against this source.

## 1. What was measured

2026-08-25, one request per URL, no retries, no header manipulation.

| URL | result |
|---|---|
| `https://fra.gov.eg/` | HTTP 200, Arabic HTML — **the host is reachable** |
| `https://fra.gov.eg/robots.txt` | HTTP 200, body `<title>Request Rejected</title> You are not authorized to access this Page.` |
| `https://www.fra.gov.eg/robots.txt` | same rejection |

The homepage serves normally, so this is not an outage. A web-application
firewall is rejecting the request for `robots.txt` specifically.

## 2. Why that blocks collection

The instruction this collector was built under is *do not bypass robots.txt,
authentication, rate limits, or access controls.* That cannot be satisfied
here, for two reasons at once:

1. **There is no readable `robots.txt` to obey.** The conventional fallback —
   treat a 4xx as "no restrictions stated" — does not apply, because this is
   not a 404. It is a firewall returning a rejection page under a 200.
2. **The rejection is itself an access control.** Getting past it would mean
   presenting headers that do not look like an automated client. That is
   precisely the technique ADR 0026 records as disqualifying the `egx` PyPI
   package, which spoofed a browser User-Agent and forged a `google.com`
   Referer. No such attempt was made here.

**Separately, FRA's terms of use have never been retrieved or reviewed.** Even
a permissive `robots.txt` would not settle the question — `robots.txt` governs
crawling, not what may be stored or redistributed. ADR 0026 is the precedent:
EGX's `robots.txt` was never the binding instrument; its Disclaimer page was.

## 3. What would unblock it

Both, not either:

1. **The terms of use, retrieved and reviewed.** Per this project's
   precedent, *the repository owner does this, not the agent* — that is how
   the EGX question was settled, and this site's firewall is why.
2. **A position on automated access**, whether from a readable `robots.txt`,
   the terms, or written permission from FRA.

Then record an `AccessPolicy` in `packages/govdata/src/govdata/access.py`:

```python
"fra": AccessPolicy(
    source="fra",
    automated_access_permitted=True,
    reviewed_on=date(YYYY, M, D),
    terms_url="https://fra.gov.eg/...",
    robots_txt_status="...",
    evidence="what was actually read, and where",
),
```

The `evidence` field is required and free-text on purpose. The risk being
guarded against is not somebody maliciously enabling a blocked source — it is
somebody enabling one without having looked.

Nothing else needs to change. The adapter, the collector and the tests all run
against this source unmodified once the policy permits it.

## 4. Two things the adapter deliberately does not do

**It hardcodes no path on fra.gov.eg.** Listing pages are supplied via
`--listing-url`. Any path not observed on a real page would be a guess, and
requesting guessed paths is the "undocumented endpoint" behaviour ADR 0026
rejected.

**It parses no publication date.** `publication_date` stays `None`. A date
parser has to be written against the markup a site actually emits, and these
listing pages cannot be inspected under permitted access. A parser written
against imagined markup yields silently wrong dates — and the publication date
is the `effective_date` axis of everything built on top of it. `None` is an
honest answer; a plausible wrong date is not.
