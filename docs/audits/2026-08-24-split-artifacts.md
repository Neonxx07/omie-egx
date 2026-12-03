# Split-artifact audit — EGX universe

**Run date:** 2026-08-24  
**Scope:** every split event Yahoo reports for every EGX common stock in EODHD's
licensed `exchange-symbol-list/EGX`.  
**Sources:** Yahoo (`.CA`) adjusted closes and split calendar; EODHD `/api/splits`
as an independent corporate-action calendar; EODHD `/api/eod` for independent raw
prices where the tier covers them.  
**Detector:** `egxdata.boundary` (ADR 0032), 11 unit tests.

> **Nothing in this report has been corrected.** It classifies. Where a correction
> would need evidence this project does not have, the event is excluded instead —
> excluding a contaminated event is a valid outcome; guessing at it is not.

## 1. Totals

- Universe: **241** common stocks; **40** return no Yahoo price history.
- Split events audited: **604** across **155** tickers.
- EODHD split calendar available for every audited ticker (**0** missing).

| status | events | meaning |
|---|---|---|
| aligned | 442 | series smooth across the action; consistent with the reported date |
| uncancelled | 69 | action-sized move present, no adjustment switch-on locatable |
| ambiguous | 53 | ratio-sized moves not in the one-of-each pattern; no boundary claimed |
| not auditable | 24 | ratio too near 1, or too few surrounding sessions |
| misaligned | 16 | both traces present; boundary located |

**138 events across 74 tickers carry an artifact** (23% of all events; 24% of auditable ones).

## 2. Is the offset uniform across symbols?

**No — but it is sharply regime-dependent, and that is a stronger finding than
either "uniform" or "varies".**

First, a correction to ADR 0029. COMI's offset was recorded there as *nine
sessions*. 2025-12-08 to 2025-12-17 is nine **calendar days** but **seven trading
sessions**. The measured offset is −7, and that is the figure the distribution
below is built on.

### Before 2024 (n=28)

| offset (sessions) | events |
|---|---|
| -30 | 1 |
| -28 | 3 |
| -23 | 1 |
| -22 | 1 |
| -20 | 1 |
| -15 | 1 |
| -12 | 1 |
| -2 | 1 |
| +0 | 3 |
| +1 | 5 |
| +3 | 1 |
| +4 | 1 |
| +9 | 1 |
| +17 | 1 |
| +19 | 1 |
| +22 | 2 |
| +23 | 2 |
| +27 | 1 |

Scattered from −30 to +27, **including positive offsets**, and **no −7 at all**.
Positive offsets are hard to explain as adjustment behaviour at all: they would
mean the vendor's switch-on trails the action. A substantial share of these are
more likely ordinary volatility landing within tolerance of the ratio than a
vendor defect — which is what `ambiguous` exists to say.

### 2024 onward (n=57)

| offset (sessions) | events |
|---|---|
| -29 | 1 |
| -20 | 1 |
| -10 | 1 |
| -8 | 3 |
| -7 | 37 |
| -6 | 7 |
| -5 | 6 |
| -4 | 1 |

**Every offset is negative**, 53/57 fall in −8..−5, and
**−7 alone accounts for 37/57 = 65%**.

Those 37 events span **33 distinct tickers** and
**29 distinct action dates**, so they are independent events rather than one
vendor incident replicated across a symbol list.

**Conclusion.** The offset is not a single constant across the universe. From 2024
onward it is a systematic −7 sessions (±2), and before 2024 it does not appear at
all. Yahoo's adjustment behaviour appears to have changed around 2024. Anyone
tempted to apply a fixed −7 correction to the whole history would be applying a
post-2024 artifact to two decades of data where it is not present.

## 3. Does EODHD independently confirm the actions?

EODHD's `/api/splits` serves the **full** split history on the free tier — the
one-year limit applies to EOD prices only. So the corporate-action calendar can be
cross-checked for every event, even where prices cannot.

| EODHD confirmation | artifact events |
|---|---|
| date and ratio confirmed | 126 |
| no matching EODHD action | 6 |
| date matches, ratio differs | 3 |
| calendar unavailable | 3 |

So the **action** is almost always real and independently attested — the artifact
is in Yahoo's *price adjustment*, not in its calendar. The twelve unconfirmed
events are a separate problem: there, the two vendors disagree about what happened.

