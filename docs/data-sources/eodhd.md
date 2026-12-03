# EODHD (eodhd.com) — EGX price data

**Used for:** EGX end-of-day equity prices — `docs/BRIEF.md` §3, Phase 4a.

**Status: in use, under the repository owner's own subscription.** This is
the licensed alternative to scraping `egx.com.eg`, which its terms prohibit
([`egx.md`](egx.md)).

---

## 1. What the terms permit and forbid

Read from `eodhd.com/financial-apis/terms-conditions` on 2026-08-16. The
clauses that matter for this project:

**Permitted.** Non-Professional Users are *"permitted to store, manipulate,
and analyze the data for private, non-commercial purposes."*

This is the important one: **local storage and analysis are explicitly
allowed**, which is exactly the model this project already follows — users
supply their own credentials and run acquisition locally
(`GOVERNANCE.md` §4.1).

**Prohibited.** The same clause forbids:

> "Selling, reselling, retransmitting, redistributing, **displaying**, or
> granting access to the Information or Services, whether in its original or
> repackaged form."

and separately, sharing account access.

**Storage is subscription-bound:**

> "EOD Historical Data Information may be stored on the subscriber's
> premises during the active subscription period. Upon termination or
> expiration of the subscription, the subscriber is required to delete all
> copies of the data in their possession within one (1) month."

**Professional Users** — which includes any use as part of a business
activity — *"may request prior written approval"* to redistribute in
repackaged form. EODHD directs uncertain cases to
`support@eodhistoricaldata.com`.

## 2. What this project may and may not publish

| Action | Allowed? |
|---|---|
| Fetch EGX prices with the owner's key, store locally | **Yes** |
| Analyse, model, compute returns locally | **Yes** |
| Commit prices to this repository | **No** — redistribution |
| Publish a derived price dataset | **No** — "repackaged form" |
| **Publicly display** prices or charts built from them | **No** — "displaying" is named explicitly |
| Publish aggregate research statistics (a CAAR curve, a divergence score) | **Probably** — see below |

### The boundary that is not settled

`docs/BRIEF.md` §3 asserts that derived research statistics are original
analysis and therefore publishable. EODHD's terms prohibit redistributing
"the Information ... in its original or **repackaged** form", and do not
define where repackaging ends and original analysis begins.

A cumulative abnormal return curve computed across many securities is not
plausibly "the Information" — it is a statistic about it, and cannot be
inverted back into the price series. An adjusted or rebased price series
plainly *is* the Information repackaged.

**Operative rule adopted here, deliberately conservative:** anything
resembling a price series — raw, adjusted, rebased, resampled, or per-
security — is treated as prohibited. Aggregate statistics over many
securities are treated as original analysis. **Before any public display of
either**, written confirmation from EODHD should be obtained, because
"displaying" is prohibited by name and a public research page is a display.

This is not a lawyer's opinion. It is an engineering rule chosen to stay
well inside an undefined boundary, and it is an owner decision to seek
clarification (`GOVERNANCE.md` §1).

### Consequences already in force

- The Phase 5 research page runs on **synthetic fixtures**, not EODHD data,
  and says so on the page. Pointing it at real EODHD data would make any
  public deployment a "display".
- The one-month deletion requirement means a local store built from EODHD
  data must be **deletable on subscription lapse**. Nothing enforces this
  today; it is a documented obligation on the operator, and a candidate for
  a `purge` command if real ingestion becomes routine.

## 3. Credentials

Resolved by `core.credentials.resolve_secret`, in order:

1. **OS keyring** (`keyring`) — macOS Keychain, Windows Credential Manager,
   Secret Service on Linux. Preferred: the OS holds the secret at rest and
   unlocks it with the user's login.
2. **`EODHD_API_KEY`** environment variable — for CI and containers.
3. **Interactive prompt** — hidden input via `getpass`, offering to store the
   key in the keyring so it is asked for once.

There is **no default and no hardcoded fallback**; a missing credential
raises with instructions rather than degrading into a confusing 401.

To store the key once:

```bash
python -c "import keyring; keyring.set_password('omie', 'EODHD_API_KEY', '<your key>')"
```

### Do not add an encrypted `.env`

Encrypting a local `.env` requires the decryption secret to sit on the same
machine as the ciphertext — anyone who can read one can read the other. That
is ceremony, not protection. The OS keyring is the mechanism that provides
real at-rest security, backed by the user's login and, on macOS and Windows,
hardware-backed storage. `.env` is gitignored as a backstop against
accidents, not endorsed as a store.

### Leak prevention

