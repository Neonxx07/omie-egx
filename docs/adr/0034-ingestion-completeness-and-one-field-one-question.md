# 34. Ingestion completeness as an invariant; and one field, one question

## Status

Accepted. Supersedes ADR 0033's classification of the benchmark blocker.

## Context

Two problems, both about a field carrying more than it should.

## Part 1 — Ingestion completeness

ADR 0033 fixed a bug where the EODHD adapter dropped one row from every pull.
Fixing it was not enough, because **the bug was not a parser bug in kind.**

A silently dropped row is indistinguishable from a row that never existed.
Nothing downstream can catch it:

- **Reconciliation cannot.** It compares what two sources were *asked for*. A
  row neither source is asked about is invisible to it — and reconciliation is
  described in `docs/BRIEF.md` §4 as "the only automated error detector
  available for a market with no authoritative free API".
- **The calendar check cannot.** A missing session looks like a holiday, and
  EGX has plenty.
- **Nothing else looks.** The count was recorded, in a field nobody read,
  while the run reported success.

The consequence was not one wrong number. "242 trading days" propagated into
the README, `eodhd.md` in two places, ADR 0027 and the named constant
`REAL_SOURCE_TRADING_DAYS_AVAILABLE` before anybody noticed. A figure that
enters the documentation is very hard to get back out.

### Decision

`core.ingestion.CompletenessLedger` enforces, inside every adapter, at parse
time:

    rows_received == rows_accepted + rows_rejected

A violation **raises `IngestionIncomplete`**. It is not a warning, because a
warning is precisely what the previous behaviour amounted to.

Four design points, each load-bearing:

**The count comes from the payload, not the loop.** `receive()` takes the
payload length once, before parsing. A per-iteration counter would fail to
increment on exactly the rows that go missing, so the tally would agree with
itself while being wrong. This mirrors ADR 0028's rule that a trial count is
derived rather than supplied — for the same reason, that a number which can be
influenced by the code being audited is not evidence.

**Both directions are checked.** Over-accounting is as much a defect as
under-accounting: it means a row was counted twice or a record was fabricated.

**Every rejection carries a rule identifier and the row's content, redacted.**
"3 rows dropped" is not a diagnosis — it is the shape of the thing that hid the
original bug. Rules are stable identifiers rather than prose so counts stay
comparable across runs when the wording changes.

**Counting is never capped, only retention.** The original defect had a second
half: EODHD's dropped-row list was capped at ten and `rows_missing_fields` was
that list's length, so an eleventh malformed row vanished from the accounting
too. Content retention is capped at 50 samples; counts are not.

A note is not a rejection. The free-tier warning arrives attached to a row
that carries prices; that row is **accepted**, with the message recorded as a
note. Conflating the two is the original bug.

### The audit of the other adapters

Asked to check whether anything else could drop a row without saying so. Two
could:

| adapter | finding |
|---|---|
| **FRED** | `if obs["value"] == "."` — an unrecorded `continue`. FRED's missing-value sentinel is a legitimate absence, but the run reported fewer observations than it received and nothing said why. |
| **LBMA** | two unrecorded `continue`s: `usd_price is None` (a non-fix day) and an out-of-window date. |
| **Yahoo** | recorded drops as bare strings — naming neither the rule nor the row's content. Not silent, but not diagnosable. |
| **WGC** | clean. No skip path; a malformed row raises. Given a ledger anyway, so that a future `continue` added to that loop is caught by the invariant rather than by whoever notices the count later. |
| **EODHD** | the original. Now ledgered, with the sample cap no longer bounding the count. |

LBMA's window filter is recorded as an explicit rule
(`outside_requested_window`) rather than a silent skip, because "the caller
did not ask for it" and "we lost it" must be distinguishable. Both are
accounted; only one is a problem.

### Consequences

- A run that cannot account for every row fails, and **fails before seeding** —
  `run_bar_ingestion` calls `fetch()` first, so a partial series never reaches
  the store. Pinned by a test asserting both the store and the experiment log
  stay empty.
- The accounting reaches the immutable experiment log on every pull, so
  completeness is a permanent record rather than a check that ran once.
- Tested with a payload that reports more rows than it yields — the shape of a
  truncated or paginated vendor response, which is the realistic version of
  this hazard rather than a contrived one.