| ticker | action_date | yahoo ratio | EODHD |
|---|---|---|---|
| EGCH | 2017-12-14 | 1.0658 | no matching action |
| ELSH | 2025-07-02 | 1.5000 | no matching action |
| HDBK | 2006-07-27 | 1.4884 | 2006-07-27, ratio 2.4450 (+0d) |
| ICFC | 2024-08-14 | 3.0000 | no matching action |
| IFAP | 2023-09-21 | 1.1000 | no matching action |
| LUTS | 2026-07-27 | 1.2667 | no matching action |
| MBEG | 2024-05-30 | 1.7997 | no matching action |
| NINH | 2016-05-23 | 1.2000 | no matching action |
| OBRI | 2010-06-09 | 4.0000 | no matching action |
| OBRI | 2010-06-24 | 1.1667 | 2010-06-30, ratio 1.0964 (+6d) |
| ODIN | 2008-10-09 | 1.0530 | 2008-10-19, ratio 4.0000 (+10d) |
| RTVC | 2008-12-15 | 1.5932 | no matching action |

## 4. What can be reconstructed, and what must be excluded

Reconstruction needs independent **prices**, not merely an independent calendar. A
confirmed action tells us a split happened; it does not tell us what the unadjusted
series was. EODHD's raw prices reach back one rolling year
(**2025-08-24 → 2026-08-23**, 244 sessions), so only events with room on both
sides inside that window have independent price evidence for a *specific*
correction.

| classification | events | why |
|---|---|---|
| exclude — no independent prices | 65 | action confirmed, artifact real, but no second raw series covers the window. The artifact is established; no specific correction is. |
| exclude — no identified boundary | 47 | `ambiguous`: the moves do not identify where adjustment switches on. A tie-break here invents a boundary. |
| exclude — action unconfirmed | 12 | the two vendors disagree on whether or what. Nothing to reconstruct *to*. |
| **reconstructable** | **14** | action confirmed by date and ratio, boundary behaviour identified, and independent raw prices cover the window. |

### The reconstructable set

| ticker | action_date | ratio | status | offset |
|---|---|---|---|---|
| COMI | 2025-12-17 | 1.1000 | uncancelled | -7 |
| DEIN | 2026-07-08 | 1.1000 | uncancelled | -7 |
| DSCW | 2025-11-06 | 1.5000 | uncancelled | -7 |
| EASB | 2026-01-12 | 1.1111 | uncancelled | -5 |
| EHDR | 2025-10-30 | 0.2000 | uncancelled | -7 |
| HDBK | 2026-07-08 | 2.0000 | uncancelled | -7 |
| ICLE | 2026-03-04 | 2.6012 | uncancelled | -7 |
| INFI | 2026-02-18 | 1.4000 | uncancelled | -7 |
| JUFO | 2025-11-06 | 1.2500 | uncancelled | -7 |
| KZPC | 2026-06-25 | 1.2000 | uncancelled | -7 |
| MOIN | 2026-01-12 | 1.3000 | uncancelled | -5 |
| RMDA | 2025-12-03 | 1.3236 | uncancelled | -7 |
| RUBX | 2025-12-17 | 1.0684 | misaligned | -7 |
| SKPC | 2026-01-12 | 1.2500 | uncancelled | -5 |

**14 of 138 artifact events (10%) could be reconstructed with evidence in hand.**
They have not been. Identifying them is this report's deliverable; performing the
reconstruction is a change to stored prices and needs its own decision.

### The finding that matters most

Every reconstructable event falls inside EODHD's 244-session price window **by
construction** — that window is the only place independent raw prices exist. But
244 sessions is itself below the 250-session estimation minimum.

> The events we can repair lie entirely within a window too short to run an event
> study on. The events an event study would actually need — anything with 250
> sessions of history behind it — are precisely the ones we cannot repair.

Reconstruction is therefore not a route around the tier limit. It becomes useful
only *after* a longer EODHD history exists, at which point the same independent-price
test can be re-run over a much larger set. Until then the correct treatment of all
**138** artifact-bearing events in any event sample is **exclusion**.

## 5. Reproducing this

The detector and its tests are committed (`egxdata.boundary`,
`packages/egx/tests/test_split_boundary.py`). The universe sweep needs a live EODHD
key and ~5 minutes of Yahoo requests, so it is run on demand rather than in CI.

Yahoo's back-adjusted history is **not point-in-time stable** — ADR 0032 recorded the
same split's adjustment block moving between two runs. Every figure here is a
measurement of Yahoo as of the run date, not a durable property of the tickers. A
re-run producing different numbers is not evidence the detector changed.
