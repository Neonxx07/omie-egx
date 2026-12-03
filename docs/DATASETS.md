# Datasets

Status is what has actually been collected and validated, not what is
planned. `omie-warehouse data status` prints the live version from the
manifests in `egx_data/manifests/`.

| Dataset | Source | Method | Coverage | Format | Status |
|---|---|---|---|---|---|
| CASE30 index history | EGX BFF `index-since-inception` | POST | 1998-01-01 → 2026-09-20 | Parquet | **complete** (6,997 rows) |
| CASE30USD index history | EGX BFF `index-since-inception` | POST | 1998-01-01 → 2026-09-20 | Parquet | **complete** (6,991 rows) |
| Index returns | derived | DuckDB view | follows the above | view | **implemented** |
| Market watch | EGX BFF `market-watch` | GET | daily snapshot | Parquet (silver) | **collected daily since 2026-10-08** — 6 sessions to 2026-10-15 (Oct 7, 11–15); deduplicated by session (`writeTime`), not capture date; label `lastTradeDate` lags, prices current |
| Price-volume points | EGX BFF `price-volume-points` | GET | per ISIN, 2005 → | Parquet | **collected for 43 securities** (179 remaining) — close + volume only, raw/unadjusted (ADR 0045) |
| Investor statistics | EGX BFF `investor-statistics` | GET | session | — | **collected daily since 2026-10-08** — one total across shares + T-bills + bonds, **not split by instrument** (verified 2026-10-17) |
| Stock info | EGX BFF `stock-info` | GET | 263 securities, snapshot | raw JSON | **daily from 2026-10-18** — listing date, listed shares, par, P/E, yield, index flags; **one session behind**, truthfully dated (verified 2026-10-17) |
| Stock categories | EGX BFF `stock-categories` | GET | tiers A/B/C/D, SME, short-selling | raw JSON | **daily from 2026-10-18** — changes become events (`eventstudy.reference_changes`) |
| Index weights | EGX BFF `egx30-weights` | GET | current | — | **not collected** — schema verified (31 constituents, weights sum to 100) |
| News | EGX BFF `news-search` | POST | 1,940 rows reported | — | **not collected** — schema verified (16 fields) |
| News detail | EGX BFF `news-detail` | POST | — | — | **not collected — never called**, no schema |
| Financial statement announcements | EGX BFF `financial-statements-filter` | POST | **~15 rows, ~4 months** | — | **captured, not collected** — feed of announcements, figures in HTML prose, statements are PDFs |
| DirectFN market snapshot | DirectFN public `tradingData.aspx` | HTTP GET, no login | **3 registered securities of 251 rows; UNDATED (a 2025-12-31 freeze)** | Parquet | **collected, research only** — no timestamp; 2 of 3 rows internally inconsistent ([`DIRECTFN_DISCOVERY.md`](DIRECTFN_DISCOVERY.md)) |
| Mubasher financial observations | Mubasher public page | HTTP GET, no login | **3 companies × 5 periods × 5 years = 750 rows** | Parquet | **collected** — reported figures only; `unit_scale` null throughout ([`MUBASHER_PROVIDER.md`](MUBASHER_PROVIDER.md)) |
| Financial statement PDFs | EGX `/downloads/Bulletins/*.pdf` | operator fetch | **1 document, 31 pages** | — | **1 tested, 0 figures extracted** — copier scan; OCR recovers the Arabic labels but **none of the 12 figures** ([`EGX_FINANCIAL_PDF_TEST.md`](EGX_FINANCIAL_PDF_TEST.md)) |
| Gold / silver market watch | EGX BFF | GET | current | — | **not collected** — schemas verified (16 and 10 fields) |
| COMI daily bars | EODHD | REST | 242 sessions | bitemporal store | collected (separate layer) |
| EGP/USD | Yahoo + EODHD | REST | 10y | bitemporal store | collected (separate layer) |

**"Not collected" means no data has been retrieved.** The distinction from
"implemented" is deliberate — an endpoint whose parameters were read out of a
JS bundle is not a dataset, and neither is one whose response has merely been
looked at once.

Three states are now tracked separately, because conflating them is what the
2026-09-21 audit had to correct:

| state | meaning |
|---|---|
| **schema verified** | a complete response body is on disk and its fields are documented |
| **never called** | the endpoint exists in the bundle and has no response at all |
| **collected** | rows are validated and written to Parquet |

Per-endpoint evidence state:
[`EGX_ENDPOINT_INVENTORY.md`](EGX_ENDPOINT_INVENTORY.md).

## Detail on the two complete datasets

| | CASE30 | CASE30USD |
|---|---|---|
| rows | 6,997 | 6,991 |
| first / last | 1998-01-01 / 2026-09-20 | 1998-01-01 / 2026-09-20 |
| duplicate dates | 0 | 0 |
| chronological | yes | yes |
| rows with no intraday high/low | 1,823 (26%, all pre-2005-05-12) | **6,991 (100%)** |
| rows flagged `ohlc_inconsistent` | 5 | 0 |

CASE30USD has **no high/low at any point in its history**. Close and open
only. Any analysis needing intraday range must exclude it, and OMIE stores
the absence as null rather than as zero.
