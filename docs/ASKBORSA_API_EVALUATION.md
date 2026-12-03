# AskBorsa API evaluation — blocked before the first call

**Status: NOT TESTED. Zero API calls made, zero quota consumed.**

The evaluation could not start, for a reason worth recording rather than
retrying: **`ASKBORSA_API_KEY` is not set anywhere** — not in the process
environment, not in the `omie` keyring — and AskBorsa publishes no self-serve
API to point one at.

Nothing below is an opinion about the product. It is what the account-facing
pages state, read on 2026-09-29.

## 1. There is no self-serve API

AskBorsa (`askborsa.com`) is a consumer web app — *"المحلل الذكي للبورصة
المصرية"*, the smart analyst for the Egyptian Exchange. Its navigation is
`/companies`, `/company/COMI`, `/rankings`, `/results`, `/academy`,
`/glossary`, `/pricing`, `/login`. **There is no `/docs`, no `/developers`,
no `/api` link anywhere on the site**, and no public API reference.

The API exists as a **separately negotiated B2B product**, from `/pricing`:

> **DATA API · B2B** — for apps, brokers and news sites. Unified financial
> statements and ratios per company and period, Arabic and English summaries,
> and an alert the moment new statements are published.
> **STARTER $500/mo · GROWTH $2,000/mo · Request API access**

And on the individual tiers:

| plan | price | relevant contents |
|---|---|---|
| Free | 0 EGP | 3 AI questions/day, company pages with **2 years** of data |
| Plus | 149 EGP/mo | **full 5-year history**, 10 exports/month — marked **"coming soon"** |
| Pro | 1,499 EGP/mo | Excel export, 50+ ratio filters, **"priority extraction + trial API"** — marked **"coming soon"** |
| Team | 9,900 EGP/mo | 10 seats |

So the only API that exists today is the **$500–$2,000/month B2B tier,
obtained by request**. The Pro tier's "trial API" is attached to a plan that
is not yet on sale.

**This needs confirming before anything else:** which of these do you hold,
and what documentation did it come with? §1 of the brief forbids guessing
endpoints, and I have not guessed any.

## 2. The terms rule out the obvious workaround

AskBorsa's terms of use (English, last updated 2026-09-19) are short and
directly on point.

**Clause 05 — Acceptable use:**

> **No automated collection (scraping) of the site's data, and no resale or
> republication as a service.** No attempts to bypass plan limits or access
> other accounts.

So the workaround that would otherwise be available — read the company pages
the way the Mubasher and DirectFN collectors read theirs — is **explicitly
prohibited**. It has not been done and should not be. That is also why this
evaluation stops here rather than substituting a scraper.

**Clause 04 — Your account:**

> One account per person. **Individual plans are for personal, non-commercial
> use.**

OMIE's intended use — local storage, analytical transformation, derived
factors, internal research — is not personal browsing. On an individual plan
that use is **outside the licence**, whatever the technical access allows.
The B2B DATA API is the tier whose description contemplates programmatic
consumption; its contract terms are not public and have not been seen.

**Clause 07 — Intellectual property:**

> Financial reports belong to the publishing companies. The site design,
> **summaries** and code belong to AskBorsa. You may share page links and
> screenshots freely with attribution.

Note what this means for §15's open-source question: the underlying filings
are the companies'; AskBorsa's *normalised summaries* are AskBorsa's. Code
that acquires them could be published; the acquired figures could not be
redistributed. That is the same shape as ADR 0026's position on EGX.

## 3. Two claims that make this worth pursuing

Against the two defects Mubasher could not fix, AskBorsa's own terms claim
exactly the right things:

**Clause 03 — Data accuracy:**

> Figures are extracted from published statements **after normalising
> reporting units across periods**. Extraction errors and update delays can
> occur… **The authoritative figure is the one in the official report linked
> on each page.**

Read against what we measured elsewhere:

| defect | Mubasher | DirectFN | AskBorsa (claimed) |
|---|---|---|---|
| unit scale | unstated, and **inconsistent between periods of one company** | n/a | **normalised across periods** |
| provenance | source URL only, no report or page | no timestamp at all | **official report linked per page** |
| coverage | 5 years, 10 aggregate lines | one undated session | 2 years free / 5 years on Plus |