The key is wrapped in `core.credentials.Secret`, whose `repr`, `str` and
`format` are redacted, so a stray log line or debugger print cannot expose
it. EODHD takes the token as a **query parameter**, so it appears in
`response.url` and therefore in `raise_for_status` messages — every
exception raised by the adapter is scrubbed through `redact`, and is raised
*outside* the `except` block so that `__context__` does not retain the
original unredacted exception. The key never enters the `parameters` written
to the immutable experiment log. All of this is asserted by tests.

## 4. What the adapter stores, and what it cannot know

`egxdata.adapters.eodhd.EodhdAdapter` writes `Bar` rows for `venue="EGX"`,
currency EGP.

- **Raw `close`, not `adjusted_close`.** `docs/BRIEF.md` §3 requires
  corporate actions from **MCDR** for a correct adjusted series and warns
  that without it "every event study built on it is invalid". EODHD supplies
  an `adjusted_close` computed by its own undisclosed methodology; adopting
  it would silently substitute a vendor's adjustment for the one the brief
  requires. **An adjusted EGX series is therefore not yet available** — a
  gap that must be closed before Phase 4b's event study is trusted.
- **`knowledge_date` = the bar's own `effective_date`.** An end-of-day print
  is knowable at that day's close. This is an *assumption about the vendor*,
  not something EODHD asserts: it publishes no vintage metadata, so a later
  correction to a historical bar would overwrite silently rather than
  arriving as a new vintage. This is the same limitation
  `docs/design/v2-scope.md` §2 identifies for PDF sources — the bitemporal
  guarantee is only as good as the source's own versioning.
- **`halt_flag` is inferred, `limit_hit` is unknown.** EOD data carries
  neither. `halt_flag` is set from zero volume — the observable signature of
  a day on which nothing traded. `limit_hit` **cannot be determined from EOD
  data at all**, because the payload contains no price band; it is set
  `False`, and **`False` here means UNKNOWN, not known-false**.

  This is a genuine correctness gap, not a cosmetic one. `docs/BRIEF.md` §1
  calls limit-locked days "the most commonly missed EGX-specific correctness
  failure", and an event study that treats these bars as ordinary returns
  will make exactly that mistake. Closing it requires either a source that
  reports limit hits, or making the field tri-state so "unknown" is
  representable — a schema change deliberately not made during Phase 4a.

- **Malformed rows are dropped and counted**, never coerced to zero. A
  fabricated `0.0` close would enter the store as a real price.

- **Non-trading-day validation.** EGX trades Sunday–Thursday
  (`egxdata.calendar`). Bars dated Friday or Saturday are recorded as
  findings in the run log rather than silently ingested — with only one
  source, this is one of the few automated correctness checks available.

## 4a. Verified against a real pull (2026-08-16)

242 daily bars for `COMI.EGX` over a rolling 12 months
(2025-08-17 → 2026-08-13). What the real data confirmed, and what it broke:

| Assumption | Real data |
|---|---|
| EGX trades Sunday–Thursday | **Confirmed.** 242/242 bars on Sun–Thu; zero Friday or Saturday rows |
| Weekend gap is 3 days | **Confirmed.** 40 three-day gaps, 189 one-day |
| Holidays are not modelled | **Confirmed as a real gap.** 18 Sun–Thu dates had no bar — Gregorian and Hijri holidays. Three gaps ran 5–7 days |
| `halt_flag` from zero volume | **Untested.** COMI is liquid: every session in the window had non-zero volume. Zero zero-volume days, so the inference never fired. It remains unvalidated for thin names |
| `limit_hit` | Still uniformly `False` = UNKNOWN |
| Malformed rows | **Zero** dropped, zero vendor messages, inside the entitled window |

The calendar assumption held exactly. The holiday caveat in
`egxdata.calendar` — that `is_trading_day` is necessary but not sufficient —
is now quantified: roughly 7% of trading weekdays in the year were closures.

### The finding that matters: an unadjusted corporate action

`close` and `adjusted_close` diverge on 86 of 242 rows, by a constant factor
of exactly **1.1**, ending on **2025-12-17**. That is a 10% bonus issue or
stock dividend, back-adjusted by the vendor.

Its effect on the stored raw series, 2025-12-16 → 2025-12-17 (the real
closes are not reproduced here — they are vendor data kept privately under
`egx_data/evidence/`):

| | 2025-12-16 → 2025-12-17 |
|---|---|
| Raw `close` (what this adapter stores) | a spurious **double-digit** one-day fall |
| `adjusted_close` | an ordinary small one-day move |

