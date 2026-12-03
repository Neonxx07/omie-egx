# 18. `MacroObservation`: one generic schema for FRED/LBMA/WGC data

Date: 2026-08-16

## Status

Accepted.

## Context

Phase 3a needs somewhere to write FRED real yields/DXY/CPI, the LBMA gold
reference price, and WGC central-bank purchase data (`docs/BRIEF.md` §2,
§3). None of the existing tables fit:

- `bars` is OHLCV for a tradable instrument with EGX-flavored fields
  (`halt_flag`/`limit_hit`) that don't mean anything for a macro indicator
  or a twice-daily commodity reference fix.
- `financials` is entity-scoped (`EntityRef`) and period-shaped
  (`fiscal_period`); FRED/LBMA/WGC data isn't tied to a listed entity at
  all.

## Decision

One new table, `macro_observations`, and one domain type,
`MacroObservation` (`series_id, source, effective_date, knowledge_date,
value, unit`), used identically by all three sources rather than a bespoke
type per adapter — they're structurally identical (an identified series, a
value, a unit) and inventing `FredObservation`/`LbmaPrice`/`WgcPurchase`
now, before any valuation model exists to need source-specific fields,
would be exactly the kind of scaffolding-ahead the brief warns against
(§10).

Critically, `knowledge_date` is the **publication** timestamp, not "when
our pipeline fetched it":
- FRED: each observation's own `realtime_start` — the vintage it was first
  reported under. FRED revises series (CPI, GDP, etc.); a naive
  "knowledge_date = fetch time" would make every historical value look like
  it was discovered *today*, which would make the store useless for
  anything backtested against real historical knowledge. Same restatement
  pattern as `FinancialStatement`: a revision is a new row, same
  `(series_id, effective_date)`, later `knowledge_date`, different `value`
  — not an overwrite.
- LBMA/WGC: the fix/report publication date (documented per-source; see
  `docs/data-sources/`).

`macro_observations_asof(series_id, asof)` follows `financials_asof`'s
posture exactly: returns every visible row, does not collapse to "the
current best value" — that's an engine decision, not the store's.

## Consequences

- `ingest_seq` (ADR 0012) covers this table too, using the same shared
  counter, for the same tie-break reason as financials.
- Adding a fourth macro source later (e.g. CBE/CAPMAS for EGX's own
  macro/FX, `docs/BRIEF.md` §3) reuses this exact table and type — no schema
  change needed, just a new adapter and a new `series_id` convention.
- No `as_first_reported`-equivalent for macro series yet — nothing in
  Phase 3a needs "the vintage the market first saw" the way an event study
  needs "the first-reported earnings figure." Add it if and when Phase 3b's
  valuation model actually needs it, rather than now.
