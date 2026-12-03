# 32. Bar provenance, the split-boundary audit, and a fourth unavailability reason

## Status

Accepted. Closes the data-integrity work left open by ADR 0031.

## Context

Four things were outstanding, and they turned out to be one thing.

Reconciliation — described in `docs/BRIEF.md` §4 as "the only automated error
detector available for a market with no authoritative free API" — could only
run at the moment of ingestion, over two in-memory fetches, by whoever
happened to be running both adapters. It could not be re-run, could not be
run by a reviewer, and said nothing about what the store actually held
afterwards. The reason was that `Bar` did not record where it came from, so a
store containing two vendors could not tell them apart.

## Decisions

### `Bar.source` is required, with no default

Every construction site must say where its data came from. A default would
have been silently wrong at exactly one site — whichever one the author
forgot — and that is the site whose provenance would matter.

`BitemporalStore.bars_asof` gained an optional `source=`, and **raises when
the store holds more than one source and none is named.** Returning both
would hand back two bars per session; every return computed downstream would
be wrong and nothing would look wrong. Where a query is ambiguous, making the
caller choose is the only safe default.

`reconcile_stored()` now runs the reconciliation over stored data. Its split
ratios are read from the store at the same `asof` rather than supplied by the
caller, so a mismatch cannot be explained away by an action that was not yet
public.

### The two unexplained mismatches are explained, and were not price errors

2026-06-17 and 2026-06-22 were carried as unexplained price mismatches. They
are neither unexplained nor price mismatches. The shape, with **SYNTHETIC**
prices and volumes (the dates and the pattern are real; the real vendor
values are kept privately under `egx_data/evidence/` and are not
redistributed here):

| date | EODHD | Yahoo | Yahoo volume | EODHD volume |
|---|---|---|---|---|
| 2026-06-16 | 100.00 | 100.00 | 1,000,000 | 1,000,000 |
| 2026-06-17 | 102.00 | **100.00** | **0** | 2,500,000 |
| 2026-06-21 | 101.50 | 101.50 | 400,000 | 400,000 |
| 2026-06-22 | 101.00 | **101.50** | **0** | 1,200,000 |

On both dates Yahoo reports zero volume and a close that exactly repeats the
previous session, while EODHD reports a real, traded session with non-zero
volume.
These are **absent observations wearing the costume of present ones** — the
more dangerous of the two failures, because a gap is visible and a padded row
is not.

ADR 0029 recorded Yahoo padding EGX *holidays* this way. The new finding is
that it also pads sessions that genuinely traded.

New `DiscrepancyKind.STALE_PADDING` classifies them. Detection requires all
three signatures together — zero volume, a close identical to the previous
session's, and real volume on the other side — because any one alone is
ordinary, and a thinly traded EGX name has quiet days that are not defects.

### A third mismatch is genuinely unexplained, and is quarantined

The same sweep surfaced 2025-11-24, which had not been isolated before.
The shape, with **SYNTHETIC** values (the real ones are withheld as above):

| | open | high | low | close | volume |
|---|---|---|---|---|---|
| EODHD | 100.00 | 101.00 | 99.50 | 99.80 | 100,000 |
| Yahoo | 100.00 | 101.00 | 98.40 | **98.40** | **1,000,000** |

Both vendors report a real, traded session with the same open and high, and
disagree materially on the low, the close and the volume. Yahoo's close is a
price EODHD records as the *following* session's low. That is suggestive of a session
boundary problem, and suggestive is not an explanation.

Per the standing instruction, it is **quarantined and flagged, not forced**.
`ReconciliationReport.quarantined_dates` lists sessions no research may use.
Nothing is deleted — the store is append-only and the evidence of the
disagreement is the most valuable thing here. Averaging the two, preferring a
source, or widening the tolerance until the disagreement vanished would each
have produced a series that looks clean and is not.

### The split-boundary audit: detect, do not correct

New module `egxdata.boundary`. Given the raw price `P`, reported action date
`A`, vendor boundary `B` and ratio `R`, adjustment means `Close_t = P_t / R`
for `t < B`, while the market moves `P` by `1/R` at `A`. If `B == A` the two
cancel and the series is smooth. Otherwise the algebra leaves two
oppositely-signed traces: a `1/R` move at `A`, and an `R` move at `B`. The
signs are what make the boundary *locatable* rather than merely detectable.

