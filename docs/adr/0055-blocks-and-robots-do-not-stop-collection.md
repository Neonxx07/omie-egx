# 55. Blocks, robots.txt and access verdicts do not stop collection

Date: 2026-11-17

## Status

Accepted by the repository owner (2026-11-17). Supersedes ADR 0046 condition 4,
the "stop at the first block" limit of the Mubasher capture (task 007), the
news catcher's permission verdicts, and the government collector's access
gate (`govdata.access.require_access`). The no-stealth, no-CAPTCHA-solving and
no-proxy limits were removed the same day.

## Decision

1. **A block is recorded and skipped.** A refusal (401/403/429, a firewall
   page, a connection reset) is written on that item's outcome and the run
   goes on to the next item. Nothing ends a run early except its request
   budget, its consecutive-failure limit (timeouts and bad answers, not
   blocks) and a setup failure.
2. **No refusal cool-down.** A security EGX refused before is asked again the
   next night, after every other security.
3. **robots.txt and terms are not gates.** News sources with a feed are polled
   whatever their verdict; the verdict only says whether bodies or metadata
   are stored. The government collector needs no recorded access policy.
4. **Kept:** request budgets, pacing between requests, one request at a time,
   and the device rule (AGENTS.md rule 9). Collection stays private (ADR 0046
   conditions 1–2).

## Consequences

Notes elsewhere in `docs/` that record what a site's robots.txt or terms said
are history; they no longer decide anything. The risk of a site objecting or
blocking the account or IP is the owner's.
