# 30. No EGX benchmark index — and no synthetic one yet

Date: 2026-08-17

> **Superseded in part by ADR 0033.** The conclusion that no usable EGX
> index series was obtainable was wrong: EODHD serves `EGX30.INDX` under a
> virtual index exchange, and `/api/search/EGX30` returns `[]`, so the symbol
> is served but undiscoverable through search. The `EGPT` disqualifications
> below and the survivorship analysis of constituent-built indices stand;
> the availability finding does not.

## Status

Accepted. The benchmark blocker stays **open**, deliberately.

## Context

The event study needs a market index: an abnormal return is a return beyond
what the market did. Without one, the engine built in Phase 4b cannot run on
EGX at all.

## What was tested

Every candidate symbol, live:

| Symbol | Result |
|---|---|
| `EGX30.CAI` | 0 rows |
| `^EGX30.CA` | 0 rows |
| `^CASE30` | 0 rows |
| `CASE30.CA` | 0 rows |
| `^EGX30` | 0 rows |
| `EGX30.CA` | 0 rows |
| `EGPT` | **3,558 rows, 2010-02-16 → 2024-04-04** |

**There is no working EGX index symbol on Yahoo.** Confirmed.

## EGPT is not a substitute, on four independent grounds

`EGPT` is the VanEck Egypt ETF, and each of these alone disqualifies it:

1. **Wrong calendar.** Weekdays present are Monday–Friday (US), against
   EGX's Sunday–Thursday. A market model pairs *contemporaneous* returns;
   with only three overlapping weekdays and different holidays, the pairing
   is broken at source.
2. **Wrong currency.** Priced in USD. Over a sample containing the 2016
   float and the 2022–2024 devaluations, a USD-denominated series measures
   the exchange rate more than the market — and `docs/BRIEF.md` §5 is
   explicit that nominal EGP figures are not comparable across those
   boundaries.
3. **Terminated.** Last observation 2024-04-04. No recent coverage at all.
4. **Different constituents.** It tracks a foreign-investor-accessible
   index, not EGX30.

## Whether a synthetic index could be built

Before constructing one, two prerequisites had to be checked. Both fail.

### Historical universe membership: not available

The only symbol list available is the `borsa` dictionary (MIT, 219 symbols
parsed). Its own source comment reads: *"Active EGX equities … fetched on
2026-05-24."* **Active** — today's survivors, by construction.

A sample of 25 was tested: **25/25 returned data**, median start 2003-09-04,
22 of 25 with history before 2015. Deep history, and every one a survivor.

That is exactly the shape of survivorship bias: the list cannot contain a
company delisted in 2019, so a "2018 universe" built from it silently omits
every name that left. The omission is unmeasurable from this source —
**the missing set is unknown**, and no available source enumerates
historically-listed-but-since-delisted EGX names.

For scale rather than precision: `docs/BRIEF.md` §1 records EGX listings
falling 595 → 435 in a single enforcement cycle, against 219 names on
today's list. The delisting rate is material, not marginal.

### Historical market capitalisation: partial at best

- `info["marketCap"]` is a **current** figure with no history.
- `get_shares_full()` returned 279 observations starting **2020-08-28** —
  roughly six years, and only for surviving names.

So cap-weighting cannot reach back beyond ~2020, and even there only for
survivors.

## Decision

**Do not construct a synthetic index in this phase. The benchmark blocker
stays open.**

An equal-weighted index over today's 219 names is buildable in an afternoon.
It would also be survivorship-biased by construction, by an amount nobody
can quantify, and it would be used as the benchmark against which *every*
abnormal return on this exchange is measured. A benchmark that quietly
overstates market returns pushes every alpha down and every abnormal return
around every event in the same direction — a systematic error, not noise.

The specific harm is not that beta would be slightly wrong. It is that
`docs/BRIEF.md` §1 puts survivorship bias at the centre of this project's
correctness story ("EGX listings dropped 595 → 435 … survivorship bias here
is not hypothetical"), and the fix — the point-in-time universe table with
`delisted_at` and `delisting_return` — already exists in the store. Feeding
that machinery a survivor-only index would defeat it from the other end.

**If a synthetic index is built later, it must be:**

- labelled a survivor-weighted proxy, never "the EGX market";
- accompanied by a stated, quantified bound on the missing universe — which
  requires a source for historical listings that does not currently exist;
- equal-weighted, not cap-weighted, unless shares-outstanding history
  extends across the sample (it does not, pre-2020);
- reported with the constituent count per date, so a reader sees the
  universe growing toward the present.

## What would actually unblock it

1. **A historical EGX listing record** — dates listed and delisted, from EGX
   or FRA. This is the binding one, and it is the same institution whose
   terms already prohibit scraping (`egx.md`).
2. **An index vendor** — EODHD or Twelve Data may carry EGX30 on a paid
   tier; not tested, since it is an owner purchasing decision.
3. **Historical shares outstanding**, if cap-weighting is ever wanted.

## Consequence

The real-data event study remains blocked, which is the correct outcome
given the instruction not to start it until the benchmark decision passes.
It has now passed — as a decision *not* to proceed, with reasons — rather
than remaining unexamined.