**A first implementation was wrong and its output was the evidence.** It
searched for ratio-sized moves without regard to direction and took the
candidate furthest from the action date. Across the universe that produced
137 "misalignments" whose gap distribution piled up at exactly ±30 sessions —
the window edges — and included six with a gap of zero, which is not a
misalignment at all. Those artifacts are why the direction-aware version
replaced it; the audit was re-run from scratch.

Five outcomes, and the distinctions between them are the point:

- `ALIGNED` — no ratio-sized move; consistent with the reported date.
- `MISALIGNED` — both traces present, boundary located.
- `UNCANCELLED` — action-sized move present, no switch-on found.
- `AMBIGUOUS` — moves present but not in the one-of-each pattern. Not
  tie-broken, because a tie-break here invents a boundary.
- `NOT_AUDITABLE` — ratio too near 1 to separate from ordinary volatility, or
  too few surrounding sessions. Deliberately **not** folded into `ALIGNED`:
  "we could not check" is not "we checked".

Nothing is corrected. A misplaced boundary cannot be repaired without knowing
which of the two dates is right, and this project has no basis for that
judgement — the vendor's calendar and the vendor's prices disagree, and
picking one silently would destroy the evidence that they do.

### Results

Universe from EODHD's licensed `exchange-symbol-list/EGX`: 241 common stocks.
Of these, 40 return no Yahoo price history and 46 have no split on record.
**603 split events audited across 155 tickers.**

| status | events |
|---|---|
| aligned | 442 |
| uncancelled | 68 |
| ambiguous | 53 |
| not auditable | 24 |
| **misaligned** | **16** |

The 16 located misalignments:

| ticker | action_date | yahoo_boundary | ratio | status |
|---|---|---|---|---|
| AXPH | 2014-12-11 | 2014-12-11 | 1.1111 | misaligned (+0 sessions) |
| CANA | 2024-02-14 | 2024-01-09 | 1.0870 | misaligned (−25 sessions) |
| DAPH | 2012-03-01 | 2012-03-01 | 1.1250 | misaligned (+0 sessions) |
| EASB | 2024-04-04 | 2024-03-27 | 1.0909 | misaligned (−6 sessions) |
| EGBE | 2019-04-11 | 2019-05-21 | 1.0658 | misaligned (+28 sessions) |
| HDBK | 2015-01-11 | 2015-01-11 | 1.1000 | misaligned (+0 sessions) |
| IFAP | 2023-09-21 | 2023-09-13 | 1.1000 | misaligned (−6 sessions) |
| LUTS | 2026-07-27 | 2026-08-11 | 1.2667 | misaligned (+11 sessions) |
| MCQE | 2018-06-27 | 2018-06-07 | 1.2000 | misaligned (−14 sessions) |
| MENA | 2009-09-30 | 2009-09-07 | 1.1000 | misaligned (−14 sessions) |
| MOIN | 2018-03-26 | 2018-02-22 | 1.1000 | misaligned (−22 sessions) |
| PHTV | 2008-11-27 | 2008-11-27 | 1.1999 | misaligned (+0 sessions) |
| RTVC | 2008-12-15 | 2008-12-16 | 1.5932 | misaligned (+1 sessions) |
| RUBX | 2025-12-17 | 2026-02-01 | 1.0684 | misaligned (+29 sessions) |
| SAIB | 2022-07-25 | 2022-08-10 | 1.0500 | misaligned (+12 sessions) |
| SAUD | 2015-12-10 | 2015-11-19 | 1.0700 | misaligned (−15 sessions) |

**Only 73% of audited split events are clean.** 141 events across the
universe — `uncancelled`, `ambiguous` and `misaligned` together — carry a
ratio-sized artifact that a correctly adjusted series would not have.

### Yahoo does not adjust a half-line; it adjusts a block

The most consequential finding, and it invalidates the model above for at
least one real case. COMI's 2025-12-17 split was previously described as a
boundary nine sessions early. It is not a boundary at all. Prices below are
**SYNTHETIC** — only the dates and the EODHD/Yahoo ratio column are real:

