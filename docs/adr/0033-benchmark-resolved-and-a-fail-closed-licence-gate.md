# 33. The benchmark symbol was there all along; and a fail-closed licence gate

## Status

Accepted. Supersedes ADR 0030's availability conclusion. Extends ADR 0032.

> **Amended by ADR 0034.** The COMI page's `METHODOLOGICALLY_BLOCKED`
> classification argued for below is withdrawn: with the symbol resolved the
> blocker is history length, which a paid tier supplies, so the reason is
> `DATA_UNAVAILABLE`. The rejected substitutions it was chosen to convey are
> now carried in a dedicated field. Everything else here stands.

## Context

Three unrelated pieces of work turned out to share a shape: each was a check
that reported success without having established anything.

## The benchmark exists

ADR 0030 concluded that no usable EGX index series was obtainable and
recorded four disqualifications for the one proxy that returned data. The
availability conclusion was **wrong**.

EODHD files indices under a virtual exchange rather than under the exchange
whose market they measure:

| symbol | result |
|---|---|
| `EGX30.INDX` | **243 rows, 2025-08-24 → 2026-08-20** |
| `EGX70.INDX` | 244 rows |
| `EGX100.INDX` | 244 rows |
| `CASE30.INDX` | HTTP 404 |
| `EGX30.EGX` | HTTP 404 |

The reason the error survived is the interesting part: `/api/search/EGX30`
returns `[]`. The vendor's search endpoint denies the existence of a symbol
the vendor's EOD endpoint serves. Every earlier attempt went through search
or guessed the `.EGX` suffix, and both routes report absence.

**The lesson is about the shape of the evidence, not the suffix.** "We
searched and found nothing" was treated as "it does not exist". Those are
different claims, and the second does not follow from the first when the
search is the thing under test. ADR 0030's four disqualifications of `EGPT`
remain correct; its conclusion that nothing else existed did not survive
asking a different way.

### What is unblocked, and what is not

The symbol is resolved and ingested via `EodhdAdapter.run_benchmark`. The
event study remains blocked on **length**:

> 243 sessions served, 250 required for the estimation window. A paid tier is
> the remaining gap and is not worked around.

The COMI page states this under `METHODOLOGICALLY_BLOCKED`. That choice is
worth defending, because the shortfall on its own is a data gap: a paid tier
would fix it, which is the definition of `DATA_UNAVAILABLE`. What makes the
state methodological is that **there is no way to proceed without it.** Both
substitutions are closed — a constituent-built index by survivorship, and
mean-adjusted returns by measurement (ADR 0031). A reader told only "not
enough data" will reach for exactly those two workarounds, so the page names
them and says why each is shut.

### The benchmark is not trusted on arrival

A benchmark error does not produce one bad number. It biases every abnormal
return computed against it, in the same direction, invisibly. So two
independently published EGX 30 year-end closes are used as **external**
anchors — the 2016 and 2023 year-end closes (levels not reproduced here) —
chosen far enough apart that the index level differs substantially between
them, so a series matching one by coincidence will not match the other.

Both lie outside our window. The check therefore reports **`PENDING`, not
`PASSED`**, and `is_validated` returns `False` when every anchor is pending.
This is the same distinction as ADR 0032's `NOT_AUDITABLE`: "we could not
check" is not "we checked". An unrunnable check reported as a pass launders
an assumption into an assurance, and a benchmark is the worst possible place
for that.

Validation runs on every ingestion and its outcome goes into the experiment
log, so a failing anchor leaves a permanent record. It does **not** gate
seeding — a quarantined series that can be inspected is more useful than one
that was discarded, and the log says which it is.

Nothing needs editing when the history extends. `validate_benchmark` decides
per anchor whether the data covers it, so a paid tier that backfills 2016
starts the comparison on its own. Pinned by
`test_a_matching_anchor_passes_once_the_history_reaches_it`.

## The adapter was dropping a session on every pull

Found while ingesting the index: the adapter returned 242 bars from a payload
of 243.

