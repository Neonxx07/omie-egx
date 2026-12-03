# Code review — findings, fixes, and what they have in common

**Date:** 2026-08-26. Whole-repository review, prompted by no specific failure.
**Method:** runtime probes of edge cases, static sweeps, and differential
checks against each component's own stated invariants — not reading alone.
Every finding below was reproduced before it was written down.

**Result:** 9 findings. 5 fixed with regression tests; 4 recorded as accepted
risk with the reasoning. 528 tests pass, mypy `--strict` clean over 68 files,
licence gate passes.

---

## The pattern worth naming

Three of the five fixed bugs are the same shape, and it is not "someone was
careless":

> **The system computed the right answer and then reported a different one.**

- The completeness ledger counted 25 malformed rows; `rows_missing_fields`
  returned 10, because it measured the *capped sample list* instead of the
  ledger.
- The pipeline knew exactly which files it had written; the manifest listed
  *whatever was in the directory*, including 55 pages of a different document.
- The header map knew `dividend_yield` was unmapped; nothing asked it, so 234
  securities reported `None`.

In each case the authoritative value existed and a convenience readout drifted
from it. That is a more dangerous failure than a wrong calculation, because
every test of the calculation still passes. **The lesson for this codebase: a
derived readout must be derived from the authority, not reconstructed beside
it** — and where a check exists, something must assert that the check actually
ran over what it claims to cover (§F1 is the clean example of that going
wrong).

---

## Fixed

### F1 — HIGH — `pdf_reader` attributed another document's pages to this one

`manifest.json` built its artifact list by listing the output directory. Run a
2-page document into a directory that had held a 57-page one and the manifest
records five text files, `pages_total: 2`, and the *new* document's SHA-256.

Reproduced:

```
after 5-page doc  : page_001..page_005.txt
after 2-page doc  : page_001..page_005.txt
manifest pages_total    : 2
manifest artifacts.text : [page_001 … page_005]      ← 3 belong to another PDF
manifest sha256         : 67a95ebe418a093f           ← the 2-page document
```

This is provenance corruption in the component whose entire purpose is
provenance, and it is silent: nothing raises, and the numbers in
`document.json` are individually correct.

**Fix.** A `_Written` record accumulates the paths the run actually creates,
and the manifest is built from that. The directory is never listed.
`_artifacts()` is deleted rather than repaired — the bug was the approach.

**Test.** `test_the_manifest_lists_only_files_this_run_wrote` runs a five-page
document and then a two-page one into the same directory and asserts the
manifest names exactly two files.

**Not fixed, deliberately:** stale files still sit on disk. Deleting them
would mean a tool whose job is read-only extraction removing files it did not
create. The manifest no longer claims them, which is the correctness issue.

### F2 — HIGH — `dividend_yield` was never parsed from the EGX report

`ANNEX5_COLUMNS` keys `dividend_yield` on the fragment `"dy"`. `map_columns`
guards short fragments with `len(fragment) > 2`, so `"dy"` required an *exact*
header match — and the header cell is `"DY%"`. It never matched.

All 234 securities returned `dividend_yield: None`, indistinguishable from a
report that stated no yields. The module's own docstring warns against exactly
this class of error.

**Why nothing caught it.** The turnover reconciliation passed at 0.0000%,
because dividend yield is not part of turnover. A reconciliation covers what
it reconciles; it is not evidence that the parse is complete.

**Fix.** Header cells are stripped of trailing punctuation (`%.:`) before
matching. New `unmapped_columns()` reports declared fields the header did not
supply, so a header change surfaces as a named gap rather than a silent column
of `None`.

**Tests.** `test_every_declared_column_is_actually_mapped_from_the_real_header`
asserts `unmapped_columns() == []` against the verbatim 2026-08-24 header;
`test_the_dividend_yield_column_is_read` pins CIB's published dividend yield.

### F3 — MEDIUM — `Bar.source` accepted an empty string

`source` was made required with no default (ADR 0032) so that every
construction site must say where its data came from. `""` satisfied that
requirement while saying nothing, and produced this:

```
X.EGX has bars from 2 sources (, EODHD); pass source= to choose one.
```

**Fix.** `Bar.__post_init__` rejects blank and whitespace-only sources.

**Test.** `test_a_bar_may_not_claim_a_blank_source`.

### F4 — MEDIUM — experiment-log timestamps were naive

`core.runlog._new_run` used `datetime.utcnow()`, which returns a **naive**
datetime. `govdata` and `pdf_reader` produce timezone-aware ones. Comparing
them raises:

```
TypeError: can't compare offset-naive and offset-aware datetimes
```

