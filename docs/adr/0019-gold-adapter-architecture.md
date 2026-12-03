# 19. Gold adapter architecture: DI for testability, mandatory log_run, package boundary

Date: 2026-08-16

## Status

Accepted.

## Context

Phase 3a (`docs/BRIEF.md` §2 build order — the adapters slice of Phase 3,
explicitly without the valuation model or UI) needs FRED, LBMA, and WGC
adapters that write into the store. Three concerns shaped the design:

1. **Testability without live network calls or real credentials.** FRED
   requires a real API key this environment doesn't have; hitting live
   external endpoints from an automated test suite would make it flaky and
   dependent on third-party uptime, and isn't necessary to verify parsing
   logic.
2. **`log_run` must never be skippable.** `ExperimentRun` has had no caller
   since Phase 1 (docs/adr/0015 deferred it explicitly, pending a first real
   engine). These adapters are that first engine.
3. **Confidence varies sharply by source.** FRED's API is well-documented
   and stable; LBMA's commonly-referenced JSON feed is unverified; WGC has
   no confirmed public endpoint at all. Treating all three with equal
   confidence would misrepresent the actual risk.

## Decision

- **A new package, `packages/gold`**, depending on `omie-core` (for
  `MacroObservation`/`BitemporalStore`/`ExperimentRun`) plus `requests` —
  kept out of `packages/core` so core stays free of HTTP/network
  dependencies.
- **A narrow `HttpClient`/`HttpResponse` `Protocol`** (`gold.adapters.http`)
  instead of importing `requests.Session` directly into each adapter's
  public surface. Tests inject a fake object satisfying the Protocol; the
  real default is `requests.Session()`. No adapter test touches the
  network or needs a real API key.
- **One shared `run_adapter()` helper** (`gold.adapters.base`) that every
  adapter's `.run()` method calls: fetch → `store.seed_macro_observations`
  → build an `ExperimentRun` (with a best-effort `git rev-parse HEAD` for
  `git_sha`, falling back to `"unknown"` rather than raising) →
  `store.log_run`. No adapter calls `seed_macro_observations` directly
  outside this helper, so a run can't write data without also logging
  itself — this is what makes "every adapter run must call log_run" true by
  construction, not by each adapter separately remembering to do it.
- **Confidence is stated per-source, not glossed over:**
  - `FredAdapter`: confident default endpoint, requires a real
    `FRED_API_KEY` (constructor arg or env var) — no default key, ever.
  - `LbmaAdapter`: a documented default URL flagged explicitly as
    unverified, mirroring `docs/BRIEF.md` §3's own treatment of
    `egxapi.com`. `docs/data-sources/lbma.md` lists exactly what needs
    confirming before this is more than a development convenience.
  - `WgcAdapter`: no default URL guessed at all. It only parses a
    user-supplied CSV file — there is no public endpoint this project is
    confident enough to code against.

## Consequences

- Each adapter's `fetch()` method is pure (given an injected client/file, no
  side effects beyond parsing) and unit-testable in isolation; `.run()` is
  the only method that touches `BitemporalStore`.
- `MacroObservation.knowledge_date` is derived from each source's own
  publication signal (FRED `realtime_start`, LBMA fix time, WGC
  `report_published`) inside `fetch()`, not stamped at fetch time — see ADR
  0018 for why that distinction matters.
- Using LBMA/WGC in anything beyond local development requires manually
  completing the verification steps in their `docs/data-sources/*.md`
  entries first. Nothing in the code enforces this — it's a documented
  human gate, the same posture the brief itself takes toward `egxapi.com`.
- This does not build Python entry-point adapter discovery
  (`docs/BRIEF.md` §6) — three directly-importable adapter classes are
  enough for Phase 3a; a plugin registry is premature before a fourth
  asset class or venue actually needs one.
