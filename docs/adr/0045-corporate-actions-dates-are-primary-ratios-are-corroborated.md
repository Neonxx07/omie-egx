# 45. Corporate actions: dates are primary, ratios are corroborated

Date: 2026-10-09

## Status

Accepted. Evidence in [`CORPORATE_ACTIONS_EVIDENCE.md`](../CORPORATE_ACTIONS_EVIDENCE.md).
Supersedes nothing; extends [ADR 0032](0032-stored-provenance-and-the-split-boundary-audit.md).

## Context

Since v0.1 the README has named the absence of corporate actions as the reason
the project cannot produce a trustworthy return series, citing a spurious
**double-digit** one-day return caused by a bonus issue.

On 2026-10-09 that event was identified, explained and removed. The work also
established three things that change how the adjustment must be built.

**EGX `price-volume-points` is a clean raw series.** 2,405 sessions back to
2016-10-10 for COMI, unadjusted — which is the right property for a system of
record. Each bonus issue is a visible step: a spurious double-digit one-day fall on
each of the four ex-dates since 2019 (exact returns withheld — they are
derived from real prices, which are not redistributed here).

**Every action since 2010 traces to an EGX filing.** 7 of 7, with the ex-date
falling 8–15 days after the announcement and exactly 14 days for every event
since 2019.

**Yahoo's adjusted levels are unusable.** It applied the 2025-12-17 factor to
a seven-session island and left the rest of history alone, manufacturing a
fall on 2025-12-08 that is its **largest of the year** and never
happened. Its split *ratios*, by contrast, reproduce the blocker to
**0.0000 pp**.

## Decision

**A corporate action is stored as two separately-sourced facts: a date and a
factor. Neither is inferred from prices.**

### The date comes from the issuer's filing

Tested and rejected: deriving actions from the price series. Six one-day falls
worse than −8% over ten years, **two of which are not actions** — the COVID
crash and the session after the EGP float. A crash and a bonus issue are
indistinguishable in a price series, and a false positive silently destroys
the history before it.

### The ratio comes from a document, not from arithmetic

Also tested and rejected: given the correct ex-date, snapping the implied
factor to a simple fraction. Exact on 2 of 4, worst error **2.27%**, and 2022's
true factor of **1.50441 is not a simple fraction**, so no snapping scheme
reaches it. A 2.27% error propagates into every earlier price.

Price-implied ratios are kept as a **cross-check** — a divergence beyond a few
percent means the stored factor or date is wrong — and never as a source.

### Vendor adjusted-price series are not consumed

Only actions are taken from a vendor, never adjusted levels, and the
adjustment is applied by us to the raw primary series. A vendor's "Adj Close"
carries that vendor's defects invisibly; ours carries ours visibly, in a
column with provenance.

### Raw stays raw

`price-volume-points` is stored unadjusted and flagged as such **in the
schema**, not in a document note. The adjusted series is derived and
reproducible from raw plus a stored action set.

## Consequences

**Good.** The v0.1 blocker is closed on the data we hold: the spurious fall is
reproduced to 0.0000 pp and removed, and the reconstructed ten-year series has
no artificial steps — its largest falls are the COVID crash and the EGP float.
Storing the action set separately means a corrected ratio re-derives the whole
series without re-fetching anything.

**Cost.** Two sources must agree before a series is adjustable, so coverage
grows per issuer rather than all at once, and a company with a filing we
cannot read stays unadjusted — visibly, as a null with a reason, rather than
quietly wrong.

**Open.** The ratio is still corroborated rather than primary, because
`www.egx.com.eg` **resets the connection** — to plain HTTP and to a real
headless browser alike — so the filing PDFs whose URLs we hold are unreachable
from this network. `beta.egx.com.eg` is unaffected. Until that is solved, a
stored ratio records that its source was a vendor, and the honesty constraint
the project already enforces does the rest.
