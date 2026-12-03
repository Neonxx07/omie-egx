# What is missing before this system can produce a usable signal

**Date:** 2026-08-26. Status: assessment, not a plan of work.

> ## Update — 2026-09-20
>
> Three things changed since this assessment was written. None of them alters
> Gaps A, B or C; two remove obstacles in front of the gold path, and one
> closes a lead.
>
> **Item 3 below — pointing the gold model at real FRED data — is unblocked.** All three
> required driver series (`DFII10`, `DTWEXBGS`, `CPIAUCSL`) pull real
> observations through `FredAdapter`, each with zero unaccounted rows under
> the ADR 0034 invariant. The gold model's inputs are now real and available.
>
> **What still blocks the gold output is wiring, not data.**
> `packages/research/src/research/catalog.py` calls `build_gold_view()` with
> no store, so `gold/research.py` falls through to `load_gold_fixtures()`.
> Nothing persists FRED observations into a store — `tools/rebuild_store.py`
> is EGX-only. This is roughly a day of engineering with no unknowns in it.
>
> **The gold *price* source is no longer an obstacle.** `LbmaAdapter` carries
> an explicit "endpoint verification status: UNCONFIRMED" warning and the
> brief forbids building on it until its terms are checked. That check is no
> longer on the critical path: EODHD serves `XAUUSD.FOREX` with full daily
> OHLCV under the licence already held and already assessed in ADR 0026.
> Choosing it over LBMA needs an ADR.
>
> **Alpha Vantage does not cover EGX** — `SYMBOL_SEARCH` for "Egypt" returns
> zero matches and `COMI.CA` is not found. There is no third price source;
> the count stays at two. It does carry CIB's London and US depositary lines,
> which are a different instrument and must not proxy the local line. The
> spread between them is a separate macro-research lead, recorded in
> `docs/research/README.md`.
>
> **Unchanged:** items 1, 2 and 4 are still unsent letters, and they are still
> the only things that move Gaps A and B. The ordering below stands.


This answers one question directly: *what stands between the system as it is
today and a research output somebody could act on?*

The short answer is that **the engines are not the problem.** Every research
engine in this repository is built, tested, and demonstrated to recover a
planted answer from synthetic data. What is missing is admissible input, and
the gaps are of three different kinds — legal, quantitative, and
methodological. They do not substitute for each other, and the cheapest one to
fix is not the one that blocks the most.

---

## 1. What works today

| component | state |
|---|---|
| Bitemporal store, leakage suite | built; property-tested with planted future information |
| Event study engine | built; recovers a planted abnormal return, reports nothing where none exists |
| Multiple-testing correction (DSR, PBO, HLZ) | built; trial count derived from the log, never supplied |
| Gold macro-state model | built; runs, but on fixtures |
| EGX price acquisition (EODHD, Yahoo) | built; 243 sessions of real data in the store |
| EGX daily-report parser | built; **real data, reconciled to within 2 EGP of the market-wide turnover total** |
| `pdf_reader` | built; 57 pages, 99 tables, OCR confidence recorded |
| Government-document collector | built; **cannot run — access not established** |

Two of these produce genuinely real, verified numbers today: the EODHD price
pull and the daily-report parser. Everything else either runs on fixtures or
cannot run.

---

## 2. The three gaps, in the order they bind

### Gap A — Legal. Blocks the largest data source outright.

EGX's terms forbid storing its content in an electronic retrieval system,
creating derivative works, and distributing — "whether for commercial or
monetary gain or otherwise" (ADR 0026). That covers automated collection *and*
a purely local database.

**What is unblocked:** a report the operator downloads by hand is permitted
viewing, and parsing it locally is the operator's call. That is how the
2026-08-24 issue was processed.

**What is blocked:** doing that every day, automatically, at scale — which is
the only version that produces a time series.

**The one action that would change this:** written permission via
`info@egx.com.eg`. ADR 0026 records this as an owner decision. Nothing
engineering can do substitutes for it.

**Second front:** MCDR's terms have **never been examined**. It is the
authoritative corporate-action source the brief names, and nobody has looked.
This is the cheapest unexplored lead in the project.

### Gap B — Quantitative. Blocks the event study arithmetically.

| requirement | held | short by |
|---|---|---|
| Estimation window, per event | 250 sessions | 243 (`EGX30.INDX`) | 7 |
| …plus the 21-session gap to the event | 271 | 243 | 28 |
| A *sample* of events, non-overlapping | many multiples of 271 | 243 | most of it |

The third row is the one that matters and is easy to miss. 250 sessions is the
minimum for **one** event. A study needs many, and they must not overlap. The
free tier is not slightly short — it cannot support a single event, let alone a
sample.

