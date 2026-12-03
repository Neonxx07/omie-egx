# 36. Both numeraires, and real data reaching the page

## Status

*Dates amended by [ADR 0047](0047-yahoo-fx-bars-describe-the-previous-egyptian-day.md): the dates in the table below are Yahoo's bar labels; each devaluation happened on the Egyptian session one day earlier.*

Accepted. Closes the two gaps identified on 2026-08-28.

## Context

`docs/BRIEF.md` §1 states the requirement twice — *"Returns carry their
numeraire. EGP and USD, always both, never implicit"* and *"Model in real
terms or USD, never nominal EGP"* — and nothing satisfied it. Every EGX
return the system could compute was nominal EGP.

That is not a rounding concern. Measured from the series now loaded (the
vendor's rates are not reproduced here; the size of each one-day move in EGP
per USD is described instead):

| date | one-day move in EGP per USD |
|---|---|
| 2016-11-03 → 11-04 | **double-digit — one of the two largest** |
| 2022-03-21 → 03-22 | double-digit |
| 2022-10-27 → 10-28 | double-digit |
| 2023-01-11 → 01-12 | single-digit |
| 2024-03-06 → 03-07 | **double-digit — one of the two largest** |

**SYNTHETIC** illustration: if the rate rises 50% overnight, a +20% EGP gain
is 1.20 ÷ 1.50 − 1 = **−20% in USD**. Reporting only the first is not
imprecision; it is the wrong sign.

Separately, the store held 243 real `EGX30.INDX` sessions and 242 real COMI
sessions while the UI rendered fixtures — and the fixture label asserted *"No
real EGX data is used anywhere in this project"*, which had stopped being
true.

## Decisions

### The rate is a `MacroObservation`, from two vendors

Not a `Bar`: it is a reference series, and modelling it as a bar would invent
open, high, low and volume to hold one number.

Yahoo is the **primary** and EODHD the check — the reverse of the arrangement
for prices, and purely on coverage:

| vendor | observations | range |
|---|---|---|
| Yahoo | **2,602** | 2016-08-29 → 2026-08-28 |
| EODHD (free tier) | 366 | 2025-08-28 → 2026-08-28 |

Yahoo spans every currency break in `core.seeds`; EODHD's rolling year spans
none. Over the 260 sessions they share, the median relative gap is **0.000%**
and the maximum **0.083%**, with no disagreement beyond tolerance.

`USDEGP=X` is used, not `EGPUSD=X`. The inversion would be silent — both
orientations are plausible positive numbers — and every USD figure would be
wrong by a factor equal to the square of the rate, with nothing looking
odd.

### No forward-fill, stated as a missing accessor

`FxSeries` offers `on(day)` and nothing else. There is deliberately no
"nearest" or "last known" accessor, because every such convenience is a
forward-fill under another name, and the days without a rate are
disproportionately the days around a disruption. A date with no rate yields
`Unavailable` with a reason, never a neighbour's rate.

### The rate series cross-checks the structural-break table

`validate_against_breaks` compares two independently produced things:
`core.seeds`, typed in from the historical record, and a vendor's daily rates.

**All five currency breaks are confirmed, every one at T+1.** That lag is not
noise — it is the announcement/price distinction ADR 0013 exists for. The
central bank announces; the rate moves at the next session.

One move is *not* in the break table: **2023-01-05**, a single-digit but
unusually large one-day depreciation. Recorded here as
a finding, not silently added — whether it belongs is a judgement about the
historical record, not about the data.

### Real data reaches the page, with the licence attached

`build_asset_view(symbol, store=...)` takes an optional store of real data;
`open_store()` reads `OMIE_STORE`. Absent that, the page shows fixtures and
says so, exactly as before.

When real data *is* shown, the page carries `LICENSED_SOURCE_COMI`, which
states EODHD's prohibition by name: *"selling, reselling, retransmitting,
redistributing, **displaying**, or granting access"*. A page in this state
must not be deployed publicly (ADR 0026, `GOVERNANCE.md` §5), and the
one-month deletion obligation on subscription lapse is stated with it.

The fixture label's claim that no real EGX data exists anywhere was removed. A
test now pins its absence.

## Consequences

- The COMI page shows, from real data, the window's return in EGP, the same
  return in USD, and the part of the difference that is the currency, over
  2025-08-28 → 2026-08-26. (The figures themselves are derived from licensed
  vendor prices and are not reproduced in this repository.)
- A single-session window reports **no** return in either numeraire. It is
  arithmetically 0% and means nothing; showing it would put a number on the
  page that looks like a finding.
- A missing rate produces no USD figure and a stated reason, never an
  approximation.
- Two bugs were found by their own tests while building this: `FxSeries`
  collapsed vintages at construction, so `asof` could not recover an earlier
  print; and the degenerate single-session return above.
- The event-study gates are unchanged and remain shut.