## Part 2 — One field, one question

ADR 0033 classified the COMI event-study blocker as
`METHODOLOGICALLY_BLOCKED`. That was wrong, and the way it was wrong is worth
recording because it will recur.

The reason it was chosen was not that the method was blocked. It was chosen so
that the page would state that two substitutions — a constituent-built index,
and mean-adjusted returns — had been measured and rejected. That is a real
requirement: a reader told only "not enough data" reaches for whichever
workaround looks cheapest, and for an event study those are exactly the two
that were measured to be unsafe.

But the requirement was served by bending the *reason*, and the reason then
said something false. With `EGX30.INDX` resolved, the benchmark gap is history
length, and a paid tier supplies it. That is `DATA_UNAVAILABLE` by this
project's own definition.

### Decision

**`reason` answers exactly one question: what would unblock this section?** The
four answers partition it — code (`ENGINE_NOT_BUILT`), data
(`DATA_UNAVAILABLE`), nothing obtainable (`METHODOLOGICALLY_BLOCKED`), or
nothing because it is not a gap (`NOT_APPLICABLE`).

Everything else gets its own field. `Unavailable.rejected_alternatives` carries
a tuple of `RejectedAlternative(name, why_rejected, evidence)`.

Structured rather than prose because the three parts are used differently: the
**name** lets a reader recognise the idea they were about to have, the
**reason** tells them why it fails, and the **evidence** lets them check the
claim instead of trusting it. "Rejected because it seemed unsound" and
"rejected because it produced CAAR up to +26% on zero-effect worlds" are
different statements, and only the second survives somebody deciding to try it
anyway.

The COMI page is now `DATA_UNAVAILABLE`, and the two closed doors render as
their own block — placed after the explanation, because a reader who has just
been told what is missing is at precisely the moment of reaching for a
shortcut.

### On keeping `METHODOLOGICALLY_BLOCKED`

It now has **no live instance.** That is a real cost: this project's own rule,
recorded in `DATA_UNAVAILABLE`'s docstring, is that an enum member must change
what somebody does.

It stays anyway, for a reason that survives that rule. The four cases
partition the question, and a partition with a missing case does not produce a
gap — it produces a *miscategorisation*, because the next ambiguous section
gets forced into the nearest available bucket. Which is exactly what happened
here before the member existed: the benchmark was `DATA_UNAVAILABLE` in ADR
0031, then `METHODOLOGICALLY_BLOCKED` in ADR 0033, and neither move was driven
by new information about the benchmark.

That it has no instance today is itself informative: **every gap in this system
is currently fixable by writing code or obtaining data.** That is a fact worth
being able to state, and it is only statable if the alternative case exists to
be empty.

### Consequences

- The rule is asserted directly by a test, not just documented: whatever the
  reason is, the rejected alternatives must be present and the reason must not
  be `METHODOLOGICALLY_BLOCKED`. A future edit that moves the rejections back
  into the reason fails.
- The UI renders `rejected_alternatives` for any section that has them, so the
  next engine to acquire closed doors gets the treatment without a UI change.
- ADR 0033's classification is superseded. Its finding that the symbol exists,
  and its account of why the search endpoint hid it, stand.

## Part 3 — Two smaller corrections

**The store was rebuilt, not migrated.** `omie_egx.duckdb` predated
`Bar.source`. It is gitignored and regenerable, so `tools/rebuild_store.py`
deletes and re-pulls. A migration would be code maintained forever for a
one-off, and the thing it migrates is a cache. The rebuilt store holds
`EGX30` 244 sessions and `COMI` 243, both `complete: true` under the Part 1
invariant, with the free-tier warning recorded as a note rather than a
rejection.

**COMI's split offset is −7 sessions, not nine.** ADR 0029 recorded "nine
sessions early" for the 2025-12-08 boundary against the 2025-12-17 action.
2025-12-08 to 2025-12-17 is nine **calendar days** and seven **trading
sessions**. The distinction matters because the offset is now a measured
distribution across the universe rather than one observation, and mixing
calendar and session counts in that distribution would have been meaningless.
See `docs/audits/2026-08-24-split-artifacts.md`.