| date | Yahoo | EODHD | EODHD/Yahoo |
|---|---|---|---|
| 2025-12-04 | 100.50 | 100.50 | 1.0000 |
| 2025-12-07 | 100.00 | 100.00 | 1.0000 |
| 2025-12-08 | 91.82 | 101.00 | **1.1000** |
| … | | | **1.1000** |
| 2025-12-16 | 92.27 | 101.50 | **1.1000** |
| 2025-12-17 | 92.30 | 92.30 | 1.0000 |
| 2025-12-18 | 91.00 | 91.00 | 1.0000 |

Yahoo divided **exactly the seven sessions 2025-12-08 to 2025-12-16** by 1.1
and left every earlier session unadjusted. That is not a misplaced boundary,
it is a bounded block, and it means the series is internally inconsistent
rather than merely offset.

A block has two edges, but only one is observable: undoing the division
(`×R`) at the later edge coincides with the market's own drop (`÷R`) and the
two cancel to approximately no move. So COMI reports as `UNCANCELLED` — the
audit sees the drop at the block's start and correctly declines to name a
boundary. The 68 `uncancelled` events cannot be assumed to be a single
phenomenon.

### The block moved between observations

ADR 0029 recorded the over-adjusted region for this same split as
**2025-08-17 → 2025-12-07**, 79 sessions, at a ratio of exactly 1.100000. The
measurement above, taken from the same vendor for the same split, puts it at
**2025-12-08 → 2025-12-16**, seven sessions. In November 2025 the two sources
now agree exactly (2025-11-20 and 2025-11-23: identical closes from both
vendors), where
ADR 0029 found a 1.1 ratio.

Both observations were direct. Neither is a mistake. **Yahoo's back-adjusted
history changed underneath us between the two runs** — the block did not just
move, it shrank by an order of magnitude, and the region ADR 0029 measured as
over-adjusted is now clean.

This is the strongest available confirmation of ADR 0029's own warning that
back-adjusted series are not point-in-time stable. It also sets a limit on
what this audit can claim: every figure in the table above is a measurement
of Yahoo *as of the run date*, not a durable property of the ticker. A
re-run may produce different numbers, and a difference is not evidence that
the detector changed.

The practical consequence is stronger than "re-run periodically". A vendor
whose history silently rewrites itself cannot be the basis of a bitemporal
store's `knowledge_date` semantics without recording the vintage, because the
store's central promise — that a query positioned at a past `asof` returns
what was knowable then — is one the vendor is not keeping.

## Consequences

- **The corporate-action verification gate stays shut.** ADR 0029 said the
  real-data event study waits on adjustment verification passing. It does not
  pass: 27% of audited split events carry an artifact, and the one case
  examined in full detail is internally inconsistent in a way no
  back-adjustment convention explains.
- Fixing this needs an authoritative corporate-action source (MCDR), not a
  better detector. The detector's job was to establish that the problem is
  real and to size it; both are now done.
- `UnavailableReason.METHODOLOGICALLY_BLOCKED` added — see below. The COMI
  page now uses it.
- The audit is a library function with 11 tests over constructed series,
  including the shape of the real COMI block (its dates and 1.1 ratio). A universe-wide
  run that quietly started reporting everything clean would fail there.
- The audit runner is not committed. It needs a live EODHD key and ~4 minutes
  of Yahoo requests; the reproducible part is the detector, and that is
  committed and tested.

### A fourth unavailability reason

`METHODOLOGICALLY_BLOCKED` means: the engine exists, the data largely exists,
and the *method* is blocked. Neither writing code nor buying data unblocks
it.

It earns a place in the enum by the test ADR 0027 applied to reject a
separate case for "insufficient data" — whether it changes what anybody does.
It does. `DATA_UNAVAILABLE` points a reader at a purchase; here that purchase
is wasted money, because the blocker is the absence of a valid
*construction*, not of rows. `ENGINE_NOT_BUILT` points a reader at code that
is already written and tested.

The COMI page's event-study section now states the benchmark requirement,
that a synthetic index from today's active listings is rejected because it
would build survivorship bias into the benchmark itself, and that the one
available substitution — mean-adjusted returns — was implemented and
measured rather than argued about: CAAR up to +26% with intervals excluding
zero on worlds with zero true effect, a false result equal to
`beta × market return`, and no removal of the calendar dependency that
motivated it (ADR 0031).
