# 42. Provider-agnostic acquisition: many sources, none trusted absolutely

Date: 2026-09-20

## Status

Accepted.

## Context

Price acquisition was one adapter per vendor — `adapters/eodhd.py`, a Yahoo
path inside `fx.py` — each with its own symbol constants, its own failure
behaviour, and no way to ask two of them the same question. Adding a third
meant a third bespoke path, and nothing could reconcile them.

## Decision

A provider contract, a reconciliation layer, and one service the rest of OMIE
calls without knowing which vendor answered.

### A provider never raises for an expected condition

No API key, a rate limit, an unsupported symbol, a truncated response, an
access refusal: each is a `ProviderResult` with a status. Only genuine
programming errors propagate, and `ProviderRegistry.fetch_all` catches even
those so one broken provider cannot take a batch down.

This makes "keep working when a provider is unavailable" a property of the
type rather than of every call site remembering a `try`.

### Every provider is asked; the chain does not stop at the first success

A fallback chain that stops at the first answer is cheaper and can never
corroborate anything. Provider disagreement is *information* here — it is how
the 2026-08-24 audit found 138 bad split adjustments — so the cost of the
extra requests buys the only cross-check the project has.

### Priority decides presentation, never truth

A reconciled row carries every contributing source, each source's close, and
its relative difference from the presented value. Two sources agreeing within
50bp is `CONFIRMED`; disagreement is `DISPUTED` **with both values kept**.

`SINGLE_SOURCE` is deliberately not `CONFIRMED`. Unanimity of one is not
corroboration, and collapsing them would let one vendor's error read as
consensus.

`confidence` is the share of contributing sources agreeing — a measurement.
The brief's instruction was to avoid fake certainty, and a hand-tuned score
would have been exactly that.

### Missing fields are never backfilled from another provider

Mixing Yahoo's close with Finnhub's volume produces a row no source ever
reported and which therefore cannot be checked against anything. A field
absent from the presented source stays absent, and a row missing a price is
counted `unstorable` rather than completed.

### Providers request only verified tickers

No format construction, no candidate lists. ADR 0039 recorded why with
evidence: Alpha Vantage's `SYMBOL_SEARCH` for `COMI` returns a US commodity
index fund and a Canadian REIT, so try-until-something-answers binds CIB to a
Canadian REIT and reports success. An unverified mapping is
`SYMBOL_UNSUPPORTED`.

`symbols.resolve` was added for the inverse direction — any *recorded*
spelling to one security — and has no fuzzy tier. `"Commercial
International"` resolves to nothing. Aliases require `linked_by` evidence;
the EGX-spelling alias for CIB is linked by ISIN, not by resemblance.

### Storage is the existing bitemporal store

Not a new Parquet tree. The store already provides append-only writes,
`knowledge_date` separate from `effective_date`, the `asof` API, the leakage
suite and the run log. A parallel analytical layer would duplicate all of
that and be exempt from every one of its guarantees.

It is also the backfill checkpoint: resumability comes from querying what is
stored, so there is no progress file that can disagree with reality.

### EGID is an interface and stays inert

No EGID endpoint has ever been called successfully by this project. With no
credentials the provider makes no request. **With credentials it still makes
no request**, and says why: the request and response shapes are unverified, so
an implementation would be guesswork dressed as a feature. The paths are
recorded for whoever implements it against a real token.

### The EGX reference client exists despite being unreachable here

`www.egx.com.eg` resets non-browser clients from this network — measured
10/10. The client is written anyway, with an ordinary contactable User-Agent
and **no browser impersonation**; a test asserts the agent contains no
"Mozilla", "Chrome", "Safari" or "Gecko". ADR 0026 disqualified a package for
that technique and the rule cannot be ours only when inconvenient.

On a reset it returns `NOT_PERMITTED` and names the fallback:
`omie-data search --from-file`, parsing a response the operator saved from a
browser. The parser is tested against the response shape the operator
confirmed.

## Consequences

**`--all` currently means one security.** The master holds COMI. The pipeline
is not the constraint; verified mappings are. Raising that number means
verifying names — via EGX's own service, or by cross-referencing EODHD's
276-symbol list — not loosening the resolver.

**Two of four price providers are honest dead ends today.** Alpha Vantage does
not carry EGX, recorded as a verified absence rather than rediscovered every
few weeks. Finnhub has no verified mapping. Both are wired and will work the
moment a mapping is registered, which is the point of the abstraction.

**`knowledge_date` equals `effective_date` for acquired bars.** Vendors do not
publish revision vintages, so a restatement is currently indistinguishable
from an original print. The store supports the distinction; no provider
supplies it. Recorded here rather than left to be discovered.

**The `update` lookback is deliberate.** Re-requesting a few days either side
of the boundary means a provider correction surfaces as a dispute instead of
silently overwriting stored data.

## Alternatives rejected

**A Parquet lake under `data/raw|normalized|canonical`.** The brief suggested
it. Rejected: it would be a second data layer with none of the store's
guarantees, and the store's own `asof` semantics are the thing the research
engines depend on.

**Stop at the first provider that answers.** Cheaper, simpler, and it destroys
the only cross-vendor check available.

**A numeric quality score per row.** Compresses several different questions —
did sources agree, how many were there, did validation pass — into one number
whose meaning nobody can state. Kept as three separate fields instead.

**Implement EGID against the OpenAPI document without a credential.** The
shapes are declared but unverified, and an untested integration that looks
finished is worse than an honest `NOT_PERMITTED`.
