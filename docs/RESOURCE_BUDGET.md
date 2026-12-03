# Resource budget — what OMIE is allowed to cost the machine

**Measured 2026-10-08 on the development Mac (Darwin 25.3, Apple silicon).**
Every number here came from `/usr/bin/time -l` against the real command, not
from an estimate. Where a figure is reproduced, the command that produces it
is given so it can be re-run and disputed.

## The rule

> **The scheduled job must cost less than the machine's idle noise.**
> If a change makes the daily capture noticeably heavier, the change is wrong
> — not the budget.

This is not minimalism for its own sake. The daily capture exists to run
**unattended, on a laptop that is doing other things**, every trading day,
for years. A job that spikes memory or pins a core is a job the user will
eventually kill, and a killed job loses perishable data that cannot be
back-filled (see `warehouse/daily.py` — `investor-statistics`,
`market-summaries` and the intraday fields of `market-watch` have no date
parameter; a day not captured is gone permanently).

So lightness here is not a preference. **It is what makes the data series
continuous.**

## The budget, and what we actually spend

| | ceiling | measured | headroom |
|---|---|---|---|
| peak resident memory | 64 MB | **33.9 MB** | 1.9× |
| CPU time, whole run | 2.0 s | **0.16 s** | 12× |
| wall clock | 60 s | 21.4 s | — |
| network | 10 requests | 8 requests, ~220 KB (measured 2026-10-08); **10 from 2026-10-18** with `stock-info` (~250 KB) and `stock-categories` (~40 KB) — not yet measured | — |
| disk per trading day | 1 MB | **272 KB** (8 sources); ≈ 560 KB expected with 10 — to be re-measured | 3.7× → ≈ 1.8× |
| background processes | 0 | **0** | — |
| daemons / helpers resident | 0 | **0** | — |

Reproduce:

```bash
/usr/bin/time -l .venv/bin/omie-warehouse daily     # interactive
scripts/omie-schedule run-now                       # the real scheduled path
```

### What that means in context

`0.16 s` of CPU spread over a 21-second run is **0.75 % of one core**, and
the machine has more than one. 33.9 MB is **less than a single browser tab**.
Of the 21.4 seconds of wall clock, roughly 21 are `time.sleep` — see
*Politeness* below.

The process **starts, works, and exits**. Nothing stays resident between
runs: no daemon, no watcher, no server, no tray icon, no cache warmer. The
only thing that persists is a `launchd` plist, which costs nothing until the
clock strikes.

## The three decisions that produced those numbers

### 1. No browser

The original daily job drove headless Chromium, because `EGX_DATA_DISCOVERY.md`
recorded that plain HTTP was rejected by EGX's edge appliance. That was true
in Phase 0. **It is no longer true**: on 2026-10-08 all eight endpoints
returned `200` with valid JSON to a plain `urllib` request.

The cost of re-testing that assumption, rather than inheriting it:

| | opening and closing a browser, fetching nothing | the entire 8-endpoint capture over plain HTTP |
|---|---|---|
| peak RSS | **510 MB** | **33.9 MB** |
| CPU | **4.42 s** | **0.16 s** |

**15× the memory and 27× the CPU, to do strictly less work.** And 510 MB is
only the Python process — Chromium's own child processes are on top of it.

`warehouse/egx_http.py` is stdlib-only: `urllib`, `gzip`, `time`. No
dependency, nothing to install, nothing to keep up to date.

**The browser costs memory.** `warehouse/egx_browser.py` still exists and
`--browser` still selects it; plain HTTP is the default because it is far
lighter. A block is recorded and skipped (ADR 0055).

### 2. Heavy imports are paid only by the commands that use them

`warehouse/cli.py` imported `polars`, `warehouse.duck` (DuckDB) and
`warehouse.validation` (pandera) at module level. Every invocation paid for
all three — including `daily`, which touches none of them.

| | import cost of `warehouse.cli` |
|---|---|
| bare Python interpreter | 16.0 MB |
| `warehouse.daily` + `warehouse.egx_http` | 25.7 MB |
| **before** — imports at module level | **155.8 MB, 0.74 s** |
| **after** — imports inside their commands | **21.6 MB, 0.03 s** |

**130 MB and seven-tenths of a second, every run, for libraries the job never
called.** The fix was mechanical: move six imports from the top of the file
into the four command branches that use them.

A test enforces it — `test_the_daily_path_imports_no_analytical_stack` parses
`cli.py`, `daily.py` and `egx_http.py` with `ast` and fails if `polars`,
`duckdb`, `pandera`, `pyarrow`, `pandas` or `playwright` appears at module
level. **Function-local imports pass; top-level ones do not.** This is
asserted rather than remembered because one convenience import at the top of
a file silently undoes it and *nothing breaks* — the job just gets six times
heavier, quietly, forever.

