# Mubasher as an order-flow source — evaluated 2026-10-17

**Question asked:** can Mubasher supply historical and live Time & Sales,
executed trade prices and sizes, aggressor-side volume, and Level 2 order-book
data for EGX, so that OMIE can build ATAS-style analysis?

**Answer: not from anything OMIE may collect today.** Every Mubasher product
was checked; none offers trade-level data or depth through an export or API,
and the public site's data paths are closed to automated collection.

Nothing below involved signing in, calling Mubasher's `/api/`, or fetching a
disallowed path. Facts come from public pages, the public script bundle, and
store listings.

## Terms and access rules

| rule | source | effect |
|---|---|---|
| `Disallow: /api/` | `english.mubasher.info/robots.txt`, re-read 2026-10-17 | no automated use of Mubasher's JSON endpoints |
| `Disallow: /mubasherFileServer/File.MubasherCharts/` | same | no automated fetching of chart data files |
| `Disallow: /services/` | same | no use of "integration" paths |
| `Crawl-delay: 5` | same | already honoured by the financials provider |
| *"download some of the contents of the site for **personal use only**"* | `/s/Terms` | storage for private research at most |
| *"**No right to reproduce or publish or distribute** any material"* | `/s/Terms` | never redistributed or displayed |
| commercial use only *"after obtaining a permit"* | `/s/Terms` | |
| *"Data is **delayed 15 minutes** during market session"* | `/s/Terms`, site footer | the public site is not a live feed |

## What each Mubasher product offers

| product | trade prints | aggressor side | Level 2 | export / API | OMIE may collect? |
|---|---|---|---|---|---|
| Public site, stock pages | no | no | no | no | HTML pages only, as the financials provider does |
| Public intraday chart file | **no** — bars | no | no | — | **no** (robots.txt) |
| Mubasher Trade Egypt app (Mubasher International for Securities Trading; "powered by Mubasher Pro 11") | not listed | not listed | "market depth" listed, levels unstated | **none listed** | **view only**, with a brokerage account |
| Decypha ($600–3,750 / year) | not listed | not listed | not listed | Excel add-in | paid; aimed at fundamentals |
| "Free web services" page | — | — | — | — | page under construction; news RSS only |
| "Subscriptions" page | — | — | — | — | IPO subscriptions, not data |

### The public intraday chart file, in detail

Each stock page charts two CSV files:

```
intraday:   /mubasherFileServer/File.MubasherCharts/File.Delay_Stock_Intraday_Charts_Dir/<id>.csv
historical: https://static.mubasher.info/File.MubasherCharts/File.Historical_Stock_Charts_Dir/<id>.csv
```

Their format was read from the parser in the public bundle
(`/assets/ui/main.min.js`, `CandleWithVolumePoint`), **not** by fetching them:

```
YYYY-MM-DD/hh:mm:ss, open, high, low, close, volume
```

They are **bars**, not trades — no execution prices, no sizes per trade, no
side, no book — and the intraday folder is named *Delay*. Even with
permission they would support only bar-based approximations.

## Mapping: ATAS feature → data needed → what exists

| feature | needs | best permitted source today | status |
|---|---|---|---|
| Volume profile | every trade's price and size | none | **unavailable** |
| POC | same | none | **unavailable** |
| Value area (VAH/VAL) | same | none | **unavailable** |
| Footprint | trades with aggressor side | none | **unavailable** |
| Delta | trade sizes with aggressor side | none | **unavailable** |
| Bid/ask imbalances | trades with aggressor side, per price | none | **unavailable** |
| Absorption | sided trades **and** Level 2 updates | none | **unavailable** |
| Exhaustion | sided trades **and** Level 2 updates | none | **unavailable** |
| Daily liquidity (Amihud, Roll, zero-trading days) | daily close, volume | EGX BFF | **built** |
| Share flows by investor type (market level) | shares-only buy/sell by nationality and type | ESTHMR, per request | available on request |

**Exhaustion** was re-specified on 2026-10-17 as a footprint measure (thin
aggressive volume at a bar's extreme) — it needs sided trades, not the book.

`microstructure.orderflow` (2026-10-17) implements every row exactly —
volume profile, POC, value area, footprint, delta, diagonal imbalances,
exhaustion, absorption — on a `TradeTape` / `BookTape` that admits real data
**only** from a permitted source with the needed fields, and otherwise only
synthetic test data, labelled so in every result. With today's registry every
real tape raises `FeatureUnavailable`. EGX.news and EGID are compared in
[`egx-news.md`](egx-news.md).

`microstructure.capability` encodes this table. Asking for an unavailable
feature raises `FeatureUnavailable`, naming the missing fields; a source that
is view-only or disallowed never qualifies, even if it carries the fields.

## A correction found during this work

EGX's `investor-statistics` feed, captured daily since 2026-10-08, was
documented as the stock-market buy/sell split. **It is one total across
shares, treasury bills and bonds.** For each session 11–15 Oct its total
equals ESTHMR's shares + T-bills + bonds to the stated precision; shares
were 3–19% of it. It cannot answer "who was
selling shares". Documentation, the collector's docstring and the
relationship registry were corrected.

## What was built on verified data

`microstructure.liquidity`: Amihud illiquidity, Roll's implied spread
(returns `None`, never zero, when undefined), zero-trading share against the
exchange calendar. Run by `tools/liquidity_report.py` on the 31 securities
with checked corporate actions, last 250 sessions to 2026-09-20:

* Amihud spans **~100×** from the most to the least liquid security —
  |return| per EGP million traded (per-security values kept privately). Traded value is close × volume, labelled as such.
* Roll's spread is defined for 18 of 31 (0.59%–3.32%); undefined for 13,
  where consecutive changes are not negatively correlated.
* All 31 traded on every session but one security (0.8% no-trade days). EGX's
  series omits non-trading days rather than storing zero volume — verified on
  143,711 rows — so the calendar comparison is valid.

## What would change the answer

1. A **Mubasher Trade Egypt account**, to establish what "market depth" and
   any Time & Sales screen actually show for EGX.
2. **Written confirmation from Mubasher** that an export or API exists for
   account holders, what it contains (trade price, size, time, aggressor side;
   depth levels and update frequency), and that storing it for private
   research is permitted.
3. A **sample export** (one or two stocks, a few sessions), so the adapter is
   built against the real format rather than a guess.

Until then the trade-level features stay unavailable, by design.
