# 26. EGX via a licensed vendor; credentials in the OS keyring

Date: 2026-08-16

## Status

Accepted. Closes Phase 4a. **"No scraper, ever" is superseded for the EGX
BFF by [ADR 0046](0046-owner-supersedes-0026-private-egx-collection.md)**
(owner decision, 2026-10-09: private research only, on conditions). The rest
of this record stands.

## Context

Phase 4a's investigation (ADR-adjacent record in `docs/data-sources/egx.md`)
left one question open: what do EGX's terms actually permit? The site reset
automated connections, so they could not be read, and the block was
deliberately not circumvented.

The repository owner has since retrieved them. **Scraping `egx.com.eg` is
prohibited.** The permission granted is viewing and printing one copy for
personal non-commercial use; storing in an electronic retrieval system,
reproducing, creating derivative works and distributing to third persons are
all forbidden — the last *"whether for commercial or monetary gain or
otherwise"*.

That "or otherwise" is the operative clause. A restriction on *commercial*
redistribution would have left room for a non-commercial open-source
corpus; "or otherwise" closes it deliberately.

## Decisions

### No scraper, ever, for this source

Not rate-limited, not with a descriptive User-Agent, not for research. The
`egx` package on PyPI — which scrapes an undocumented `WebService.asmx`
endpoint behind a spoofed User-Agent and a forged `google.com` Referer — is
recorded as unusable on three independent grounds (prohibited access,
disguised origin, index-data-only).

Broader use requires **written permission via `info@egx.com.eg`**, which is
an owner decision, not an engineering one.

### EGX prices come from EODHD, under the owner's subscription

EODHD's terms were read directly. They permit subscribers to *"store,
manipulate, and analyze"* data locally — which is exactly this project's
model — and prohibit *"selling, reselling, retransmitting, redistributing,
**displaying**, or granting access ... whether in its original or repackaged
form."*

Two consequences worth naming here rather than only in the source doc:

- **"Displaying" is prohibited by name.** A public deployment showing EODHD
  prices would be a display. This sharpens the public-deployment gate in
  `GOVERNANCE.md` §5 from a legal question about EGX into a concrete
  contractual one about EODHD.
- **Storage is subscription-bound**, with deletion required within one month
  of lapse. Nothing enforces that today; it is a documented operator
  obligation and a candidate for a `purge` command.

Where "repackaged form" ends and original analysis begins is undefined in
the terms. The rule adopted — deliberately conservative — treats anything
price-series-shaped as prohibited and aggregate cross-sectional statistics
as original analysis, with written confirmation required before any public
display of either.

### Credentials: OS keyring first, no encrypted `.env`

Resolution order: OS keyring → `EODHD_API_KEY` → interactive `getpass`
prompt offering to store the key in the keyring. No default, no hardcoded
fallback; a missing credential raises with instructions.

**An encrypted `.env` was explicitly rejected.** The decryption secret would
have to live on the same machine as the ciphertext, so anyone who can read
one can read the other. That is ceremony, not protection. The OS keyring
provides real at-rest security, backed by the user's login and, on macOS and
Windows, hardware-backed storage. This is recorded in the module docstring,
in `.gitignore`, and in `docs/data-sources/eodhd.md` specifically so that
nobody re-adds a homemade crypto layer believing it an improvement.

`.env` is gitignored as a backstop against accidents — it was **not**
ignored before this change, which was a real gap.

### Leak prevention is layered, because one layer was insufficient

`Secret` redacts `repr`, `str` and `format`. `redact()` scrubs the value
from any text before it is raised or logged. The key never enters the
`parameters` written to the immutable experiment log.

**A real leak was found by its own test during this work.** The adapter
originally used `raise EodhdError(...) from None`, which clears `__cause__`
— but leaves `__context__` pointing at the original exception, which still
held the unredacted URL including the token. Traceback *printing* honours
`__suppress_context__`, so it looked safe; error-reporting SDKs and
debuggers walk the chain regardless. The fix raises **outside** the `except`
block, so there is no active exception to attach and `__context__` is
`None`. A test pins this.

### What the adapter stores, and what it refuses to claim

- **Raw `close`, not the vendor's `adjusted_close`.** `docs/BRIEF.md` §3
  requires MCDR corporate actions for a correct adjusted series; adopting an
  undisclosed vendor methodology instead would silently substitute for the
  one the brief demands. **An adjusted EGX series therefore does not yet
  exist**, and Phase 4b must not assume one.
- **`knowledge_date` = the bar's own date.** An assumption about the vendor,
  not something EODHD asserts — it publishes no vintage metadata, so a
  silent correction to a historical bar would not arrive as a new vintage.
  The same ceiling `docs/design/v2-scope.md` §2 identifies for PDF sources.
- **`halt_flag` inferred from zero volume; `limit_hit` unknown.** EOD data
  contains no price band, so a limit hit cannot be determined at all.
  `False` there means UNKNOWN, not known-false — and `docs/BRIEF.md` §1
  calls limit-locked days "the most commonly missed EGX-specific correctness
  failure". Closing this needs a source that reports it, or a tri-state
  field; a schema change was deliberately not made during 4a.
- **Malformed rows are dropped and counted**, never coerced to zero.

### Reconciliation is single-source, and says so in every run

`docs/BRIEF.md` §4 requires two independent sources reconciled, calling it
"the only automated error detector available". Only EODHD is subscribed, so
the requirement is **unmet**. Rather than dropping it silently, every
ingestion run writes `"reconciliation": "single-source; no cross-vendor
check performed"` into the experiment log, so no run can later be mistaken
for a reconciled one. Twelve Data (free tier, MIC `XCAI`) is the intended
second source.

Partial substitute in the meantime: Sunday–Thursday calendar validation.
Bars dated Friday or Saturday are recorded as findings rather than silently
ingested.

## Consequences

- New package `omie-egx`, importable as **`egxdata`** — not `egx`, because an
  unrelated `egx` package exists on PyPI and claiming that module name would
  collide with it in any environment where someone installed both.
- Run-logging chokepoints moved from `gold.adapters.base` to `core.runlog`
  so the EGX adapter could use them without depending on `gold`; the old
  names are re-exported, and gold's tests were unaffected. `run_bar_ingestion`
  takes `findings` as a **callable** deliberately: a plain dict would be
  evaluated before the fetch and would always have been empty — a bug caught
  during implementation and designed out of the signature.
- `keyring` is a new `core` dependency (MIT; the whole tree clears the
  license gate).
- Tests require no credentials and touch no network; the HTTP layer is
  injected throughout.
- Two smaller gaps recorded, not fixed: ingestion is **not idempotent**
  (re-running appends duplicates — point-in-time visibility is unaffected
  and tested, but counts would distort), and `Bar` has **no `source`
  field**, which reconciliation will require.