The same arithmetic with **SYNTHETIC** closes: a raw 110.00 → 97.00 is
−11.82%; the vendor's adjusted 100.00 (110.00 ÷ 1.1) → 97.00 is −3.00%.

**The stored series therefore contains a double-digit one-day "return" that
never happened.** Most of it is the corporate action.

This is exactly the failure `docs/BRIEF.md` §3 predicts: "without it [MCDR]
the adjusted price series is wrong and every event study built on it is
invalid." It is no longer a hypothetical — it is present in a single
12-month window of the most liquid stock on the exchange.

**Both available series are currently unusable for returns:**

- **Raw `close`** contains unadjusted corporate actions, as demonstrated.
- **`adjusted_close`** is adjusted by EODHD's undisclosed methodology.
  It is probably right here — 1.1 is a clean, plausible factor — but it
  cannot be *verified* without the MCDR corporate-action record the brief
  requires, and adopting it silently substitutes a vendor's judgement for a
  documented source.

Storing the raw close remains the correct choice: it is what actually
traded, it is what the brief mandates, and the alternative would hide the
problem rather than expose it. But **Phase 4b cannot compute returns from
this data until MCDR corporate actions exist.** That is now a hard
prerequisite, not a nice-to-have.

## 5. Known gap: reconciliation is single-source

`docs/BRIEF.md` §4 requires ingesting from **two independent sources and
reconciling, logging every discrepancy**, and calls this "the only automated
error detector available for a market with no authoritative free API".

**Only EODHD is subscribed, so this requirement is unmet.** It is recorded
here rather than dropped. Every ingestion run writes
`"reconciliation": "single-source; no cross-vendor check performed"` into
the experiment log, so no run can later be mistaken for a reconciled one.

**Intended second source: Twelve Data** — free tier, MIC **`XCAI`**, EGX
coverage confirmed reachable during the Phase 4a investigation. Adding it
would enable the cross-check the brief requires. Not done in Phase 4a.

Two smaller gaps in the same area:

- **Ingestion is not idempotent.** Re-running the adapter for a range
  already fetched appends duplicate rows (the store is append-only by
  design). Point-in-time visibility is unaffected — a test asserts this —
  but duplicates would distort any count-based statistic. A dedupe or
  upsert-by-`(entity, effective_date, source)` policy is needed before
  routine re-runs.
- **No `source` field on `Bar`.** With one vendor this is not yet felt, but
  reconciliation requires knowing which vendor a row came from. That is a
  schema decision for whenever the second source is added.

## 6. Subscription tier: the free tier cannot support an event study

**Verified constraint.** The current subscription is the free tier, which
serves a **rolling one-year window**. Requests outside it return, in place
of prices:

```json
[{"warning": "Data is limited by one year as you have free subscription"}]
```

The adapter now surfaces that verbatim as a `vendor_messages` entry rather
than counting it as a malformed row (§4 of ADR 0026's follow-up; it
previously appeared only as `rows_missing_fields: 1`, with the explanation
discarded). Registration also grants 20 API calls per day.

### Why one year is not merely "limited" but structurally insufficient

`docs/BRIEF.md` §4 specifies an estimation window of **t−250 to t−31**
trading days and an event window of **t−10 to t+30**. So a *single* event
requires at least **250 trading days before it** and 30 after.

A rolling year of EGX data yields **242 trading days** — measured, not
estimated, from the pull above.

> **242 < 250.** The free tier cannot support even one event study, by
> construction, regardless of which event is chosen.

And a usable study needs many events, not one. Pooling across the taxonomy
in `docs/BRIEF.md` §4 over a meaningful history implies **years** of daily
data per name, across many names.

### What would be needed

1. **A paid EODHD plan with multi-year daily history.** The depth attached
   to each plan is **not asserted here** — the pricing page does not state
   it unambiguously, and this project does not design around unverified
   claims. Confirm the exact history depth with EODHD (`support@
   eodhistoricaldata.com`) before subscribing, and record the answer here.
   The requirement to quote them is: **≥ 250 + 31 + 30 trading days around
   every event**, and multi-year coverage for a usable event count.
2. **MCDR corporate actions**, independently — see §4a. Extra price history
   does not fix the adjustment problem; it enlarges it, because a longer
   window contains more unadjusted corporate actions.
3. **Or the permission route**: written permission from EGX via
   `info@egx.com.eg` (`egx.md` §4), which is a separate negotiation and does
   not follow from any EODHD plan.

Items 1 and 2 are both required before Phase 4b's event study can produce a
trustworthy number. Item 1 alone is not sufficient.

## 7. The benchmark: `EGX30.INDX` (2026-08-22)