### 3. Nothing is buffered without a limit

`egx_http.MAX_BYTES` caps a single response at 32 MB and **refuses** rather
than buffering past it. `market-watch` is ~210 KB; a multi-megabyte body
would mean the endpoint changed shape, and the right response to that is a
recorded failure, not an out-of-memory kill on an unattended machine at
17:30.

## The payoff: lightness is what made the job schedulable at all

This was not the goal, and it is the most useful thing that came out of it.

macOS TCC protects `~/Documents`, and a `launchd` job is not the Terminal. The
scheduled capture could not execute the interpreter inside the repository at
all, and a *read* of `~/Documents` from launchd **hangs** rather than
erroring — waiting on a consent dialog with nobody to show it to. An
unattended job that hangs forever is the exact failure this subsystem exists
to prevent.

The options looked like: move the repository out of `~/Documents`, or grant
Full Disk Access to a Python interpreter. Both require the operator to decide
something.

**Neither was necessary, because the capture path no longer needs the
repository.** Once the browser was gone and the analytical imports were lazy,
`daily.py`, `egx_http.py` and `layout.py` imported nothing but the standard
library. Four files, ~30 KB, copied to
`~/Library/Application Support/OMIE/runtime` — which TCC does not protect —
and the job runs from there with the system-independent `uv` interpreter.

Verified end to end on 2026-10-08 through `launchd` itself, not simulated:

```
2026-10-08  8/8 captured  market=Closed      exit 0
```

Captures land in a staging warehouse and are pulled in deliberately with
`omie-warehouse daily --import-staged`, one-directionally.

**Nothing is bypassed.** No consent is circumvented and no protected location
is read; the job simply stopped asking for access it never needed. Had it
still required polars, DuckDB and Chromium, none of this would have been
available and the answer would have been "please change a system setting".

Two tests hold it in place: one asserts the staged module list is the exact
transitive closure of the capture path (a missing module means `ImportError`
at 17:30 with nobody watching), the other that it imports nothing outside the
standard library.

See [`how-to/run-the-daily-capture.md`](how-to/run-the-daily-capture.md) and
[ADR 0044](adr/0044-the-unattended-job-must-be-lighter-than-idle-noise.md).

## Politeness is a separate budget, and it is not being optimised

21 of the run's 21.4 seconds are `time.sleep`. **That is deliberate and must
not be removed.**

`egx_http.MIN_INTERVAL = 3.0` paces requests to EGX. `mubasher.py` uses
`5.0`, matching `mubasher.info/robots.txt` `Crawl-delay: 5`. Sleeping costs
this machine nothing measurable — the CPU figure above already includes all
of it — while removing it would make us noticeably heavier on **someone
else's** server.

**Being light on our machine is not a licence to be heavy on theirs.** The
two budgets are independent, and only one of them is ours to spend.

## Where the weight actually is, and why it is acceptable

| | size | when it is paid |
|---|---|---|
| `.venv` | 937 MB | **development only** — never touched by the daily job |
| `egx_data` (whole warehouse) | 7.6 MB | grows ~272 KB per trading day |
| one day of capture | 272 KB | ~68 MB per year at 250 trading days |

The virtualenv is large because it contains polars, duckdb, pandera,
pdfplumber and Playwright's Python bindings. **None of that is resident
during a daily run** — it is disk, available on demand, and the lazy-import
rule above is exactly what keeps it off the heap.

The warehouse growing at 68 MB/year is the price of never losing a day. That
is the trade this project is explicitly making.

## Rules for anything added later

1. **Measure before you claim.** `/usr/bin/time -l` on the real command. No
   "this should be fast".
2. **The scheduled path imports nothing heavy at module level.** If a command
   needs polars, it imports polars inside itself. The test will tell you.
3. **No resident process.** Start, work, exit. If something seems to need a
   daemon, it almost certainly needs a `launchd` entry instead.
4. **No unbounded buffer.** Every read of a remote body has a ceiling and a
   refusal path.
5. **Re-test inherited constraints.** The browser requirement was real, then
   quietly stopped being real, and cost 15× memory for an unknown number of
   runs before anyone checked. Assumptions about other people's
   infrastructure expire.
6. **Never optimise the politeness delay.** It is not our resource.
7. **If a feature cannot fit the budget, it does not run on the schedule.**
   It becomes a command the operator invokes deliberately. Heavy work is
   allowed — heavy *unattended* work is not.
