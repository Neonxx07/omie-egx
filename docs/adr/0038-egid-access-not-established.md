# 38. EGID: no adapter, because access was not established

Date: 2026-09-20

## Status

Accepted. Revisit if EGID answers the email in `docs/data-sources/egid.md`.

## Context

EGID (`ticker.egidegypt.com`) publishes a Swagger UI over a 119-path market
data API covering exactly what this project lacks: EGX symbols with sectors,
index membership, trades, market depth, and daily history. It was
investigated on 2026-09-20 with a view to building a read-only adapter.

The investigation was bounded in advance: no authentication attempts, no
credential guessing, no probing of rate limits or access controls, three
seconds between requests, a User-Agent naming the project. A `401` would be
accepted as an answer rather than a puzzle.

## Decision

**No adapter.** The seven-endpoint adapter that prompted the investigation is
not built, because the condition it was made conditional on — confirmed
anonymous and legal access — is not met.

Six of the seven requested endpoints return `401 Unauthorized`. The seventh,
`getAllMarketWatchNames`, returns `200`, as do `getTickerInfo`,
`getGDRChanges`, `getExchangeRate` and `getMyIP`.

**Those `200`s are not treated as permission.** EGID's own OpenAPI document
declares `security: [{"Bearer": []}]` globally, with no path overriding it.
Their documentation says every endpoint needs a token; four endpoints answer
without one. When a service's stated intent and its behaviour disagree, the
stated intent is the better evidence of what is permitted, and the gap is
more likely a misconfiguration than an offer.

Three further facts point the same way. The split is not a coherent free
tier: `getTodayMarketWatch` is `401` while `getTickerInfo` returns a superset
of the same snapshot. EGID is "the sole authorized data provider for EGX
market data" and sells this commercially, so a free anonymous full-market
feed would undercut its own product. And no Terms of Use page exists — the
site carries only "Copyright © 2026 EGID. All rights reserved."

`docs/BRIEF.md` says: *"If a source's legal/technical access is unclear, STOP
and report it."* It is unclear. This stops.

## The cost of this decision, stated plainly

This is not a cheap "no", and pretending otherwise would misrepresent it.

`getTickerInfo` returns 233 symbols × 63 fields, and two of those fields are
things the project has repeatedly recorded as missing. `sector_id` is the
field `store.universe` has no source for. `EGX_INDEX30` / `70` / `100` is
*index membership* — which, archived daily, accumulates into precisely the
point-in-time constituent series that Gap C2 of
`docs/design/path-to-first-signal.md` calls unpurchasable at any tier, and
that three ecosystem surveys failed to find anywhere.

So the decision forgoes a live, free, machine-readable route to the project's
hardest unsolved data problem. It is still the right decision, because the
alternative is an archive built on an operator's apparent mistake, of data
that operator sells — and a research system whose central claim is that every
number carries defensible provenance cannot have that at its base.

It is worth noting what is *not* forgone: no history is reachable anonymously
in any case. `GetSymbolHistories`, `getIndexHistory` and `getSymbolGraphData`
are all `401`. An archive would have begun empty on 2026-09-20 and filled
forward, repairing none of the history already missing. The loss is real but
it is a loss of future accumulation, not of the back-history the event study
needs.

## Consequences

**One email decides it**, and it is now the cheapest unexplored lead in the
project, displacing MCDR. Two questions: are the anonymously-answering
endpoints intended to be public and archivable for private research, and what
does a research credential cost? Either answer is progress; "no" closes the
lead for nothing.

**The router is unaffected.** No EGID lane was added, because a lane whose
legal gate is `UNKNOWN` fails closed and would be inadmissible — correctly,
but it would also be noise. When EGID answers, a lane goes in with a `PASS`
or the lead is deleted.

**Raw payloads were not committed.** Status codes, response sizes and field
names are recorded in `docs/data-sources/egid.md`; the bodies are not. EGID
asserts copyright over the content, and committing it would be the
redistribution `docs/BRIEF.md` §3 forbids — the same rule that keeps EODHD
and FRED payloads out of this repository.

**`getMyIP` is a reminder, not a finding.** It returned this machine's public
IP. Every request made during the investigation was attributable, which is
the correct posture and also a reason not to return with a scraper.

## Alternatives rejected

**Build against the anonymous endpoints anyway.** They work, they are
unauthenticated, and no terms forbid it in writing. Rejected: the absence of
a written prohibition is not permission, and the operator's own spec states
the opposite intent. This is ADR 0026's judgement against the `egx` PyPI
package applied to a milder technique — that package spoofed a browser
User-Agent, where this would merely call an endpoint that answers. The
principle does not depend on the severity of the method.

**Build it but do not archive — query live only.** Weaker but still wrong:
the project's value comes from point-in-time history, so a live-only adapter
would deliver little while still relying on unestablished access.

**Ask EGID first, then decide.** This is not rejected — it is the
recommendation. It is separated from the build decision because the build
decision has to hold in the meantime.
