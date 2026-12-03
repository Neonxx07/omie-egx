# 41. Point-in-time universe from contemporaneous official reports

Date: 2026-09-20

## Status

Accepted. Implemented; **produces nothing until reports are collected.**

## Context

`docs/design/path-to-first-signal.md` records survivorship as Gap C2 and,
uniquely among the project's gaps, as **unpurchasable**. EODHD's
historical-constituents product covers S&P and Dow Jones only. Three
ecosystem surveys found no open-source source. EGID has index-membership
flags but its access is unresolved (ADR 0038). borsa's catalogue is a
four-month-old survivor snapshot (ADR 0039).

Every obtainable list is a list of companies that *still exist*. A universe
built from one omits precisely the companies that failed, and the resulting
bias is neither small nor random: it is one-directional and concentrated in
the events an event study is about.

## Decision

Reconstruct the universe from **contemporaneous evidence** — the official EGX
Daily Report — rather than buying or scraping a modern list.

Each report is a dated, hash-identified snapshot of the listed universe on
its own day. A company that delists stops appearing; one that lists starts.
Nobody has to assert membership, because each document *is* evidence of what
was tradeable on the date printed on it.

The pipeline is: official report → immutable document + SHA-256 → trading
date → parsed rows → identity resolution → observations → coverage report.
`tools/rebuild_universe.py` runs it end to end.

### It resolves identities exactly, or not at all

Annex 5 carries a **company name, not a ticker**. Matching a printed name to
a canonical security is where a plausible guess becomes a permanent wrong
answer, so resolution is exact-match against `egxdata.symbols` after
conservative normalisation — case, Unicode composition, punctuation,
whitespace.

Normalisation deliberately does **not** strip legal suffixes. "Alpha" and
"Alpha Holding" can be different companies, and a normaliser that folds them
converts a distinction into a silent collision.

Everything unmatched becomes an `UnresolvedIdentity` that is carried,
counted and printed. Near matches are computed and shown **but never
applied**: the reported similarity exists so a person can adjudicate, and a
test asserts a 79%-similar name still resolves to nothing.

### Four observation types, kept apart

A row printed in the document (`OBSERVED_IN_REPORT`) is the weakest and most
reliable claim. Non-zero volume (`TRADED_ON_DATE`) is a strict subset — thin
trading is endemic on EGX, and a present-but-untraded security is normal.
Listed shares (`LISTED_ACTIVE`) is a third claim.

`INDEX_CONSTITUENT` is a fourth, and **nothing populates it.** The parser
reads index *quotes*, not constituents. The member exists so that when a
source appears it has somewhere to go that is not `LISTED_ACTIVE` —
conflating index membership with listing is how a study ends up measuring the
index against itself.

### Absence is never a delisting

A security missing from one report may have been suspended, untraded,
mis-extracted, or on a page the extraction dropped. A `SUSPECTED_DELISTING`
requires a run of absences across reports actually held, is always
`INFERRED`, and never becomes `VERIFIED` by accumulation — more absences make
a delisting likelier, not more observed. A gap that closes is recorded as an
`ABSENCE_RUN`, which is explicitly not a delisting.

### A missing date is "unaccounted", not "missing"

`exchange_calendars` ships 102 calendars and XCAI is not among them,
verified 2026-08-25. Without an authoritative EGX holiday calendar, an Eid
closure and a hole in our own collection are indistinguishable. The output
says *unaccounted weekdays* and says why. Calling them missing trading days
would invent sessions that never happened.

### `asof` is exact and never carries forward

Carrying the last known universe forward would resurrect delisted companies
on dates nobody observed — reintroducing survivorship bias inside the tool
built to remove it.

### Materiality has a stated bar

`materially_reduces_survivorship` requires **250 report dates** — one trading
year, the window one event study event needs — **60% resolution**, and at
least one observed listing change. Below that the verdict says which
condition failed.

The bar is deliberately hard. One report is a snapshot; eight are an
anecdote. A tool that called eight reports a point-in-time universe would be
worse than no tool, because the number would get quoted.

## Consequences

**It currently reconstructs nothing, and says so.** There are no reports on
disk. The CLI prints `NO COVERAGE. … The survivorship gap is untouched.` and
exits 2. That is the correct output and the honest one.

**The binding constraint is the registry, not the parser.**
`egxdata.symbols` holds one EGX-venue security. Against a real report of ~234
securities the resolution rate would be under 1%, and the reconstruction
would be a list of unresolved names. `reconcile_against_registry` reports
this explicitly, because the temptation when resolution is low is to loosen
the matcher, and loosening the matcher is how wrong identities enter
permanently.

Two things raise it, both already identified and neither requiring new
design: EGX's own `GetCompanyList` (ADR 0040), and cross-referencing EODHD's
symbol list against report names by hand.

**Collection remains blocked, and this ADR does not unblock it.** ADR 0026
records that EGX's terms prohibit storing its content in an electronic
retrieval system; hand-obtaining a report is permitted viewing and parsing it
locally is the operator's call. One report is one date. An archive means
collecting daily, which is what the terms forbid without the written
permission nobody has requested. **This work makes the archive valuable; it
does not make it permitted.**

**Reconciliation is genuinely independent where it runs.** Store bars come
from EODHD and the universe from EGX's own documents, so agreement between
them is real corroboration and disagreement is evidence about one side —
never a reason to amend either silently.

**Documents that fail to parse are reported, never skipped.** A corpus that
silently shrinks while reporting success is the exact failure this exercise
exists to avoid.

## Alternatives rejected

**Buy a modern universe and backfill.** Not available — no vendor sells EGX
historical constituents. Even if one did, backfilling today's list is the
bias, not a fix for it.

**Use EGID's `EGX_INDEX30`/`70`/`100` flags.** They are real index
membership and anonymous. ADR 0038 leaves the access unresolved, and they are
a snapshot of today in any case, so an archive would start empty and fill
forward — repairing no history.

**Infer delistings from absence.** The single most tempting shortcut, and it
would manufacture corporate events that never happened. Requirement 10
forbids it and the tests plant the case.

**Fuzzy-match names above a threshold.** Would raise resolution from ~1% to
something impressive-looking overnight, and would bind companies to the wrong
identities permanently, in a store whose whole premise is that every number
traces to a source.
