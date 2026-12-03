# 9. `Evidence.unit_kind` resolves the numeraire None-ambiguity

Date: 2026-08-15

## Status

Accepted — supersedes the deferral in [ADR 0007](0007-numeraire-deferred-to-engine-layer.md)
regarding the meaning of `numeraire=None`; ADR 0007's substantive point (the
EGP+USD-always-both invariant is an engine-layer convention, not a type-level
field on `Evidence`) still stands.

## Context

`Evidence.numeraire: Currency | None` was ambiguous: `None` meant both "this
value is dimensionless, a currency doesn't apply" (a divergence score, a
z-score) and "nobody filled this in" — the same representation for a
deliberate design choice and a bug. Nothing enforced that a monetary value
actually carried a currency.

## Decision

Add `unit_kind: UnitKind` to `Evidence`, with three members: `MONETARY`,
`RETURN`, `DIMENSIONLESS`. A `__post_init__` validator raises `ValueError` if
`unit_kind` is `MONETARY` or `RETURN` and `numeraire` is `None`.
`DIMENSIONLESS` is the only kind where `numeraire=None` is valid — it's now
an explicit statement, not a default nobody double-checked.

## Consequences

- Every existing and future `Evidence` construction must now supply
  `unit_kind`. All Phase 1 call sites (tests) were updated.
- A divergence score or information-flow-anomaly score (§8) is
  `DIMENSIONLESS`; any event-study abnormal return or gold valuation gap is
  `RETURN` or `MONETARY` and must carry a `Currency`.
- This does not implement the "always both EGP and USD" invariant itself —
  that remains an engine-layer convention per ADR 0007, now easier to check
  in review since a `RETURN`/`MONETARY` `Evidence` can no longer silently
  omit its currency.
