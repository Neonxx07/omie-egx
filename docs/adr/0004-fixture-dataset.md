# 4. Fixture dataset: synthetic, CSV, no bitemporal fields yet

Date: 2026-08-15

## Status

Accepted

## Context

`docs/BRIEF.md` §2 (Phase 0) calls the fixture dataset "the most important
instruction in Phase 0": everything downstream must be developable against
fixtures alone, since real EGX data acquisition (§3, §4 Phase 4) is a
separate, unsolved, parallel workstream.

Two things are explicitly *not* Phase 0: the bitemporal schema
(`effective_date`/`knowledge_date`, `halt_flag`, `limit_hit`, numeraire — all
Phase 1) and the event taxonomy tables (Phase 4). The fixture data therefore
needs to be a plausible **raw input** to a future loader, not already shaped
by a schema that doesn't exist yet.

Also relevant: §3's data-licensing rule — "Ship code that acquires data.
Never ship data" — refers to *vendor/real* data. Committing fixtures is
explicitly required by §2 and is not the same as redistributing licensed
market data, since the fixtures are synthetic.

## Decision

- **Format:** plain CSV (no DuckDB/Parquet yet — that's part of the Phase 1
  bitemporal store, not the raw fixture).
- **Content:** fully synthetic, seeded (reproducible) random-walk EOD price
  series — not real vendor data — for 5 EGX tickers (COMI, HRHO, SWDY, TMGH,
  EAST — real EGX-listed names, synthetic prices) and gold (XAU/USD), ~500
  rows total, plus 20 hand-entered synthetic disclosure records.
- **Schema:** raw OHLCV + currency only (`date, ticker, open, high, low,
  close, volume, currency`). No `effective_date`/`knowledge_date` split, no
  `halt_flag`/`limit_hit` — those are Phase 1 loader concerns; adding them now
  would mean designing the bitemporal schema early, out of sequence.
- Location: top-level `fixtures/`, not inside `packages/core`, since fixtures
  are consumed by a future data-loader package that doesn't exist yet, not by
  `core` itself.

## Consequences

- The Phase 1 loader will need to *impute* `knowledge_date` for this fixture
  data (e.g., same-day for EOD prices) — documented here so that decision
  isn't a surprise later.
- Because the data is synthetic, it cannot be used to validate real EGX
  microstructure claims (thin trading, limit locks) end-to-end until Phase 4
  real-source reconciliation lands. The event study fixture must therefore
  plant known, engineered abnormal returns rather than relying on realism.
