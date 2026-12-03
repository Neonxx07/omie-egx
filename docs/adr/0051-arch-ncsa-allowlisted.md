# 51. `arch` is adopted, and NCSA joins the licence allowlist

Date: 2026-10-30

## Status

Accepted by the repository owner.

## Context

The Atlas testing protocol (`docs/research/atlas/protocol.md`) requires:
* a joint test of the best rule against every rule tried (White's Reality
  Check, Hansen's SPA, Romano–Wolf StepM);
* calibrated volatility ranges.

`bashtage/arch` is the maintained Python implementation of both:
* `arch.bootstrap`: SPA, StepM, MCS, stationary/circular block bootstrap,
  optimal block length;
* `arch.univariate`: GARCH, EGARCH, GJR, HAR.

Its licence is the University of Illinois/NCSA Open Source License, which is
BSD-style and OSI-approved. GitHub's API reports it as `NOASSERTION`; PyPI
reports `NCSA`. The gate rejected it only because `ncsa` was not listed.

## Decision

1. `ncsa` and `university of illinois/ncsa open source license` join
   `ALLOWED_LICENSES` in `tools/license_gate.py`. The copyleft guard is
   unchanged.
2. `arch==8.0.0` (released 2025-10-21) is a dependency of `omie-inference`
   only. It brings pandas and statsmodels, both already allowlisted.
3. The licence notice is preserved in `THIRD_PARTY_NOTICES.md`.

## Consequences

* OMIE's statistics can run SPA/StepM over the trial ledger's rule
  families, and GJR/EGARCH ranges for the forecast report card.
* Upgrades are deliberate: the pin changes only with a recorded check of
  the new release's licence.