`utcnow()` is also deprecated from Python 3.12, and `requires-python` is
`>=3.11`. CI pins 3.11, so this is latent there and live for anyone on a newer
interpreter.

**Fix.** `datetime.now(timezone.utc)`.

**Test.** `test_experiment_run_timestamps_are_timezone_aware`.

### F5 — MEDIUM — `rows_missing_fields` under-reported malformed rows

`IngestionReport.rows_missing_fields` returned `len(self.dropped_rows)`.
`dropped_rows` is capped at `_MAX_DROPPED_SAMPLES` (10) so a malformed payload
cannot put an unbounded blob in the immutable log. With 25 bad rows the ledger
recorded 25 and the property reported **10**.

**Fix, and a wrong first attempt worth recording.** The obvious fix — return
the ledger's `rows_rejected` — broke
`test_vendor_message_and_samples_reach_the_experiment_log`, correctly. A
vendor message carrying no prices *is* a ledger rejection but is *not* a
malformed row, and conflating them re-introduces the Phase 4a defect where
"your subscription does not cover this window" read as a parse failure. The
property now sums ledger rejections **excluding** the `vendor_message_only`
rule.

**Test.** The existing test previously asserted `== 10` with the comment "the
sample list is still capped" — it documented the bug. It now asserts the count
is 25 *and* that the retained sample is still 10.

---

## Recorded, not fixed

Each is real; none is worth the change today. Recorded so they are decisions
rather than oversights.

### R1 — LOW — a mistyped source name returns an empty list

`bars_asof(entity, asof, source="YAHOO")` on a store holding only `EODHD`
returns `[]`. A typo is indistinguishable from "no bars in that window".

**Why not fixed now.** ADR 0014 established that `asof` queries return empty
rather than raising, and that convention is load-bearing across the leakage
suite. Raising on an unknown `source` is a different axis — a caller error
rather than a temporal one — and is probably right, but it is a change to a
documented convention and deserves its own decision rather than a drive-by.

**If fixed:** raise when `source` is not in `sources_for(entity)` *and* the
entity has bars at all, so a genuinely empty store still returns `[]`.

### R2 — LOW — `pdf_reader` opens each PDF twice

`ingest()` opens it for metadata and page count; `read_pdf()` opens it again
to iterate pages. Harmless on a 57-page report, wasteful on a 500-page scan.

**Why not fixed now.** Threading one handle through would couple `ingest` to
the pipeline's lifetime and lose the property that `ingest()` is independently
callable and independently testable. The cost is one extra parse.

### R3 — LOW — `partial_document(path, reason)` ignores `reason`

The parameter exists for call-site readability and is discarded with
`del reason`. Mildly dishonest signature.

**If fixed:** drop the parameter, or record the reason on the returned record.
The second is better — the corrupt-document path currently carries its reason
only in the manifest's `fatal_error`.

### R4 — LOW — `ProvenanceRecord` is built by dict-splat with `type: ignore`

`govdata.collector._base` assembles a `dict` and calls
`ProvenanceRecord(**fields)  # type: ignore[arg-type]`. mypy cannot check the
field names, so a typo is a runtime `TypeError` rather than a build failure.
Verified it does fail loudly at runtime, and every field is exercised by
tests, so the exposure is small.

**If fixed:** construct the dataclass positionally in each helper, or use
`dataclasses.replace` from a template instance.

---

## Checked and found sound

Recorded so a future review need not redo them.

- **No `TODO`, `FIXME`, `XXX` or `HACK` anywhere** in `packages/`, `tools/`,
  `apps/`.
- **`-W error::DeprecationWarning` over the whole suite: clean** (528 passed).
- **No bare `except:`**; every broad `except Exception` is at a documented
  per-item boundary where one bad row, page or document must not end a run,
  and each records the failure.
- **Six `# type: ignore` comments total**, four in tests deliberately
  exercising type violations, one for `yfinance` (no stubs published), one at
  R4.
- **`govdata` archive is not vulnerable to F1's class of bug** — it is
  append-only and keyed by content hash and URL digest, so nothing is
  attributed by directory position.
- **`egx_daily` output files are named by trading date**, so parsing two
  reports into one directory cannot cross-contaminate.

## Coverage gaps

`core/runlog.py` and `pdf_reader/extract_text.py` have no dedicated test
module. Both are exercised indirectly — `runlog` through every adapter and the
event-study chokepoint tests, `extract_text` through the `read_pdf` pipeline
tests — so this is a structural note rather than untested code. `runlog` is
the chokepoint that guarantees every acquisition run is logged, and a
component that important arguably deserves its own file.

## Verification

```
528 passed in 121s
mypy --strict: Success: no issues found in 68 source files
licence gate: PASSED — every package resolves to an allowlisted licence
```
