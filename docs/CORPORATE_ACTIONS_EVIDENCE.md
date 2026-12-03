# Corporate actions: the v0.1 blocker, measured and broken open

**2026-10-09.** Every number here was produced by running the code against
live sources on this date. Nothing is cited from memory, and the two places
where the method **fails** are reported with the same weight as where it works.

## The question

`README.md` has stated since v0.1 that the project cannot produce trustworthy
returns because:

> No corporate actions. MCDR records do not exist, and the single real
> 12-month window pulled contains a 10% bonus issue that puts a spurious
> **double-digit** one-day "return" into the unadjusted prices.

This document establishes what that spurious fall actually is, whether it can
be removed, and what is still missing.

*Real EGX, EODHD and Yahoo prices, and the exact returns derived from them,
are not reproduced in this repository (they are not ours to redistribute).
They are kept privately under `egx_data/evidence/` (ADR 0046 condition 2).
Where a number is needed to show the arithmetic, it is marked **SYNTHETIC**.*

## Result in one line

**The spurious fall is fully explained and exactly removable.** The event is a 11:10
bonus issue with ex-date **2025-12-17**, declared in an EGX filing on
**2025-12-03**. Applying the factor reproduces the observed figure to
**0.0000 percentage points**.

## 1. EGX's `price-volume-points` is a clean RAW price series

Retrieved 2026-10-09 for COMI (`isin=EGS60121C018&date=3650`): **2,405
sessions, 2016-10-10 → 2026-10-07**, 486,916 bytes, complete envelope.

It is **unadjusted**, and that is a virtue, not a defect: it is what actually
traded. Each bonus issue appears as a step on its ex-date.

| ex-date | EGX raw one-day return |
|---|---|
| 2019-02-14 | spurious double-digit fall |
| 2021-08-16 | spurious double-digit fall |
| 2022-09-22 | spurious double-digit fall |
| 2025-12-17 | spurious double-digit fall |

The last row is the event the README names. None of these are market events.
(The exact returns are withheld; see the note above.)

## 2. Every action since 2010 traces to an EGX filing

Corporate-action dates and factors cross-checked against the bonus-share
filings EGX itself published (enumerated through ESTHMR, which returns EGX's
own `egx.com.eg` disclosure URLs):

| ex-date | factor | EGX filing | lag |
|---|---|---|---|
| 2010-07-15 | ×2.00000 | 2010-07-07 | 8 days |
| 2013-12-05 | ×1.50000 | 2013-11-27 | 8 days |
| 2015-12-10 | ×1.25000 | 2015-11-25 | 15 days |
| 2019-02-14 | ×1.25000 | 2019-01-31 | 14 days |
| 2021-08-16 | ×1.33333 | 2021-08-02 | 14 days |
| 2022-09-22 | ×1.50441 | 2022-09-08 | 14 days |
| 2025-12-17 | ×1.10000 | 2025-12-03 | 14 days |

**7 of 7 traced.** The ex-date falls 8–15 days after the announcement, and
**14 days for every event since 2019** — a stable enough convention to be
worth testing on other issuers, not yet one to rely on.

## 3. The adjustment model is exact

For a bonus issue of factor *f*, the quoted price on the ex-date carries both
the genuine move and the dilution:

```
observed_raw_return = (1 + true_return) / f − 1
```

Worked example, **SYNTHETIC** returns (the factor is the real one):

| | |
|---|---|
| true return (SYNTHETIC) | −2.00% |
| factor | 1.10 |
| model prediction | 0.98 ÷ 1.10 − 1 = **−10.91%** |

Checked against the documented blocker on the real 2025-12-17 data — the
EGX raw return against the independently adjusted true return and the 1.10
factor — the model reproduces the observed raw return with a
**residual of 0.0000 pp**. (The real returns are withheld.)

Reconstructing the whole series from EGX raw ÷ cumulative future factors
removes every artificial step. The three largest falls in ten years become
those of **2020-03-15**, **2024-02-25** and **2020-03-09** — the COVID crash
and the EGP float. Economically meaningful, none of them
artefacts.

## 4. Yahoo cannot be the adjustment source — it is internally broken

This independently reproduces [ADR 0032](adr/0032-stored-provenance-and-the-split-boundary-audit.md)
on a fresh event. Yahoo applies the 2025-12-17 factor to a **seven-session
island** and leaves the rest of history alone:

| date | EGX raw | Yahoo | Yahoo ÷ EGX |
|---|---|---|---|
| 2025-12-07 | *synthetic* 100.00 | 100.00 | 1.0000 |
| 2025-12-08 | *synthetic* 101.00 | 91.82 | **0.9091** |
| … | | | 0.9091 |
| 2025-12-16 | *synthetic* 101.50 | 92.27 | **0.9091** |
| 2025-12-17 | *synthetic* 92.30 | 92.30 | 1.0000 |

**The prices above are SYNTHETIC** — invented to show the shape; only the
dates and the Yahoo ÷ EGX ratio column are real. The real EGX and Yahoo
closes are kept privately (`egx_data/evidence/`, ADR 0046 condition 2).

That **fall on 2025-12-08 is Yahoo's largest one-day fall of 2025 and is
entirely manufactured.** It is not in EGX's data and did not happen.

**Yahoo's split *ratios* are correct** — they reproduce the blocker exactly.
**Yahoo's adjusted *levels* are not.** The two must be used separately, and a
naive consumer of "Adj Close" inherits a fabricated crash.

## 5. What does NOT work: deriving actions from prices alone

Tested, because it would have removed every external dependency. **It is
unsound and must not be used.**

**Detection by price produces false positives.** Six one-day falls worse than
−8% over ten years; **two are not corporate actions at all** — 2020-03-15
(COVID) and 2024-02-25 (after the EGP float). A crash and a bonus issue look
identical in a price series.

**Even given the correct ex-date, the ratio cannot be recovered reliably.**
The genuine return on the day contaminates the implied factor:

| ex-date | snapped | truth | error |
|---|---|---|---|
| 2019-02-14 | 1.2500 | 1.25000 | 0.00% |
| 2021-08-16 | 1.3333 | 1.33333 | 0.00% |
| 2022-09-22 | 1.5000 | 1.50441 | 0.29% |
| 2025-12-17 | 1.1250 | 1.10000 | **2.27%** |

(The unsnapped implied factor, 1 ÷ (1 + raw return), is withheld: it is a
direct transform of a real price return.)

Exact on 2 of 4. A 2.27% error propagates into **every price before the
event**. And 2022's true factor of **1.50441 is not a simple fraction at
all**, so no snapping scheme recovers it.

**Conclusion: price-implied ratios are a cross-check, never a source.**

## 6. What is still missing

**The ratio needs a primary document.** Dates are settled (filings, 7/7).
Ratios currently come from Yahoo's split feed — corroborated to 0.0000 pp,
but a vendor, and this project does not build on a vendor where a primary
source exists.

**The EGX filing PDFs are unreachable.** `www.egx.com.eg` resets the
connection — over plain HTTP, and from a real headless browser
(`ERR_CONNECTION_RESET`). This is EGX's F5 appliance, already documented in
[ADR 0039](adr/0039-symbol-registry-not-a-catalog-import.md); getting past it
would mean impersonating a browser, which ADR 0026 rules out. And ADR 0026
records that EGX's terms prohibit automated collection from `egx.com.eg`
regardless of the block.

So the open item is **one specific thing**: a route to the bonus-share filing
documents whose URLs we already hold. Options, cheapest first:

1. **EGX's own disclosure text.** The `news-search` BFF endpoint returns each
   disclosure's full `content`, which may state the ratio. Whether EGX's
   terms permit collecting it is the same open question ADR 0026 raises.
2. Share-count history: shares before and after give the factor **exactly**,
   with no inference. Worth checking whether any held source carries it.
3. The ratio appears in the filing text; `packages/filings` already parses
   Arabic and English filing text, and 18/18 figures have been reconciled
   from such documents before.

Until then the honest position is: **dates primary, ratios corroborated,
provenance recorded per field** — which is what the schema already requires.

## Reproducing this

```bash
# the raw series (public, no credential)
curl 'https://beta.egx.com.eg/api/bff/egx/price-volume-points?isin=EGS60121C018&date=3650'
```
Ratios and ex-dates: `yfinance.Ticker("COMI.CA").splits`.
Filing dates: EGX bonus-share disclosures, `egx.com.eg/en/NewsDetails.aspx`.
