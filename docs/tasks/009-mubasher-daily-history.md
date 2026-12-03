# Task 009 — Mubasher overview page: daily history, market value, share snapshot

The owner's capture (tasks 007/008) visits each company's **financial-statements** page.
The company's **overview** page loads more data we need. Teach the capture to visit that
page too, under the same fixed limits, and load two of its answers into tables. You never
read `egx_data/`; tests use made-up files in `tmp_path`.

## Facts from a one-off look at COMI (2026-11-14), for the formats below

* Overview page: `https://english.mubasher.info/markets/EGX/stocks/{ticker}/overview`
* Daily history answer: `https://english.mubasher.info/api/v1/tadawuly/companyPrices/chartData?symbol=COMI`
  `{"data": [ {row}, ... ]}`, about 1,900 rows from 2019-01-02. A row's keys:
  `time` (Unix **seconds**, UTC midnight of the session), `open`, `highPrice`, `lowPrice`,
  `closePrice`, `vwap`, `volume`, `turnover`, `marketTotalCapital`, `numberOfTrades`,
  `cashInTurnover`, `cashOutTurnover`, `totalBidQuantity`, `totalAskQuantity`,
  `previousClose` (others may exist; ignore them). Numbers are JSON numbers; any may be null.
* Share snapshot answer: `.../api/v1/tadawuly/companyProfiles/13337/overview/information`
  `{"data": {"outstandingShares": "3405139100.0", "freeFloatShares": "2023462528.0",
  "freeFloatPercentage": "59.42378", "exDividendDate": "16-Jun-2026", "dividend": "5.95207",
  "dividendYield": null}}` — numbers as **strings**; any may be null or "".
* **Mubasher back-adjusts old prices** after bonus shares: on 2025-08-28 our own EGX close
  for COMI was 97.13 and Mubasher's was 88.3. So the history is *not* raw prices. Store it
  as Mubasher gives it; never treat it as raw. The ratio our-close ÷ their-close per day is
  itself useful (it steps on corporate-action dates) — §4 measures it.

## 1. `packages/egx/src/egxdata/mubasher_capture.py`

* `PAGES = {"statements": ".../{ticker}/financial-statements", "overview": ".../{ticker}/overview"}`
  (full URLs). Keep `PAGE_URL` equal to `PAGES["statements"]`.
* `should_capture(url)`: true for the existing `API_MARK` paths, **plus** a path containing
  `/api/v1/tadawuly/companyPrices/chartData`, **plus** a path that contains
  `/api/v1/tadawuly/companyProfiles/` **and** ends with `/overview/information`. Nothing
  else (not news, not notifications, not other companyProfiles paths). Still path only.
* `endpoint_name(url)`: as today for `API_MARK` paths; `"chartData"` and `"information"`
  for the two new ones.
* `archive_response(..., page: str = "statements")`: write `"page": page` into the index line.
* `plan(..., page: str = "statements")`: "recently captured" is per (ticker, page). An index
  line with no `page` key counts as `"statements"`.
* Limits are unchanged and apply per page visit: `PACE_SECONDS` between **every** page
  visit, `MAX_PER_RUN` visits per run, a `stop_reason` page is logged and skipped.

## 2. `tools/omie_mubasher_capture.py`

* `run --page {statements,overview}` (default `statements`) selects the page URL from
  `PAGES`, passes `page` to `plan` and `archive_response`. Both the `--brave` path and the
  persistent-profile path. Nothing else changes.

## 3. `tools/omie_mubasher_load_daily.py` (new)

`load_daily(root: Path, *, isin_by_ticker: Mapping[str, str], now: datetime) -> dict[str, Any]`
reads `root/"raw"/"mubasher_api"/"index.jsonl"`; files are found as in task 008
(`TICKER/` + name ending `_{sha256[:12]}.json.gz`).

* `chartData` lines → table `root/"silver"/"mubasher_daily"/"mubasher_daily.parquet"`, columns:
  `isin, ticker, trade_date (date), open, high, low, close, vwap, volume, turnover, trades,
  market_cap, cash_in_turnover, cash_out_turnover, total_bid_qty, total_ask_qty,
  previous_close, implied_shares, file_sha256, captured_at`.
  `implied_shares = market_cap / close` when both are > 0, else null. Because Mubasher
  rewrites old prices, **the newest capture of a ticker replaces all of that ticker's rows**
  (not a merge). An older capture than what the table holds changes nothing.
