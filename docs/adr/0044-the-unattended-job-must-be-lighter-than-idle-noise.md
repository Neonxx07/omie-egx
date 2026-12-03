# 44. The unattended job must be lighter than the machine's idle noise

Date: 2026-10-08

## Status

*Amended by [ADR 0046](0046-owner-supersedes-0026-private-egx-collection.md):
a block is recorded and skipped ([ADR 0055](0055-blocks-and-robots-do-not-stop-collection.md)).*

Accepted. Implemented in `warehouse/egx_http.py` and `warehouse/cli.py`,
enforced by `test_the_daily_path_imports_no_analytical_stack`. Budget and
measurements in [`docs/RESOURCE_BUDGET.md`](../RESOURCE_BUDGET.md).

## Context

The daily capture (ADR-adjacent: `warehouse/daily.py`) exists because a
large part of EGX's data is **perishable** — `investor-statistics`,
`market-summaries` and the intraday fields of `market-watch` take no date
parameter and serve only *now*. A day not captured is gone permanently, which
is why the 2026-09 drawdown has no flow data and never will.

Its value therefore depends entirely on **running every trading day for
years, unattended, on a laptop that is doing other things**. That makes
resource cost a correctness property, not an aesthetic one: a job that spikes
memory or pins a core is a job that gets killed, and a killed job silently
breaks the series it exists to protect.

As first built, the job cost **162 MB resident and 0.52 s of CPU** to fetch
eight JSON documents totalling ~220 KB. Two causes, both invisible:

1. It launched **headless Chromium**, because `EGX_DATA_DISCOVERY.md` recorded
   from Phase 0 that EGX's edge appliance rejected plain HTTP clients.
2. `cli.py` imported **polars, DuckDB and pandera at module level**, so every
   invocation — including the one that touches none of them — paid ~130 MB.

Neither was a bug. Nothing failed. That is precisely what made them durable.

## Decision

**A scheduled OMIE job must cost less than the machine's idle noise**, under
an explicit budget: ≤64 MB peak RSS, ≤2 s CPU, zero resident processes
between runs. Measured with `/usr/bin/time -l` against the real command, not
estimated.

### Inherited constraints about other people's infrastructure expire

The browser requirement was **true when recorded and false when re-tested**.
On 2026-10-08 all eight endpoints returned `200` with valid JSON to a plain
`urllib` request. The cost of not having re-tested:

| | browser: open and close, fetch nothing | plain HTTP: the entire 8-endpoint run |
|---|---|---|
| peak RSS | 510 MB | **33.9 MB** |
| CPU | 4.42 s | **0.16 s** |

15× the memory and 27× the CPU, for strictly less work.

So `warehouse/egx_http.py` — stdlib `urllib`, `gzip`, `time`, no dependency —
became the default. **The browser was kept, not deleted**: `--browser`
selects it, so if the appliance changes its mind the workaround is a flag
rather than a rediscovery under pressure. The cheap path is the default; the
expensive path is opt-in.

### The scheduled path imports nothing heavy at module level

Six imports moved from the top of `cli.py` into the four command branches
that use them. `warehouse.cli` went from **155.8 MB / 0.74 s** to
**21.6 MB / 0.03 s** to import.

This is **asserted by a test that parses the AST**, not left to discipline.
Function-local imports pass; top-level ones fail. The reason is that a single
convenience import at the top of a file undoes the whole thing and *nothing
breaks* — the job just becomes six times heavier, quietly, forever. That is
the same failure mode as the browser, and it deserves the same treatment:
a machine check rather than a memory.

### Politeness is a separate budget and is not ours to spend

21 of the run's 21.4 seconds are `time.sleep`, pacing requests to EGX at
3.0 s and to Mubasher at the 5 s its `robots.txt` asks for. The CPU figure
above already includes all of that sleeping; it costs this machine nothing
measurable. **Being light on our machine is not a licence to be heavy on
someone else's server**, and no optimisation may touch that delay.

### Heavy work is allowed; heavy *unattended* work is not

If a feature cannot fit the budget it does not go on the schedule. It becomes
a command the operator invokes deliberately, where a visible cost is a cost
someone consented to.

### The unforeseen payoff: it is what made the job runnable at all

macOS TCC protects `~/Documents`, and `launchd` could not execute the
interpreter inside the repository — nor read from it, which **hangs** rather
than failing, waiting on a consent dialog nobody can see. The apparent
choices were "move the repository" or "grant Full Disk Access to a Python
binary", both requiring an operator decision about their machine.

Neither was needed. Once the browser was gone and the analytical imports were
lazy, the capture path imported **nothing but the standard library**, so it
no longer needed the repository at all. Four files are staged to
`~/Library/Application Support/OMIE/runtime`, which TCC does not protect, and
the job runs from there. Verified through launchd itself on 2026-10-08:
`8/8 captured, exit 0`. Captures are pulled back one-directionally with
`omie-warehouse daily --import-staged`.

Had the job still required polars, DuckDB and Chromium, this escape would not
have existed. **The budget bought a capability, not just a smaller number.**

## Consequences

**Good.** The daily job runs at 33.9 MB and 0.75 % of one core, with ~1.9×
memory and ~12× CPU headroom. It starts, works and exits — no daemon, no
watcher, no cache warmer, nothing resident between runs. Removing Playwright
from the scheduled path also removed a browser-version dependency from the
thing that must keep working untouched for years.

**Cost.** Lazy imports are less conventional than a tidy import block, and a
contributor will eventually be surprised that `import polars` sits inside a
function. The test's failure message names this ADR, which is the mitigation.

**Risk accepted.** If EGX restores WAF enforcement the default path starts
failing. It fails *loudly* — `daily.py` records a non-JSON 200 as
`invalid_response` and exits 2 — and `--browser` restores the old behaviour
immediately. A silent fallback was rejected: it would hide a 15× cost
increase behind a success.
