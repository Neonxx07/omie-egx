# 11. `UniverseMembership` rows are full-state snapshots, not patches

Date: 2026-08-16

## Status

Accepted — resolves an ambiguity flagged in a review of ADR 0010.

## Context

ADR 0010 fixed `universe_asof` to use only the most recently known row per
entity, discarding earlier rows entirely once a later one is visible. That
fix makes an implicit assumption explicit: whichever row is "most recently
known" must, on its own, fully describe the entity's current membership
state. If a caller could insert a *partial* amendment — e.g. a row that only
updates `delisting_reason` while leaving `delisted_at` at its dataclass
default (`None`) — the latest-row-wins query would silently "undelist" the
entity, because nothing carries the previous row's `delisted_at` forward.

This was a real, exploitable gap: `UniverseMembership.delisted_at`,
`delisting_reason`, and `delisting_return` all defaulted to `None`, so
*omitting* them at any call site — not just an intentional "still listed"
snapshot — produced the same row shape as an intentional one. Nothing
distinguished "this entity is not delisted" from "I forgot to carry this
field forward."

## Decision

1. **Rows are full-state snapshots.** Every `UniverseMembership` passed to
   `seed_universe` must restate the entity's complete current membership
   state as of its `knowledge_date` — not a diff against the previous row.
   Documented on the dataclass itself and on `seed_universe`.
2. **No more silent defaults.** `delisted_at`, `delisting_reason`, and
   `delisting_return` are no longer optional-with-default on
   `UniverseMembership` — every construction site must pass all three
   explicitly (typically `None, None, None` for "still listed"). This
   doesn't prevent a caller from constructing a wrong snapshot, but it
   removes the specific failure mode of *accidentally* doing so by omission,
   which was the realistic way this bug would have recurred.

## Consequences

- All existing call sites (tests, the planted-future dataset) were updated
  to pass the three fields explicitly.
- This is a documentation-and-friction fix, not a runtime validator — the
  store still cannot verify that a snapshot is *semantically* complete
  (e.g. that a caller didn't forget to restate an unrelated field added
  later). If `UniverseMembership` grows more fields, this same risk
  reappears for those new fields; revisit this ADR then.
- A real MCDR/EGX ingestion pipeline (Phase 4+) should build its amendment
  rows by reading the entity's current known state and updating only the
  changed field in application code, rather than hand-assembling snapshots
  — this ADR's fix reduces the blast radius of forgetting that, it doesn't
  make forgetting it impossible.