ADR 0030 concluded that no usable EGX index series was obtainable. **That
conclusion was wrong**, and the reason it survived is worth recording.

EODHD files indices under a **virtual exchange**, not under the exchange
whose market they measure. Verified directly:

| symbol | result |
|---|---|
| `EGX30.INDX` | **243 rows, 2025-08-24 → 2026-08-20** |
| `EGX70.INDX` | 244 rows |
| `EGX100.INDX` | 244 rows |
| `CASE30.INDX` | HTTP 404 |
| `EGX30.EGX` | HTTP 404 |

The symbol is **undiscoverable through the vendor's own search**:
`/api/search/EGX30` returns `[]`. So the endpoint serves a symbol the search
denies exists, which is why every earlier attempt — all of which went through
search or guessed the `.EGX` suffix — concluded there was nothing there.

### What this does and does not unblock

The benchmark symbol is resolved and ingested. The event study is still
blocked, on length rather than existence:

> **243 < 250.** The estimation window needs 250 trading days before each
> event. The free tier serves 243 sessions of index history. A paid tier is
> the remaining gap and **is not worked around.**

### Index rows are not equity rows

Two differences, both recorded in the adapter rather than smoothed over:

- `volume` carries aggregate constituent turnover, not the index's own — an
  index does not trade. It is populated on all 243 sessions, so the
  `halt_flag`-from-zero-volume inference never fires. If it ever did it would
  be wrong, and because the benchmark defines the trading grid, a spurious
  halt would silently shrink the grid for *every* security.
- `close` is an index **level in points**, not a price in EGP. It is stored
  with `Currency.EGP` because `Bar` requires a currency, which overstates
  what the number is. Harmless while the benchmark is only used for returns —
  a ratio of two levels is dimensionless — and wrong the moment anything sums
  or converts it.

### Validation anchors

The series is not trusted on arrival. Two independently published EGX 30
year-end closes are used as external anchors in
`packages/egx/src/egxdata/benchmark.py`: the **2016** and **2023** year-end
closes. (The published index levels are not reproduced in this document.)

Both lie outside the 2025-08-24 → 2026-08-20 window, so the check **cannot
run today and is reported `PENDING`, not `PASSED`.** An unrunnable check
reported as a passing one is worse than no check, because it launders an
assumption into an assurance. `BenchmarkValidation.is_validated` returns
`False` when every anchor is pending, for exactly that reason.

Nothing needs editing when the history extends: `validate_benchmark` decides
per anchor whether the data covers it, so the day a paid tier backfills 2016
the comparison starts running on its own.

## 8. Correction: the adapter was dropping a session (2026-08-22)

The "242 trading days" recorded throughout §4a, §6 and ADR 0027 was **one
session short, and the missing session was ours, not the vendor's.**

EODHD does not send its free-tier warning as a standalone object. It attaches
it to the **last price row**, OHLCV and all:

```json
{"date": "2026-08-20", "open": 1000.0, "high": 1010.0,
 "low": 995.0, "close": 1005.0, "volume": 1000000,
 "warning": "Data is limited by one year as you have free subscription"}
```

(Shape only: the OHLCV values are **SYNTHETIC**; the date and the `warning`
text are as received.)

The adapter checked for message keys *first* and skipped any row that had
one, so it discarded a complete session on every pull that hit the tier
limit — which is every pull. The lost row was always the most recent one,
which is the one an event study is most likely to need.

Fixed: a vendor message is still recorded, and the row is still parsed if it
carries price fields. Pinned by
`test_a_warning_attached_to_a_price_row_does_not_discard_the_price`.

After the fix, over 2025-08-24 → 2026-08-20: `EGX30.INDX` yields **243**
sessions and `COMI.EGX` **242** (the index is computed on one session COMI
did not trade). The `242 < 250` conclusion is unchanged — the shortfall was
never in doubt, only its exact size.

## Held stocks EGX's archive refuses (2026-10-27)

On 2026-10-26 and 2026-10-27 EGX's firewall answered `price-volume-points`
with "Request Rejected" (a block; ADR 0046 ends collection on it). For the
stocks the owner holds and OMIE has no EGX history for, `tools/omie_history.py`
fetches about one year of raw daily closes from this subscription (one call
per stock, free tier) into `egx_data/external/eodhd_bars/` (private).
`trader.data` splices them to the daily EGX captures with the usual 1% check
and cuts each series after any one-day move beyond 25% — outside EGX's price
limits, so an unadjusted corporate action. EGX history, when it arrives, takes
precedence. The Eye runs the fill every evening; it needs the key in the
macOS Keychain to do so unattended.
