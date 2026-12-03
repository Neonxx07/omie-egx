# 47. Yahoo's EGP/USD bars describe the previous Egyptian day

Date: 2026-10-09

## Status

Accepted. Implemented in `egxdata.fx` (`YAHOO_BAR_TO_EGYPT_DAY`). Corrects
the dating used by ADR 0036 and withdraws an explanation recorded in
`validate_against_breaks` on 2026-08-28.

## Context

Every USD figure OMIE reports passes through one series: Yahoo `USDEGP=X`,
stored as `EGP_PER_USD`. On 2026-08-28 every EGP devaluation appeared in it
one session after its seeded date (2024-03-07 for the 2024-03-06 float), and
the lag was explained as ADR 0013's announcement/price distinction: *the
central bank announces; the rate moves at the next session.*

The relationship-map proof of concept (doc 10) tested the mechanical identity
`r_usd = (1 + r_egp) / (1 + r_fx) − 1` between EGX's own CASE30 and CASE30USD
and the stored rate. It failed in a telling way: on 2024-03-06 EGX's USD
index had already moved by the full devaluation while the stored rate had
not; on 2024-03-07 the rate moved and the residual reversed. The same pair
appears at every devaluation.

## Evidence

Using the rate implied by EGX's two indices as the reference, 2017–2026:

| Yahoo bar dated as | correlation with EGX-implied FX | median gap | EGX sessions with a rate |
|---|---|---|---|
| given by Yahoo | +0.048 | 0.141 pp | 80.2% — no Sundays |
| **bar date − 1 day** | **+0.969** | **0.082 pp** | **99.7%** |

Year by year, re-dated wins in every year from 2017 to 2026 (2024: +0.998).
2016 is the exception: in the float year EGX translated at the CBE's rate,
which diverged from the market for weeks.

The mechanism is calendar arithmetic. Yahoo stamps `USDEGP=X` bars at 00:00
London, Monday to Friday. Egypt's FX market trades Sunday to Thursday. A bar
carries the previous calendar day's Egyptian rate: Monday's bar is Sunday,
Friday's bar is Thursday — five bars, five Egyptian sessions.

**ADR 0013 does not explain the lag.** It concerns announcements made after
the close; the 2024 float was announced before EGX opened and EGX priced it
that day.

## Decision

1. Each Yahoo `USDEGP=X` observation is re-dated by −1 day **at ingestion**,
   in one constant, so no reader has to know.
2. `knowledge_date` stays the end of the (re-dated) Egyptian day. Re-dating
   earlier does not leak information: the rate existed on that day — EGX
   translated with it.
3. EODHD's forex dating is **not** assumed to match. It has not been checked
   against EGX; `compare` will show a one-day offset if it shares Yahoo's
   convention, and that is the test.
4. The store is re-pulled, not migrated in place (it is a cache).

## Consequences

* USD returns on devaluation sessions land on the right session. Before
  this, a USD return across 2024-03-06 compared EGP prices that had already
  moved with an exchange rate that had not.
* **Sunday sessions gain a rate.** The numeraire refuses to forward-fill,
  so a fifth of EGX sessions previously had no USD conversion at all.
* Dates in ADR 0036's table (2016-11-04, 2022-03-22, 2022-10-28, 2023-01-12,
  2024-03-07) are Yahoo's labels. The Egyptian sessions are one day earlier.
* The lesson generalises: **test mechanical relationships first.** A unit
  test cannot catch a vendor's dating convention; an accounting identity
  against an independent series did, in its first run.