If the API delivers on clause 03, it fills precisely the gap that
`MUBASHER_PROVIDER.md` closes with "corroboration only". **That is the reason
to pursue access — and the reason not to assume it.** Marketing copy is not
evidence; DirectFN advertised fifteen fields and served nine.

## 4. What was built, at zero quota cost

`tools/askborsa/client.py` — a discovery client, not a provider. Nothing in
`packages/` imports it, per §16.

| guarantee | how |
|---|---|
| the key never escapes | read through `core.credentials` into a `Secret`; sensitive headers redacted; errors scrubbed; `write_log` **refuses to write** a log containing the key |
| the quota is finite | `max_calls` is a hard ceiling that raises, default 12 |
| successes are never re-queried | responses cached by (endpoint, params); a repeat costs 0 calls |
| failures *are* retryable | a 500 is not cached |
| endpoints are never guessed | no endpoint list in the file — a test greps for one and fails if it appears |
| responses are recorded as *shape* | `describe_schema` emits keys and types, never values, so a schema can be pasted into a document without carrying licensed data |
| calls are paced | 2 s floor |

**25 tests**, all offline with an injected transport, including four that
assert the key reaches no log, no URL record, and no written file.

## 5. Decision matrix

Every row is **NOT TESTED** for the same reason. Recorded in full so the
document is a checklist the moment a key exists.

| Requirement | AskBorsa result | Evidence |
|---|---|---|
| API works | **NOT TESTED** | no key; no self-serve API |
| COMI / AIFI / TMGH | **NOT TESTED** | — |
| Annual history | **NOT TESTED** | 5 years advertised on a "coming soon" plan |
| Quarterly history | **NOT TESTED** | "per company and period" advertised for the B2B API |
| Revenue / COGS / Gross profit | **NOT TESTED** | — |
| Operating income / Net income / EPS | **NOT TESTED** | — |
| Assets / Liabilities / Equity | **NOT TESTED** | — |
| Cash flow | **NOT TESTED** | — |
| Units | **claimed normalised, unverified** | terms clause 03 |
| Source report | **claimed, unverified** | terms clause 03 — "the official report linked on each page" |
| Source page | **NOT TESTED** | page-level citation is not claimed anywhere |
| Historical coverage | **NOT TESTED** | 2 yr free / 5 yr Plus (unreleased) |
| API stability | **NOT TESTED** | no published version or changelog found |
| Licensing suitability | **NO on an individual plan** | clause 04 personal non-commercial; clause 05 no scraping; B2B contract unseen |

## 6. Classification

```
INSUFFICIENT
```

**To be read precisely: insufficient *evidence to classify*, not a measured
inadequacy of the product.** No call was made, so no measured result exists,
and §18 forbids choosing on opinion. The one thing that *is* measured — the
licensing position — fails for an individual plan.

This classification should be revisited, not treated as settled, the moment
either of these is true:

1. a B2B DATA API key and its documentation are available, or
2. the Pro tier ships and its "trial API" is documented.

## 7. What is needed to proceed

1. **Confirm which access you hold.** The key is not in the environment or
   keyring. Store it with
   `python -c "import keyring; keyring.set_password('omie','ASKBORSA_API_KEY','<key>')"`
   — never in a file, a fixture or a shell command that lands in history.
2. **Supply the API documentation** the account came with: base URL, auth
   style, endpoint list, identifier and period formats. The client takes
   these as inputs and will not invent them.
3. **Supply the API licence terms**, which are separate from the website
   terms quoted here and are the ones that actually govern OMIE's use.

With those, the planned run is **9 calls**: COMI annual + COMI interim + AIFI
matching-period + TMGH annual (4), ratios for COMI (1), provenance detail for
COMI and AIFI (2), and 2 spare. That answers §4–§13 inside the test
allowance.

## 8. If access does not materialise

§20's fallback stands, and it is the higher-value work anyway: **EGX filing
PDFs plus Arabic-Indic digit recognition.** That is where Revenue, COGS and
EPS actually live — fields no provider surveyed so far (Mubasher, DirectFN,
Yahoo, Alpha Vantage, Finnhub) supplies at any tier. See
`EGX_FINANCIAL_PDF_TEST.md`.