EODHD does not send its free-tier warning as a standalone object. It attaches
it to the **last price row**, OHLCV and all:

```json
{"date": "2026-08-20", "open": 1000.0, "close": 1005.0,
 "volume": 1000000,
 "warning": "Data is limited by one year as you have free subscription"}
```

(Shape only: the OHLCV values are **SYNTHETIC**; the date and the `warning`
text are as received.)

`_vendor_message` was checked first, and any row carrying a message was
skipped as prose. So a complete session was discarded from **every pull that
hit the tier limit — which is every pull** — and the lost session was always
the most recent one.

This is the origin of the "242 trading days" figure repeated in
`docs/data-sources/eodhd.md` §4a and §6, ADR 0027, the README and
`REAL_SOURCE_TRADING_DAYS_AVAILABLE`. The vendor served 243. One was ours.

The `242 < 250` conclusion is unchanged — the shortfall was never in doubt,
only its exact size — but the number was an artifact of our own code, and a
data-integrity ADR is the wrong place to leave that standing.

Fixed by separating "this row is prose" from "this row is malformed": a
message is recorded, and the row is still parsed when it carries price
fields. It is the same class of bug as the one corrected in Phase 4a, where
the adapter counted a dropped row but discarded its content — a message and a
payload arriving together, and the code assuming they are alternatives.

## The licence gate failed open

`pip-licenses --fail-on="GPL;GPL v2;GPL v3;LGPL;AGPL;AGPL v3"` is a denylist,
and it passed the build in two distinct ways it should not have.

1. **`peewee` reports `UNKNOWN`.** It ships no licence metadata, so the
   denylist matched nothing and the gate reported success on a package whose
   terms it had not established. peewee is in fact MIT — verified from the
   LICENSE file in its upstream repository — and it reaches this project as a
   transitive dependency of `yfinance`.
2. **Any unenumerated spelling passes.** `GPL-3.0-only`,
   `GNU General Public License v3`, `GPLv3+` and `LGPL-2.1-or-later` are all
   copyleft and none of them is the string `GPL v3`.

Replaced with `tools/license_gate.py`: an **allowlist**, fail-closed. Every
distinct identifier must be named to be accepted; anything else, including
`UNKNOWN`, fails.

- `UNKNOWN` is handled explicitly, never implicitly. The only route through
  is `VERIFIED_UNKNOWN`, which requires a named package *and* recorded
  evidence. peewee is listed there with its citation. Somebody had to go and
  look — which is precisely what the denylist let everyone skip.
- Compound expressions (`"BSD-3-Clause AND 0BSD AND MIT AND Zlib AND
  CC0-1.0"`) require every component. `OR` is also treated strictly:
  accepting one alternative would mean choosing which licence we rely on and
  recording that choice somewhere the gate cannot see.
- The allowlist is guarded against itself. `check_allowlist_integrity`
  rejects any entry containing `gpl`, `sspl`, `commons clause` or
  `proprietary`, so a future edit cannot quietly add `lgpl` and leave every
  other test passing.
- MPL-2.0 is allowed deliberately, with the reasoning stated: it is
  file-level copyleft that does not reach code importing it, and
  `hypothesis` and `certifi` are both MPL-2.0 and both used unmodified.

The cost is real and accepted: a new permissive dependency now fails the
build until somebody adds one line. Noisy and safe beats quiet and unvetted.
17 tests hold it, each isolating one way the denylist let something through.

## Consequences

- Three checks that reported success without establishing anything are now
  three checks that can fail: the licence gate, the benchmark validation, and
  the adapter's row accounting.
- `REAL_SOURCE_TRADING_DAYS_AVAILABLE = 242` remains correct for `COMI.EGX`
  over the current rolling window — re-measured after the fix — and is no
  longer an artifact.
- The real-data event study is still not started. The gates from ADR 0032
  (corporate-action verification: 27% of split events carry an artifact) and
  the 243/250 shortfall both remain shut.
- ADR 0030's availability conclusion is superseded; its `EGPT`
  disqualifications and its survivorship analysis of constituent-built
  indices stand.
