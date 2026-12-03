# Corporate-actions ledger and provenance log — specification

**Status:** design record. Not implemented, and **not implementable against
`egx.com.eg`** — see §1. The schema is recorded source-agnostically so it can
be applied to whichever source is permitted.

This captures the ingestion design supplied on 2026-08-25. The design is
sound and addresses three gaps recorded in
`docs/design/external-audit-2026-08.md` §3.2, §3.3 and §3.4. Only its target
is unusable.

## 1. Why this is not pointed at egx.com.eg

Three independent grounds, any one of which is sufficient.

**1. The terms forbid it, and the owner established this.** ADR 0026 and
`docs/data-sources/egx.md` record the terms retrieved by the repository owner
in Phase 4a. The permission granted is viewing and printing one copy for
personal non-commercial use. Explicitly forbidden: **storing in an electronic
retrieval system**, reproducing, creating derivative works, and distributing
*"whether for commercial or monetary gain or otherwise"*.

`egx.md` §1 addresses the local-only case directly:

> "Storing in an electronic retrieval system" is equally decisive for
> acquisition. Even a purely local, never-published database of scraped EGX
> prices is outside what the terms permit.

An ingestion pipeline writing `data/raw/egx/**` is that database. The
"internal storage + citation only" constraint does not rescue it; the terms
restrict acquisition, not only publication.

**2. The proposed mitigations were considered and rejected in advance.**
ADR 0026 is specific:

> No scraper, ever, for this source. **Not rate-limited**, not with a
> descriptive User-Agent, not for research.

A ≥2s delay and a robots.txt check are good practice against a source that
permits access. They do not create permission where the terms withhold it,
and robots.txt is not the binding instrument here — the Disclaimer page is,
and it binds by access.

**3. The site refuses automated access, and that refusal was not
circumvented.** Verified 2026-08-25, one request each:

| target | result |
|---|---|
| `https://www.egx.com.eg/robots.txt` | `HTTP 000 — Recv failure: Connection reset by peer` (0.45s) |
| `https://www.egx.com.eg/en/disclaimer.aspx` | `ECONNRESET` |

So the robots.txt check the task requires **cannot be performed**: the file
is unreachable by automated request. This reproduces the Phase 4a finding
that the site resets automated connections, recorded in `egx.md` §2 and
deliberately left uncircumvented then, as now. No User-Agent was spoofed, no
Referer forged, no proxy used — precisely the techniques ADR 0026 records the
`egx` PyPI package using, and records as disqualifying.

**The route to yes is written permission**, via `info@egx.com.eg`. ADR 0026
already names that as an owner decision rather than an engineering one.

## 2. What is permitted today

| source | corporate actions | status |
|---|---|---|
| **EODHD** `/api/splits`, `/api/div` | splits, dividends | **permitted and verified.** Full history on the free tier — COMI 10 splits from 2003-12-30, HRHO from 2003-11-13. Terms permit "store, manipulate, and analyze" locally. |
| **Yahoo** | splits, dividends | already ingested; unreliable adjustment (ADR 0032) |
| **MCDR** (`mcsd.com.eg`) | the authoritative source per `docs/BRIEF.md` §3 | **terms never examined.** See §5. |
| **EGX** | everything in this spec | prohibited (§1) |

The consequence for the ledger: **splits and dividends are populatable now,
legally, from EODHD.** Bonus issues, rights issues, suspensions and material
events are not — no permitted source distinguishes them, which is exactly the
blocker recorded in the external-audit assessment §3.2 and §3.3.

## 3. Provenance record — `data/provenance/download_log.jsonl`

One JSON object per line, append-only. Every field required; a record missing
any of them describes a file that cannot be cited.

| field | meaning |
|---|---|
| `source_url` | the exact URL fetched |
| `downloaded_at_utc` | ISO-8601 UTC, with timezone |
| `report_date` | the date the document states about *itself* — never the download date |
| `sha256` | hash of the bytes as received, before any parsing |
| `http_status` | as returned |
| `etag`, `last_modified` | vendor headers where supplied, else `null` |
| `content_type`, `content_length` | as returned |
| `original_filename` | verbatim, including Arabic |
| `title_original` | the document's own title, verbatim |
| `title_en` | English rendering, **tagged as a translation, never replacing the original** |
| `language` | `ar`, `en`, or `mixed` |
| `status` | `STORED`, `MISSING`, or `SUPERSEDED_BY` |
| `failure_reason` | required when `status` is `MISSING`; else `null` |
| `supersedes` | sha256 of the prior version, when a re-download differs |

Three rules carried over from this project's existing doctrine rather than
invented here:

**Append-only, versions alongside.** A re-download that differs is a new
record referencing the old by hash. This is the same rule as the bitemporal
store's: ADR 0011 established that an amendment is a new full-state row, not
a patch, and ADR 0032 found Yahoo's back-adjusted history *changing between
two observations* — a source whose content mutates is precisely why originals
must survive.

**`report_date` is the document's, not the clock's.** The folder-per-trading-day
layout keys on it. This is the `effective_date` / `knowledge_date` distinction
the store already enforces, applied to files.

**MISSING is a record, not a gap.** A file that cannot be fetched or parsed
gets a row with a reason. This is the ADR 0034 completeness invariant in
another medium: a silently absent file is indistinguishable from a file that
never existed, and nothing downstream can detect the difference.

## 4. Corporate-actions ledger — `data/ledger/corporate_actions.csv`

| column | notes |
|---|---|
| `ticker`, `isin` | ISIN is the stable identifier across renames |
| `action_type` | see below — **must distinguish bonus from split** |
| `announcement_date` | when the company announced |
| `effective_date` | ex-date / entitlement date |
| `ratio_or_amount` | ratio for splits and bonuses; amount for dividends |
| `subscription_price`, `subscription_ratio` | **rights issues only** — required, see below |
| `currency` | for amounts |
| `source_url`, `source_sha256` | ties every row to a provenance record |
| `notes_original`, `notes_en` | original text preserved |

### The action-type taxonomy is the substance of this design

`core.domain.CorporateActionType` currently has `REGULAR_DIVIDEND`,
`SPECIAL_DIVIDEND`, `DIVIDEND_INCREASE`, `DIVIDEND_CUT`, `STOCK_SPLIT`,
`REVERSE_SPLIT`, `STOCK_REPURCHASE`, `CAPITAL_INCREASE`. It needs:

- **`BONUS_ISSUE`**, distinct from `STOCK_SPLIT`. A split subdivides shares
  and changes nothing on the balance sheet; a bonus issue capitalises
  reserves into share capital and carries information about reserve
  position. The price arithmetic coincides, which is why the conflation
  survives today — but the spurious double-digit one-day fall on the COMI page is a **10%
  bonus issue currently carried as a split**, and "how does the EGX react to
  a bonus issue" cannot be asked while the two are indistinguishable.
- **`RIGHTS_ISSUE`**, distinct from `CAPITAL_INCREASE`, carrying subscription
  price and ratio. The ex-rights drop is **not a ratio**: the theoretical
  ex-rights price depends on both together. A vendor applying a naive ratio
  factor produces a wrong series that `egxdata.boundary` cannot detect,
  because it searches for moves of size `R` and `1/R` and a TERP-implied move
  is neither. `verify_adjustment` currently checks only split types, so
  rights issues have **never been verified at all**.
- **`SUSPENSION`**, which is not a price adjustment but a censoring event —
  it belongs with `halt_flag`, and bears on the unresolved event-window
  censoring policy (external-audit §3.8).

**Adding these enum members without a source that populates them correctly
would be worse than not adding them.** Every action would arrive as
`STOCK_SPLIT` from EODHD and Yahoo alike, and the schema would imply a
distinction the data does not carry. The taxonomy is blocked on the source,
not on the schema.

### Two dates, and probably three

`announcement_date` and `effective_date` as separate columns is right, and
maps onto the store's `knowledge_date` / `effective_date` axes.

The external-audit assessment §3.4 records the sharper version: for Egyptian
disclosures, "became public" is not one moment — the company announces, the
filing reaches the regulator, EGX disseminates. Where those differ,
`knowledge_date` populated from the wrong one leaves every leakage test
passing while the data is wrong, because the tests verify timestamp
consistency rather than correspondence to reality. Any ledger built from a
disclosure feed should record which of the three it holds, per row.

## 5. Recommended next action

**Establish MCDR's terms.** It is the authoritative corporate-action source
named in `docs/BRIEF.md` §3; it is the only route to the bonus/rights/
suspension distinctions in §4; and **its terms have never been examined** —
the Phase 4a investigation resolved EGX and stopped there.

Two supporting facts already in hand: the 2026-08-25 ecosystem survey found
`mcsd.com.eg` archived on the Internet Archive from **2001 onward, every
year**; and the same survey found no open-source project supplying Egyptian
corporate actions.

Per this project's own precedent, **the owner retrieves the terms, not the
agent** — that is how the EGX question was settled, and the EGX site's
connection resets are why. If they permit access, this specification applies
directly. If they do not, the remaining route is written permission from EGX
via `info@egx.com.eg`, and the ledger stays limited to EODHD splits and
dividends.