**Cost to close:** EODHD "EOD Historical Data — All World", **$199/year**
(`docs/data-sources/eodhd-tiers.md`). It also carries the corporate actions.

**Verify before paying:** ask support how far back `EGX30.INDX` daily history
goes. The pricing page is demonstrably wrong about the tier we can already
test — it claims Free excludes indices and splits, and both work — so its
"30+ years" is not assumable for one specific symbol.

### Gap C — Methodological. Would still block a result after A and B.

Two things survive the purchase, and both are measured rather than argued:

**C1 — Corporate-action adjustment does not pass its own audit.** Of 604
audited split events, **138 carry an artifact** (`docs/audits/2026-08-24-split-artifacts.md`).
Only 14 are reconstructable with evidence in hand. The rest must be excluded
from any event sample.

Worse, the reconstructable ones lie entirely inside EODHD's 244-session price
window *by construction* — that is the only place independent raw prices
exist. **The events we can repair are in a window too short to study; the
events a study needs are the ones we cannot repair.** A longer history changes
this, because it supplies the independent prices that make reconstruction
testable — which is a second, separate reason the $199 matters.

**C2 — Survivorship remains unsolved, and is not purchasable.** EODHD's
historical-constituents product covers S&P and Dow Jones only; EGX 30 is not
included at any tier (`eodhd-tiers.md` §5). The 2026-08-25 ecosystem survey
found no open-source source either. A universe built from today's listings
omits exactly the companies that failed, and every abnormal return would be
measured against a market that outperformed the real one.

---

## 3. The route nobody has costed: the daily report as a universe

This is the most interesting thing the last two weeks produced, and it is
worth stating plainly.

The EGX Daily Report is **a dated, timestamped, point-in-time snapshot of the
entire listed universe** — 220 main-market securities and 14 SME, each with
close, volume, turnover, listed shares, market cap, P/E and dividend yield.
The parser reconciles to within 2 EGP of the report's own stated market-wide
turnover total, so the extraction is verified, not hoped-for.

**An archive of these, one per trading day, is a survivorship-free universe.**
A company that delists stops appearing; one that lists starts. That is exactly
Gap C2, and no vendor sells it for EGX.

It also carries things no price API provides: investor flows split by
nationality and by retail/institutional, brokerage-level activity, and the
corporate-action calendar.

**What it does not solve:** Gap A. One report is one day. Building the archive
means collecting daily, which is precisely what the terms forbid without
permission. The technical work is largely done; the permission is not.

**What it would still need, technically:** the parser writes JSON and CSV. It
does not write to the bitemporal store, so parsed reports are not yet
queryable `asof`, not covered by the leakage suite, and not reconcilable
against the EODHD series. That is a real piece of work and the obvious next
one — but it is worth doing only if Gap A clears, or if the operator intends
to keep processing manually obtained reports.

---

## 4. Honest answer on "signals"

**Today, nothing in this system should be used to make a decision.** Not
because the engines are unreliable, but because:

- no event study has been run on real data, and cannot be (Gap B);
- the price series it would run on fails its own corporate-action audit at 23%
  (Gap C1);
- the universe it would run over is survivor-only (Gap C2);
- the one specification that would sidestep the benchmark was measured
  generating **CAAR up to +26% with intervals excluding zero on worlds with a
  true effect of exactly zero** (ADR 0031).

The gold macro-state model is the closest to producible, because its inputs
(FRED, LBMA, WGC) have none of the EGX legal problems. It currently runs on
fixtures. Pointing it at real FRED data is a genuinely small piece of work and
would produce this project's **first real research output** — with the caveats
already recorded in ADR 0023 about near-unit-root regressors and
non-structurally-interpretable coefficients.

**If the goal is a usable output soon, gold is the shortest honest path, and
EGX is not.**

---

## 5. Ordered by value per unit of effort

1. **Ask MCDR for its terms.** Free. Unexplored. Unblocks the corporate-action
   gap that Gap C1 rests on, and the daily-report archive question.
2. **Ask EODHD how far back `EGX30.INDX` goes.** Free, one email, decides a
   $199 purchase.
3. **Point the gold model at real FRED data.** Small. Produces the first real
   output this project has ever had.
4. **Ask EGX for written permission** (`info@egx.com.eg`). Slow, but it is the
   only thing that unlocks the daily-report archive — and therefore the only
   identified route to a survivorship-free EGX universe.
5. **Buy the $199 tier**, once (2) answers. Unblocks Gap B and supplies the
   independent prices that make Gap C1's reconstruction testable.
6. **Wire the report parser into the bitemporal store.** Only worth it after
   (1) or (4).

Items 1, 2 and 4 are letters and cost nothing. Item 3 is the only one that
produces a result without anybody's permission.
