# External research audit, August 2026 — assessment and disposition

**Status:** design record. Nothing here is implemented, and no decision this
project has already made is changed by it.

## Provenance, stated plainly

The audit's own text was **not supplied to this repository**. What follows
responds to the section summaries given in the commissioning instruction —
§1.1A (a value-weighted internal benchmark), §4 ("a market proxy, not an
index"), and an enumerated list of proposals.

That matters in one direction and not the other. Where this document says an
item is *already resolved* or *arithmetically impossible*, those are claims
about **this** repository and are checkable here. Where it characterises what
the audit argues, it is working from a second-hand summary, and a reader
holding the original should check the characterisation before relying on it.
No passage of the audit is quoted, because none was available to quote.

The audit is treated as a serious external contribution and assessed on the
merits. Several of its proposals are genuinely new and are recorded as future
work in §3. Two of its headline arguments do not survive contact with
measurements already recorded here, and §1 and §2 say so.

---

## 1. Verdict on §1.1A — the value-weighted internal benchmark

**Position: §1.1A restates the blocker rather than solving it, and adds a
second, shallower one. It should not be adopted, and the benchmark decision
does not change.**

The audit calls this its headline finding. The reasoning below is why it is
not one.

### Weighting is orthogonal to the reason the synthetic index was rejected

ADR 0030 rejected a constituent-built index because the only available symbol
list is the `borsa` dictionary: **219 symbols**, whose own source comment
reads *"Active EGX equities … fetched on 2026-05-24."* Active — today's
survivors, by construction. A sample of 25 returned data with median start
2003-09-04, 22 of 25 with history before 2015: deep history, and every one a
survivor.

The defect there is a property of the **membership set**, not of the
weighting scheme applied to it. An index built from survivors omits the
companies that failed whichever way you weight the ones that remain.
Value-weighting changes the coefficients on the wrong set of names.

So §1.1A is answering a question ADR 0030 did not ask. ADR 0030 already noted
that any internal index would be "equal-weighted, not cap-weighted, unless
shares-outstanding history" existed — the weighting was a known open detail,
recorded at the time, subordinate to a blocker that made the whole
construction unusable.

### It makes the data requirement strictly worse

Cap-weighting requires historical shares outstanding. ADR 0030 measured what
is available: `get_shares_full()` returned **279 observations starting
2020-08-28**.

| requirement | earliest available |
|---|---|
| prices (survivors) | ~2003 |
| membership, point-in-time | **none at any date** |
| shares outstanding | **2020-08-28** |
| free float | not established |

A value-weighted internal benchmark is therefore constructible only from
2020-08-28, against price history reaching 2003. §1.1A narrows the feasible
window by roughly seventeen years and does not repair the defect that made
the window unusable in the first place. A float-adjusted index — which is
what the real EGX 30 is — needs free-float history as well, which has not been
located at all.

### A third objection the audit does not appear to consider

An internally constructed benchmark contains the securities being studied.
Abnormal return is defined as the residual against the benchmark, so if the
security under study is a constituent, its own event-window move enters the
thing it is measured against. The estimated β is pulled toward 1 and the
measured abnormal return is attenuated toward 0.

This is tolerable for a broad index where any one name's weight is small. It
is not tolerable for a narrow, cap-weighted index of Egyptian large caps,
because **cap-weighting concentrates weight in exactly the names most worth
studying.** COMI is the obvious case: the most liquid name on the exchange,
the natural first subject of any event study here, and under cap-weighting the
heaviest constituent of the benchmark it would be measured against.

This objection applies with reduced force to the real EGX 30 — which is also
why using the published index is preferable to building one, quite apart from
survivorship.

### What would actually change this verdict

Not a weighting scheme. A **point-in-time membership series**: a record of
which companies were listed on each date, including those that left. §3.1
assesses the only proposed route to one. Until such a series exists, the
weighting question is not live.

---

## 2. §4 — "a market proxy, not an index" does not remove the calendar dependency

Recorded as a note rather than a verdict, because the argument may have merits
this summary cannot assess. One specific claim, however, is checkable here and
does not hold.

The engine's trading-day grid is **derived from the benchmark's own bars**.
`eventstudy.returns.trading_grid` takes the set of dates on which the
benchmark produced a tradeable bar, excluding censored ones:

> *"The market's trading days, ascending, taken from the benchmark. Censored
> benchmark bars are excluded: if the index itself is halted or limit-locked,
> that session cannot serve as a reference point."*

Whatever instrument is designated the benchmark therefore also defines the
calendar. Substituting a proxy for an index relocates the dependency; it does
not remove it. This is the same finding ADR 0031 recorded against the
mean-adjusted specification — that it "removes the index dependency without
removing the calendar dependency" — arriving by a different route.

The substitution is in one respect worse than the index it replaces. A proxy
narrower than the market has *its own* non-trading days, and every session the
proxy misses is deleted from every security's grid. A thinly traded proxy
would silently shorten estimation windows across the entire sample. The
index's calendar is the market's; a proxy's calendar is the proxy's.

There is no independent calendar to fall back on. The 2026-08-25 ecosystem
survey verified that `exchange_calendars` ships 102 calendars and **XCAI is
not among them**, so a benchmark-independent EGX session list would have to be
constructed from an authoritative holiday source that has not been located.

Deriving the grid from observed bars remains the right default — it correctly
handled the 18 holidays a real pull revealed. The point is only that no
benchmark substitution escapes the dependency, so "we do not need a real
index" cannot be argued on those grounds.

---

## 3. Genuinely new items, recorded as future work

Each carries prerequisites. None is scheduled ahead of existing work (§5).

### 3.1 Wayback Machine archival of EGX pages — feasibility assessed, not implemented

The only route to a point-in-time universe anyone has proposed. Snapshot
availability was probed read-only through the Internet Archive CDX API on
2026-08-25 (no retrieval of page content, no code added to this repository).

| target | sampled snapshots | year coverage |
|---|---|---|
| `egx.com.eg/*` | 400 (sample cap) | 2011–2026, every year present |
| **`egx.com.eg/english/listedStocks*`** | **82** | 2011–2017 present; **2018 absent, 2019: 1, 2020 absent, 2021: 1, 2022: 3, 2023 absent, 2024: 2, 2025: 3** |
| `egx.com.eg/*statistic*` | **0** | none |
| `mcsd.com.eg/*` (MCDR) | 400 (sample cap) | 2001–2026, every year present |

**Assessment: a partial mitigation, not a solution, and blocked on a licensing
question.**

Three findings, in descending order of importance.

1. **The listed-companies page is the one that matters and it is the one that
   is thin.** Roughly annual cadence at best, with entire years missing
   (2018, 2020, 2023) precisely in the recent period. A point-in-time universe
   must answer "who was listed on date *d*" for arbitrary *d*. Annual
   snapshots with multi-year holes give a coarse series in which any company
   that listed and delisted between two snapshots is invisible. This would
   *reduce* ADR 0030's unknown missing set; it would not close it, and the
   residual would itself be unquantified — the failure mode ADR 0030 objected
   to in the first place.
2. **The statistics pages are not archived at all** (zero snapshots on the
   pattern probed). The proposal's free-float component has no evident source.
3. **MCDR's site is archived deeply — 2001 onward, every year.** This is an
   incidental finding and possibly the more valuable one, given that corporate
   actions are a live blocker (§3.2, §3.3) and MCDR is the authoritative
   source the brief names. It has not been assessed for whether the archived
   pages actually carry action data.

**The licensing question must be answered before any retrieval.** ADR 0026
recorded that EGX's terms forbid storing its content in an electronic
retrieval system, creating derivative works, and distributing — the last
"whether for commercial or monetary gain or otherwise". Fetching from
`web.archive.org` does not touch EGX's servers, so the anti-scraping and
access arguments do not apply. But those clauses attach to the **content**,
not to the server it came from, and building a database from archived copies
is squarely "storing in an electronic retrieval system". Whether the Internet
Archive's own status changes that is a question this project cannot answer
from its own reasoning.

Per the standing instruction that an unclear legal position is a **stop and
ask**, and not a workaround: this is where that applies. The feasibility work
above is deliberately the maximum that can be done without retrieving content.

**Prerequisites:** (a) a resolved licensing position, in writing; (b) a
bounded study of whether archived `listedStocks` pages actually render their
full paginated content — ASP.NET postback and AJAX-loaded tables are commonly
captured as page one only; (c) a decision on whether an annual-resolution,
hole-ridden membership series is worth having at all given (1).

### 3.2 Bonus issues and splits as distinct action types

**Accepted as a real defect. We currently conflate them.**
`CorporateActionType` has `STOCK_SPLIT`, `REVERSE_SPLIT` and
`CAPITAL_INCREASE`, and no bonus-issue member.

This is not hypothetical. The spurious double-digit one-day fall recorded in ADR 0029 and
surfaced on the COMI page comes from a **10% bonus issue** on 2025-12-17 that
this system carries as a stock split, because that is what both vendors call
it.

The two are economically different. A split subdivides existing shares and
changes nothing on the balance sheet. A bonus issue capitalises reserves into
share capital — a real accounting event, carrying information about reserve
position, with its own entitlement and record dates and its own treatment of
fractional entitlements. For *price adjustment* the ratio arithmetic happens
to coincide, which is why the conflation is survivable today. For *event
study* purposes it is not: "how does the EGX react to a bonus issue" is a
legitimate and probably central research question here, and it cannot be
asked while bonus issues are indistinguishable from splits in the schema.

**Prerequisites:** an action source that distinguishes them. Yahoo and EODHD
both report bonus issues as splits, so this is blocked on MCDR (or another
authoritative Egyptian source), not on schema work. Adding the enum member
without a source that populates it correctly would produce a field that is
always `STOCK_SPLIT` and imply a distinction the data does not carry.

### 3.3 Rights issues and ex-rights adjustment — an unaudited failure mode

**Accepted, and worse than the audit states.** Confirmed here:
`egxdata.adjustment.verify_adjustment` checks only `_SPLIT_TYPES`
(`STOCK_SPLIT`, `REVERSE_SPLIT`). Dividends and `CAPITAL_INCREASE` actions
pass through with **no adjustment verification at all.**

So the 2026-08-24 split-artifact audit — 604 events, 138 carrying artifacts —
covers splits only. Rights issues are not a gap in that audit's *results*;
they are outside its *scope*, and nothing in this system has ever checked
them.

Rights issues are also the hardest case. The ex-rights price drop is not a
ratio: the theoretical ex-rights price depends on the subscription price and
the subscription ratio together, so a vendor applying a naive ratio factor
produces a wrong series in a way that a ratio-matching detector will not
recognise. The detector in `egxdata.boundary` searches for moves of size `R`
and `1/R`, and a TERP-implied move is neither.

**Prerequisites:** subscription price and ratio per rights issue — data
neither current vendor supplies. Then a TERP-aware extension to
`verify_adjustment`, and a corresponding detector, before any claim about
rights-issue data quality can be made.

### 3.4 Announcement date, filing date and dissemination date

**Accepted as a real refinement of the bitemporal model.**

The store carries two axes: `effective_date` (what a fact describes) and
`knowledge_date` (when it became public). The audit's point is that for
Egyptian disclosures, "became public" is not one moment. A company announces;
the filing reaches the regulator; EGX disseminates. Egyptian disclosure lag
means these can differ by days.

The consequence is precise and unpleasant: the leakage suite tests that
nothing is visible before its `knowledge_date`. If `knowledge_date` is
populated with the filing date while the market actually learned earlier, every
leakage test passes and the data is still wrong. The tests verify internal
consistency of the timestamps, not their correspondence to reality.

This project already carries one imputation of exactly this kind, recorded
rather than hidden: ADR 0004's assumption that an end-of-day price is knowable
at that day's close, which `docs/data-sources/eodhd.md` §4 notes is *our*
assumption and not something EODHD asserts.

**Prerequisites:** a source that supplies more than one of the three dates.
Until one exists, adding fields would create columns that are either null or
copies of each other. The interim step is cheaper and worth doing first:
**document, per source, which of the three dates `knowledge_date` actually
holds** — currently that is unstated, and it differs by adapter.

### 3.5 Corrado (1989) and Boehmer et al. (1991) — partly stale, partly new, and it would not fix what ADR 0031 found

This item needs splitting, because half of it is already built and the other
half addresses a different problem than the one the audit connects it to.

**Corrado (1989) rank test: already implemented.** It is in
`eventstudy.significance`, has been since ADR 0027, and is the engine's
**primary** test — ADR 0027 chose non-parametric as primary precisely because
of the distributional problems the audit raises.

**BMP standardization: genuinely new.** Boehmer, Musumeci and Poulsen (1991)
corrects for **event-induced variance** — the tendency of return variance to
rise around the event itself, which inflates parametric test statistics
computed with estimation-window variance. Nothing here implements it.

**But it would not repair ADR 0031's result, and that connection should not be
drawn.** ADR 0031 measured, across seven synthetic worlds with a true effect
of exactly zero:

| test | false positives |
|---|---|
| Corrado rank | **3 / 7** |
| Generalized sign | 6 / 7 |
| Parametric t | 6 / 7 |

That failure is caused by **cross-sectional correlation from event clustering
in calendar time** — a common market component that accumulates rather than
cancelling — not by event-induced variance. BMP addresses the latter and is
not designed for the former. Adopting BMP in the belief that it repairs the
clustering result would be a methodological error, and it is the kind of error
that produces a test which looks better corrected and is not.

The literature answer for clustering is a calendar-time portfolio approach, or
a cross-correlation adjustment of the Kolari–Pynnönen type. If the audit
proposes BMP as a response to clustering, that is the one substantive
methodological objection in this document that is worth taking back to its
author.

**Prerequisites:** none technical; BMP is implementable against the existing
engine. But it should be adopted **as what it is** — a variance correction —
with its scope stated, and not as a clustering remedy.

### 3.6 CBE T-bill auction yields and CAPMAS CPI

**Accepted as new, free, official sources.** Both are Egyptian primary
sources, which is a category this project currently has none of.

Two scope notes so the value is not overstated. First, the market model does
not need a risk-free rate: it regresses raw security returns on raw market
returns, so no `r_f` enters the abnormal return. The T-bill series is
therefore not an event-study input — it is an input to the Sharpe ratios in
`packages/inference`, which currently have no Egyptian risk-free rate at all,
and to any real-return work. That is worth having, but it is not on the
critical path.

Second, both series are **revised**, which makes them bitemporal facts. CAPMAS
CPI in particular is republished. `MacroObservation` already handles exactly
this — ADR 0018 established that a FRED vintage revision is a new row, not an
overwrite — so the model is in place, and the requirement is that ingestion
respect it.

**Prerequisites:** confirm each publisher's terms permit storage and
derivative use (the EGX experience says do not assume); confirm a
machine-readable form exists; establish whether either publishes vintages or
only latest values, since a source that silently overwrites cannot support the
`as_first_reported` accessor.

### 3.7 Regime-break doctrine — accepted in principle, and it collides with the estimation window

**This is the item with the largest consequence, and the audit's version of it
is both incomplete and, as stated, unsatisfiable.**

The doctrine — no statistic may span a regime break unsegmented — is right,
and the machinery exists. `structural_breaks` is seeded at store construction
and queryable at `asof`; consuming it is currently optional. Making it
mandatory is a real and defensible change.

**First: the audit's break list is incomplete against our own table.** It
names 2016 and 2022–23. The seeded table holds six:

| break | date |
|---|---|
| EGX closed ~8 weeks (2011 uprising), fell sharply on reopening | 2011-01-27 → 2011-03-23 |
| EGP float | 2016-11-03 |
| EGP devaluation | 2022-03-21 |
| EGP devaluation | 2022-10-27 |
| EGP devaluation | 2023-01-11 |
| **EGP devaluation** | **2024-03-06** |

The 2024 devaluation — the largest and most recent — is absent from the
doctrine as stated. The 2011 closure is a different kind of break again: a
gap, carrying the explicit instruction *"Do NOT interpolate across this
gap."*

**Second, and more seriously: the doctrine and the estimation window cannot
both be satisfied between 2022 and 2024.** The default configuration fits the
market model over 250 trading days ending 21 days before the event, so a
regime-pure event needs roughly 271 unbroken sessions behind it. Approximate
session counts between consecutive breaks (EGX trades Sunday–Thursday, so
~5 sessions/week less holidays):

| interval | calendar span | approx. sessions | fits 271? |
|---|---|---|---|
| 2016-11-03 → 2022-03-21 | 5.4 years | ~1,350 | yes |
| 2022-03-21 → 2022-10-27 | 220 days | ~150 | **no** |
| 2022-10-27 → 2023-01-11 | 76 days | ~54 | **no** |
| 2023-01-11 → 2024-03-06 | 420 days | ~285 | **barely, and only for an event in the final fortnight** |
| 2024-03-06 → present | 2.4 years | ~600 | yes |

**Essentially no event between 2022-03-21 and 2024-03-06 can have a
regime-pure estimation window.** Adopting the doctrine literally excludes
that two-year period — which contains the currency events most likely to
motivate an Egyptian event study in the first place.

That is not an argument against the doctrine. It is an argument that adopting
it is a **decision to exclude a period**, and it must be taken as that,
explicitly, rather than discovered later as an empty result set. The
alternatives — a shorter estimation window over 2022–24, or a regime-dummy
specification — are both changes to the method and would need their own
measurement before use, on ADR 0031's precedent.

**Prerequisites:** a decision on which of (exclude the period / shorten the
window / model the regime) is taken, with the trade-off stated; then
`EventStudyConfig` gaining a mandatory break policy, and the engine reporting
which regimes each result spans.

### 3.8 Price-limit censoring and suspension gaps in event windows

**Partly resolved, and the unresolved part is not the part the audit names.**

`Bar` carries `halt_flag` and `limit_hit`; `build_returns` excludes censored
bars and labels them; a censored bar produces an exclusion, not a fabricated
0% return. That is covered by tests.

What is *not* resolved is that **`limit_hit` cannot be determined from
end-of-day data at all.** Both adapters set it to `False`, with the comment
that this means UNKNOWN and not known-false, and
`docs/data-sources/eodhd.md` §4 records that downstream event studies must
not treat `False` here as evidence. So the censoring this system handles is
the halt/zero-volume kind. Limit-locked sessions — which on EGX are a
frequent and material form of censoring — are invisible.

The second unresolved question is a policy one the audit is right to raise:
how many censored sessions inside an event window invalidate the *event*? At
present each censored day is excluded individually and the event survives with
a shorter window, which quietly mixes window lengths across the sample — the
same objection that led the engine to refuse events whose window has not
finished.

**Prerequisites:** a source for daily price limits and limit-hit status (EGX
publishes limits; whether MCDR or a vendor supplies hit status is unestablished);
then an event-level censoring policy with a stated threshold.

---

## 4. Items the audit raises that are already settled

Recorded so they are not re-litigated. Each names the decision record that
settled it.

| item | settled by | disposition |
|---|---|---|
| Bitemporal implementation | **ADR 0005** (DuckDB bitemporal registry), **0006** (single `asof` query API), **0010**, **0011** (full-state snapshots), **0012** | Built and load-bearing since Phase 1, with a dedicated property-based leakage suite that found and fixed real bugs. |
| Mean-adjusted returns | **ADR 0031** | Rejected on measurement, not argument: CAAR up to +26% with intervals excluding zero on zero-effect worlds; false result ≈ β × market return. Pinned in a test. |
| Extractor + adversary over LLM councils | **`docs/BRIEF.md`** (spec-level) | Already the specified design: one adversarial analyst stating what would falsify the thesis. Multi-agent debate explicitly rejected — *"five LLMs reading the same numbers produce consensus theatre, and a user reads five agreements as corroboration when it is one prior counted five times."* |
| Synthetic / constituent-built benchmark | **ADR 0030**, and §1 above | Rejected on survivorship. §1.1A does not reopen it. |
| Licence gate | **ADR 0003**, superseded by **ADR 0033** | Denylist → allowlist, fail-closed. `UNKNOWN` never passes implicitly. 17 tests. |
| Multiple-testing correction | **ADR 0028** | DSR, PBO via CSCV, Harvey–Liu–Zhu t > 3.0. Trial count derived from the log, never caller-supplied. ADR 0032 added the DSR's blind spot — it cannot correct a specification that manufactures a result on the first look. |

---

## 5. Roadmap addition

**Current work is not reordered.** The split-artifact audit and the
ingestion-completeness invariant stay ahead of everything below, and the two
standing gates are unchanged: corporate-action verification (138 of 604 split
events carry artifacts) and the 243-vs-250 benchmark shortfall.

Ordered by ratio of value to prerequisite cost.

**Tier 1 — no new data required, no dependency**

1. **Document which date `knowledge_date` holds, per source** (§3.4). Costs a
   documentation pass. Removes a silent, per-adapter inconsistency in the
   central axis of the whole store.
2. **State the regime-break decision explicitly** (§3.7). No code. Decide
   whether 2022-03-21 → 2024-03-06 is excluded, and record it — before an
   empty result set discovers it.
3. **Scope-correct the significance work** (§3.5). Record that Corrado is
   built, that BMP addresses event-induced variance, and that neither
   addresses ADR 0031's clustering failure.

**Tier 2 — blocked on the paid tier already under consideration**

4. **BMP standardization** (§3.5), adopted as a variance correction with its
   scope stated.
5. **Mandatory break policy in `EventStudyConfig`** (§3.7), once the decision
   in item 2 exists.
6. **CBE T-bill and CAPMAS CPI ingestion** (§3.6), after terms are confirmed.

**Tier 3 — blocked on an authoritative corporate-action source (MCDR)**

7. **Bonus issues as a distinct type** (§3.2). Blocked on a source that
   distinguishes them; the schema change alone would be a lie.
8. **Rights issues and TERP-aware verification** (§3.3). The largest unaudited
   surface in the system.
9. **Limit-hit data and an event-level censoring policy** (§3.8).

**Tier 4 — blocked on a licensing answer**

10. **Wayback feasibility study** (§3.1), and only after the licensing
    question in §3.1 is answered in writing. Note that even full success
    yields an annual-resolution membership series with known holes, which
    reduces the unknown missing set without closing it.

**Not scheduled**

11. **Value-weighted internal benchmark** (§1). Not blocked — declined. It
    would need a point-in-time membership series, at which point the published
    EGX 30 is available anyway and the internal construction is unnecessary.
