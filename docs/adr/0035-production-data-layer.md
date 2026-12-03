# 35. The production data layer, and the two tables that stay empty

## Status

Accepted. Implements the EGX market-data and Egyptian-government layers of
`docs/design/path-to-first-signal.md`. No real event study is started.

## Context

The brief asked for two pipelines feeding one point-in-time store: EGX market
data (prices, corporate actions, universe) and Egyptian government information
(documents → text → structured facts). Most of the market side already
existed. The government side stopped at the document; there was nothing that
turned a page into a number a research engine could cite.

## What was added

### `ExtractedFact` — the seam between documents and research

One number, from one page, of one document. Sixteen fields, none decorative.
The design points worth recording:

**Three dates, not two.** `effective_date` is the period described,
`knowledge_date` is when it became public, `retrieval_date` is when *we*
fetched it. Collapsing any pair loses a real distinction — the gap between the
last two is our own coverage lag, and it is the only thing that reveals a
backfill.

**`unit` is required.** A number without its unit is not a fact. Percent, EGP,
EGP millions, points and tonnes all appear in the same Egyptian document, and
an index level labelled EGP invites somebody to add it to a market
capitalisation.

**`confidence` is required and never defaulted.** A value read from a text
layer and one guessed from pixels are different evidence. The converter is the
last stage that still knows which.

**The page travels with the value.** `page` and `page_label` sit on the fact,
not in a parallel structure — printed "Page 1" is PDF page 2 in the EGX daily
report, and printed "Page 8" appears on two consecutive pages, so both are
recorded.

### Timezone handling, and a bug it caught

The EGX report prints *"Issued at 24/08/2026 15:06:22"* with no timezone. It
is Cairo local, and Egypt observes DST.

Reading it as UTC would place every fact **three hours before it existed** —
precisely the direction that manufactures look-ahead. `facts.to_utc` localises
through `zoneinfo.ZoneInfo("Africa/Cairo")` (standard library) so August is
UTC+3 and January is UTC+2, both pinned by tests.

The first implementation stored the naive value and a test failed with
`TypeError: can't compare offset-naive and offset-aware datetimes` — the same
defect the 2026-08-26 review found in the experiment log, reappearing in new
code within a day. Every timestamp entering the store is now aware.

### Corporate actions gained the dates the brief asked for

`announcement_date`, `ex_date` and `subscription_price`, plus three action
types: `BONUS_ISSUE`, `RIGHTS_ISSUE`, `SUSPENSION`.

**They default to `None`, and every action currently in the store has them
`None`.** Neither Yahoo nor EODHD supplies an announcement date, an ex-date or
a subscription price. Defaulting `announcement_date` to `knowledge_date` would
manufacture a precision nobody measured; for Egyptian disclosures the
announcement, the regulator filing and the exchange's dissemination differ by
days.

`BONUS_ISSUE` exists but nothing produces it: both vendors report bonus issues
as splits. A value of `BONUS_ISSUE` therefore means an authoritative source
said so — not that this system inferred it.

### Universe gained sector and suspension

`sector`, `suspended_at`, `suspension_reason` — with **no defaults**, following
ADR 0011's full-state-snapshot rule. An amendment restates every field, so a
sector left unset is cleared rather than inherited; a test pins that, because
silent inheritance would make a sector impossible to ever clear.

Suspension is deliberately not delisting. A suspended security is still
listed, still in the universe, and still has price history either side of the
gap.

### Leakage coverage extended

`tests/leakage/test_universe_sectors_and_facts.py` — four channels the earlier
suites did not reach:

- **Sector reclassification**, which is nastier than a delisting because the
  universe stays the right size. A study grouping by today's sector regroups
  history and nothing looks wrong.
- **Benchmark bars**, where a leak contaminates every abnormal return at once
  rather than one.
- **Source revisions**, so a second vendor ingested later cannot move an
  earlier answer.
- **Government facts**, including that a revised statistic is a new fact and
  both vintages remain visible.

## The decision that matters: two tables stay empty

### `universe` — empty, and that is the correct outcome

The brief requires point-in-time listing, delisting, suspension and sector,
and forbids using survivor-only constituents as historical membership
(rules 10 and 11).

Verified against the only permitted source, EODHD's
`exchange-symbol-list/EGX`:

| field needed | present |
|---|---|
| listing date | **no** |
| delisting flag | **no** |
| sector | **no** |

`UniverseMembership.listed_from` is required. The only value available to put
there is today's date — which would assert that every EGX company listed
today. COMI listed in 1995. That is fabrication, and it is rule 11 verbatim.

**So nothing seeds the universe.** The schema is built and leakage-tested; the
table is empty because no permitted source can fill it honestly. An empty
`universe_asof(2020)` is the anti-survivorship guarantee working, not a gap in
it.

### `extracted_facts` — populated, but from one document

1,422 facts from the 2026-08-24 daily report, each citable to a page. That is
one trading day. The archive that would make it a series is blocked on EGX's
terms, not on engineering.

Noted for later: the daily report carries a **Listing Announcements** section
(PDF page 10 in this issue). An archive of these is a genuine source of
listing dates — the field that is missing above — and therefore a route to the
point-in-time universe that no vendor sells for EGX.

## Consequences

- The government pipeline runs end to end on real data: document → text →
  tables → facts → bitemporal store → `facts_asof`, with every number
  traceable to `{document, sha256, page}`.
- `facts_from_report` **refuses** a report whose turnover reconciliation
  failed. A parse that fails its own check is not evidence, and letting it
  through would put numbers in the store the parser does not stand behind.
- A `None` field produces no fact. "The report stated no dividend yield" and
  "we recorded zero" are different claims.
- `omie parse-report --store <db>` writes facts as a side effect of parsing,
  after the reconciliation passes.
- The event-study gates remain shut: 245 benchmark sessions against 271
  needed for one event, corporate-action adjustment failing its own audit at
  23%, and no point-in-time universe.
