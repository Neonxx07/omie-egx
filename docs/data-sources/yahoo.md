# Yahoo Finance (via `yfinance`) — EGX prices and corporate actions

**Used for:** EGX prices with `.CA` suffix, and — more importantly —
**corporate actions**, which no other available source supplies.

**Status: in use for corporate actions; prices usable only under
cross-check.** Two real defects were found in Yahoo's price data (§4), both
caught by reconciliation against EODHD.

Investigated 2026-08-17.

---

## 1. What it provides

| | |
|---|---|
| Symbols | `COMI.CA`, `TMGH.CA`, … (EGX ticker + `.CA`) |
| History | **6,471 sessions for COMI, 2000-11-27 → 2026-08-13** — 25 years |
| Calendar | Sunday–Thursday confirmed; zero Friday or Saturday sessions |
| Corporate actions | **24 dividends and 10 splits for COMI**; 27/5 for EAST |
| Cost | Free, no key |

The history depth is the decisive gain. EODHD's free tier serves a rolling
year (242 trading days, below the 250 an event study's estimation window
requires); Yahoo supplies 25 years. And EODHD supplies **no corporate
actions at all**, which was the harder blocker.

## 2. Terms — weaker than EODHD's, and stated plainly

`yfinance` is Apache-2.0 and is not the issue. **The endpoint is.**

`yfinance` reads an undocumented Yahoo Finance API intended for the website,
not a published data product. Yahoo's Terms of Service restrict automated
access and redistribution, and there is no licence granting this project the
use it is making. Unlike EODHD — a paid feed with explicit written terms
(`eodhd.md`) — there is **no agreement here to rely on**.

What follows from that, adopted as operating rules:

- **Never commit Yahoo data.** Same rule as everything else, and it matters
  more here because there is no licence to point to.
- **Never publicly display it.** Weaker footing than EODHD, where display is
  at least explicitly addressed.
- **Prefer EODHD where both cover a date.** Yahoo's role is history depth
  and corporate actions, not to become the primary feed.
- `yfinance` identifies itself normally and applies its own rate limiting.

**This is not a settled licensing position.** It is documented use of a
free source whose terms this project does not satisfy in the way it
satisfies EODHD's. An owner decision (`GOVERNANCE.md` §1) is warranted
before anything built on it is published, and it should not be treated as
equivalent to the licensed feed.

## 3. Adjustment semantics — verified, not assumed

`docs/BRIEF.md` §3 requires knowing exactly what a vendor's adjustment does.
Measured empirically on COMI:

| Column | Splits adjusted? | Dividends adjusted? |
|---|---|---|
| `Close` (`auto_adjust=False`) | **yes** | no |
| `Adj Close` | yes | **yes** |
| `Close` (`auto_adjust=True`) | yes | yes — identical to `Adj Close` |

Evidence (real vendor prices are not reproduced here; they are kept
privately under `egx_data/evidence/`):

- At the 2025-12-17 split (ratio 1.1), EODHD's *raw* close on 2025-12-16 was
  exactly 1.1 × Yahoo's `Close` for that day. (**SYNTHETIC** illustration:
  a raw 110.00 appears in Yahoo as 110.00 ÷ 1.1 = 100.00.) So `Close` is
  split-adjusted, **not** the traded price.
- Across the 2026-04-07 dividend, the `Close / Adj Close` ratio
  jumped from 1.049277 to 1.000000 — so `Adj Close` removes dividends and
  `Close` does not.
- `auto_adjust=True` returned exactly the `Adj Close` value.

### Consequence: Yahoo publishes no raw price

Every column is back-adjusted, and **back-adjusted series are not
point-in-time stable**: when a new split occurs, all prior values change
retroactively. The `Close` for 2020 that Yahoo returns today is not the one
it returned last year. A store whose purpose is recording what was true when
cannot hold a column that rewrites its own history.

So the adapter **reconstructs the raw price** by inverting Yahoo's split
adjustment using the ratios Yahoo itself publishes:

```
raw(t) = Close(t) × Π(split ratios effective strictly after t)
```

Checked against EODHD's independently-sourced raw closes on every
overlapping date in the reconciliation window: **agreement to the cent**
(differences of 0.0000).

## 4. Two real defects, both found by reconciliation

### 4.1 The split adjustment boundary disagrees with Yahoo's own action date

For COMI's 2025-12-17 split (ratio 1.1), Yahoo's `Close` series applies the
1.1 division from **2025-12-08** — nine sessions early:

Prices below are **SYNTHETIC** — only the dates and the ratio column are
real:

| Date | Yahoo `Close` | EODHD raw | ratio |
|---|---|---|---|
| 2025-12-04 | 100.50 | 100.50 | 1.00 |
| 2025-12-07 | 100.00 | 100.00 | 1.00 |
| **2025-12-08** | **91.818** | **101.00** | **1.10** |
| 2025-12-16 | 92.273 | 101.50 | 1.10 |
| 2025-12-17 | 92.30 | 92.30 | 1.00 |

EODHD shows no discontinuity on 2025-12-08 (an ordinary small move from the
previous session). Yahoo's own series shows a manufactured one-day fall that
day and reports **no** split until the 17th.

**Consequence:** the raw reconstruction is correct from 2025-12-08 onward
and **over-adjusted by 1.1 before it**. Every one of the 79
`adjustment_convention` discrepancies in the reconciliation run fell in
2025-08-17 → 2025-12-07, at a ratio of exactly 1.100000.

This is why Yahoo prices are **not** trusted unchecked. The action *dates*
are right — the price discontinuity in EODHD confirms 2025-12-17 — but
Yahoo's own adjustment is misaligned with them.

### 4.2 Closed sessions are padded with stale prices

Yahoo emits rows for dates EGX did not trade, carrying the previous close at
**zero volume**. Closes below are **SYNTHETIC** (dates and the zero volumes
are real; each close stands for "identical to the previous session's"):

| Date | Close | Volume |
|---|---|---|
| 2026-03-19 | 97.00 | 0 |
| 2026-05-26 | 100.00 | 0 |
| 2026-05-27 | 100.00 | 0 |
| 2026-05-28 | 100.00 | 0 |
| 2026-06-18 | 100.30 | 0 |

EODHD has none of these. Three consecutive sessions at an identical price
with no volume is vendor forward-fill — precisely what `docs/BRIEF.md` §4
forbids ("Never forward-fill stale prices into a market model"), committed
before the data reaches us.

The adapter sets `halt_flag=True` on zero volume, so the event study's
censored-observation rule excludes them. That is the right outcome by a
slightly wrong route: these are not halts, they are **non-sessions**. A
future `Bar` field distinguishing "market closed" from "halted" would say so
properly; it was not added here.

## 5. Reconciliation result (COMI, 12-month overlap)

| | |
|---|---|
| Overlapping sessions | 242 |
| Only in Yahoo | 5 (all the padded non-sessions above) |
| Only in EODHD | 1 (2026-08-16, a timing difference) |
| `adjustment_convention` | 79 — all from defect 4.1 |
| `volume_mismatch` | 9 |
| **`price_mismatch` (unexplained)** | **2** |

The two unexplained mismatches are 2026-06-17 and 2026-06-22 (the closes
disagree on both dates; the real values are withheld). Both remain open;
neither is explained by a known corporate action.

**No source is preferred automatically.** `egxdata.reconcile` classifies and
reports; any caller that stores one series must name it explicitly.

## 6. What Yahoo is and is not usable for

**Usable:**

- **Corporate actions.** Dividends and splits, with dates cross-validated
  against EODHD's price discontinuities. This is the blocker that had no
  other solution.
- **History depth** for a raw series, *after* reconstruction and *only*
  where reconciliation confirms it.

**Not usable:**

- **`Adj Close` / `auto_adjust=True`** as an adjusted series for returns.
  The adjustment is internally inconsistent (§4.1), and adopting a vendor's
  undisclosed methodology is what `docs/BRIEF.md` §3 rules out in any case.
- **Yahoo prices alone**, unreconciled, before 2025-12-08 for COMI.
- **A market index.** No EGX index symbol works — see ADR 0030.

## 7. Limitations carried forward

- **Bonus issues and splits are indistinguishable.** Yahoo reports both
  through `Stock Splits` as a ratio. The price adjustment is identical, so
  the arithmetic is unaffected, but the *label* is a guess and is stored as
  `STOCK_SPLIT` regardless.
- **No announcement dates.** `knowledge_date` on a corporate action is set
  to its effective date, because Yahoo publishes nothing earlier. This
  *understates* what the market knew (ex-dividend dates are announced in
  advance), which is the safe direction for leakage but wrong in fact.
- **No `source` field on `Bar`.** Still outstanding from Phase 4a; the store
  cannot yet say which vendor a stored bar came from, so reconciliation
  happens at ingestion rather than over stored data.
- **Defect 4.1 is not corrected**, only detected. Correcting it needs a
  per-symbol audit of where each split boundary actually falls.