* `information` lines → `root/"silver"/"mubasher_share_snapshots"/"mubasher_share_snapshots.parquet"`:
  `isin, ticker, captured_at, outstanding_shares, free_float_shares, free_float_pct,
  ex_dividend_date (date, %d-%b-%Y), dividend, file_sha256`. Append; skip a sha256 already present.
* Unknown ticker → `unknown_tickers`, nothing added. Unreadable file → `errors[file] = message`.
* Atomic writes (tmp + replace). Return
  `{"daily_tickers": n, "daily_rows": n, "snapshots_added": n, "skipped": n, "unknown_tickers": [...], "errors": {...}}`.
* `main()`: root `egx_data`, `isin_by_ticker` as `tools/omie_mubasher_load_api.py` builds
  it; print the summary. No network.

## 4. `tools/omie_mubasher_check_daily.py` (new) — is Mubasher's history usable?

`compare(mub: pl.DataFrame, raw: pl.DataFrame) -> pl.DataFrame` (pure; tests call it):
`mub` has `isin, trade_date, close, implied_shares`; `raw` has `isin, trade_date, close`
(our EGX prices). Inner join on (isin, trade_date) where both closes > 0;
`factor = raw.close / mub.close`. Per isin return one row:
`isin, overlap_days, same_days` (|factor − 1| ≤ 0.005), `first_overlap, last_overlap,
factor_steps` (number of consecutive overlapping days where factor changes by more than
0.01 relative), `last_factor`, `implied_shares_steps` (consecutive days in `mub` where
implied_shares changes by more than 0.01 relative).

`main()` reads `egx_data/silver/mubasher_daily/mubasher_daily.parquet` and
`egx_data/silver/daily_prices/daily_prices.parquet` (`isin, trade_date, close`), prints the
table and totals. No network.

## 5. `scripts/mubasher-overnight`

Inside each run: first `run --brave --page statements`; if its output says
"Nothing to visit", run `run --brave --page overview` instead. After every capture run
both loaders (`omie_mubasher_load_api.py`, then `omie_mubasher_load_daily.py`). DONE only
when the overview run also says "Nothing to visit". A non-zero exit still stops for good.
Nothing else changes (pace, gap, MAX_RUNS, headless Brave start/stop).

## 6. Tests (made-up data only)

`packages/egx/tests/test_mubasher_capture.py` (add to it):
1. `should_capture`: chartData yes; `.../companyProfiles/13337/overview/information` yes;
   `.../companyProfiles/13337/fairValues?...` no; `.../news/all/...` no; existing cases still pass.
2. `endpoint_name` gives `chartData` / `information`.
3. `plan` per page: a ticker captured yesterday for `statements` is still planned for
   `overview`; an old index line without `page` counts as statements.
4. `archive_response(..., page="overview")` writes `page` in the index.

`tests/test_mubasher_load_daily.py`:
5. A chartData file with 3 rows (one with null `marketTotalCapital`) → 3 rows, right
   dates from Unix seconds, `implied_shares` computed or null.
6. A newer capture of the same ticker with 2 rows replaces the 3; an older one changes nothing.
7. An information file → one snapshot row with parsed numbers and date; loading twice adds nothing.
8. Unknown ticker reported, nothing added.

`tests/test_mubasher_check_daily.py`:
9. `compare` on made-up rows: equal closes → `same_days` = overlap; a series where the
   factor goes from 1.0 to 1.1 on one day → `factor_steps` = 1, `last_factor` 1.1.

## Acceptance

```
.venv/bin/python -m pytest packages/egx/tests/test_mubasher_capture.py tests/test_mubasher_load_daily.py tests/test_mubasher_check_daily.py tests/test_mubasher_load_api.py packages/egx/tests/test_mubasher_api.py -q
.venv/bin/python -m mypy
```
Never run the tools or the script.
