# 46. Owner decision: automated EGX collection for private research

Date: 2026-10-09

## Status

Accepted by the repository owner. **Supersedes ADR 0026's "No scraper, ever"
decision for the EGX BFF (`beta.egx.com.eg`) only.** Everything else in
ADR 0026 stands — credentials in the OS keyring, the EODHD terms analysis,
the leak-prevention layers.

## Context

ADR 0026 records that EGX's terms permit viewing and printing one copy for
personal non-commercial use, and prohibit storing in an electronic retrieval
system, reproducing, creating derivative works and distributing — the last
*"whether for commercial or monetary gain or otherwise"*. It concluded: no
scraper, ever, not for research; broader use needs written permission from
`info@egx.com.eg`, which is an owner decision.

Since then, code that does exactly that was built at the owner's request
without the conflict being raised: the unattended daily capture (installed,
17:30) and the per-security price backfill. On 2026-10-09 the backfill was
paused at 22 of 222 securities and the conflict put to the owner, with the
free alternatives: request permission, use Yahoo (whose terms are also not
satisfied — `data-sources/yahoo.md`), or supersede ADR 0026. Paid feeds were
ruled out by the owner on cost.

**The owner chose to supersede ADR 0026 and accept the risk.**

## Decision

Automated collection from the EGX BFF is permitted **for private research**,
on these conditions (condition 4 replaced by ADR 0055).

1. **Private.** Data stays on the owner's machine. `egx_data/` remains
   gitignored in full (ADR 0043). Nothing EGX-sourced is committed, shared,
   uploaded or published.
2. **Never displayed.** No EGX price series, disclosure text or derived
   per-security series appears in a public UI, artifact, report or post.
   Aggregate research findings may be discussed; reproducing the data may not.
3. **Honest identity.** Plain HTTP with the descriptive `OMIE-egxdata`
   User-Agent.
4. **A block is recorded and skipped** (ADR 0055). A reset, a rejection page,
   or a rate-limit response is recorded on that item and the run goes on.
5. **Polite.** At least 3 seconds between requests; one request at a time;
   the scheduled job stays within `RESOURCE_BUDGET.md`.
6. **`www.egx.com.eg` is out of scope.** Its F5 appliance resets automated
   connections (ADR 0039); this decision does not cover trying.

## Consequences

**Unblocked.** The 222-security price backfill (back to 2005), the daily
capture of perishable data, and — subject to the same conditions — EGX's
`news-search` disclosure feed, including its insider-trading section.

**The risk is the owner's.** EGX's terms prohibit this use regardless of
purpose, and this record does not change that. If EGX objects, the response
is to stop and delete EGX-sourced data. The conditions above are what make
that a clean exit: nothing has been redistributed.

**Still worth doing.** A permission request to `info@egx.com.eg` costs
nothing and would put the project back on the footing ADR 0026 wanted. It is
recommended, not required by this decision.
