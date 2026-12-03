# How to run the daily EGX capture

The capture takes the EGX data that **cannot be back-filled** —
`investor-statistics` (buy/sell value by nationality and investor type —
**all instruments combined**: shares, treasury bills and bonds together, so
it is *not* a measure of stock-market buying; verified 2026-10-17),
`market-summaries` (breadth), and the intraday fields of `market-watch`.
These endpoints take no date parameter and serve only *now*, so a day not
captured is gone permanently. That is why this runs on a schedule rather than
when someone remembers.

No credential is involved. Every source is public, which is exactly what makes
unattended operation safe: a background job that reaches for the keychain can
raise an unlock prompt and hang forever.

## By hand

```bash
omie-warehouse daily              # capture today
omie-warehouse daily --dry-run    # show what would be fetched, write nothing
omie-warehouse daily --gaps       # which days in the last 30 have no capture
omie-warehouse daily --json       # machine-readable run report
```

Exit codes carry the severity:

| code | meaning |
|---|---|
| `0` | every source captured |
| `1` | something failed, but all of it is re-fetchable |
| `2` | **a perishable source failed in this run** — lost unless another capture holds the same session |

A capture date is not a session: Saturday's capture holds Thursday's session.
Every successful capture records the session its payload names, and after
each run (and after `--import-staged`) `reconcile` re-checks open losses: a
failure whose session another capture holds moves from `perishable_lost` to
`perishable_recovered` in the run index and that day's manifest. The original
run record and exit code are kept as evidence. Measured case: 2026-10-15's
`market-watch` timed out; the 2026-10-17 capture holds the 2026-10-15
session, so nothing was lost.

Since 2026-10-18 the run also captures `stock-info` and `stock-categories`
(listing master, liquidity tiers, short-selling eligibility). They are
reference snapshots, not perishable for the exit code; their day-to-day
changes feed `eventstudy.reference_changes`.

A run takes ~21 seconds, of which ~21 are deliberate pacing delay. It costs
33.9 MB of memory and 0.16 s of CPU; see
[`RESOURCE_BUDGET.md`](../RESOURCE_BUDGET.md).

## On a schedule

```bash
scripts/omie-schedule install        # 17:30 local, after the 15:30 close
scripts/omie-schedule install 18:00  # or pick a time
scripts/omie-schedule status         # is it loaded, and what did it last do
scripts/omie-schedule run-now        # trigger it immediately
scripts/omie-schedule uninstall
```

`launchd` rather than `cron`, because launchd runs a **missed** job when the
machine next wakes. A laptop shut at 17:30 would simply skip a `cron` entry,
and skipping is the one outcome this job exists to prevent.

### The job does not run from this repository — and that is deliberate

macOS **TCC** (Transparency, Consent and Control) protects `~/Documents`. A
`launchd` job is not the Terminal and inherits none of the Terminal's granted
access, so it could not even execute the interpreter inside the repo:

```
shell-init: error retrieving current directory: getcwd: ... Operation not permitted
/bin/sh: .../.venv/bin/omie-warehouse: Operation not permitted
```

Worse, a *read* of `~/Documents` from a launchd job **hangs** rather than
returning an error, because the consent dialog it wants has nobody to show it
to. An unattended job that hangs forever is precisely the failure this
subsystem exists to prevent.

So `install` copies four small modules to
`~/Library/Application Support/OMIE/runtime`, which TCC does not protect, and
the job runs entirely from there. **This is only possible because the capture
path is stdlib-only** — it needs no virtualenv, no polars, no browser, nothing
from the repo. The lightness and the schedulability are the same property.

Nothing is bypassed and no consent is circumvented: the job stops asking for
access it never needed.

### Bringing the captures back

The scheduled job writes to `~/Library/Application Support/OMIE/egx_data`.
Pull them into the repository warehouse:

```bash
omie-warehouse daily --import-staged
omie-warehouse daily --import-staged --overwrite   # replace days already here
```

The copy is **one-directional**. The staged files are the original evidence
and are never modified. A day already present in the repo is left alone
unless `--overwrite` is asked for, because it may already have been migrated
downstream and silently replacing it would make bronze disagree with raw.

### Checking it is alive

```bash
scripts/omie-schedule status      # prints the tail of the last run's output
omie-warehouse daily --gaps       # days with no capture at all
```

A healthy day looks like `2026-10-08  8/8 captured  market=Closed`. EGX trades
Sunday–Thursday, so **Fridays and Saturdays are expected to be absent** —
`--gaps` reports facts and leaves that judgement to you.

## If EGX starts rejecting plain HTTP again

The default fetcher is stdlib `urllib`. EGX's edge appliance rejected that
during Phase 0 and accepts it now (verified 2026-10-08, 8/8 endpoints).
Should that reverse, the failure is loud — a block page arrives as HTTP 200
carrying HTML, which `daily.py` records as `invalid_response` and exits 2.

**The refused source is skipped** and the other sources are still asked
([ADR 0055](../adr/0055-blocks-and-robots-do-not-stop-collection.md)). The
scheduled job ships no browser — a test asserts the staged runtime has none.
