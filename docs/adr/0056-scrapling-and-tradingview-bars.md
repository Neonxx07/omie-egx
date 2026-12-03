# 56. Scrapling for scraping, egxpy's TradingView bars as a library

Date: 2026-11-17

## Status

Accepted by the repository owner (2026-11-17: "implement scrapling so we can scrape and
scan data easily, as well as egxpy"). Follows ADR 0055.

## Decision

1. **Scrapling 0.5.1** (BSD-3-Clause, with its browser fetchers) is a dependency of
   `omie-egx`. `egxdata.scrape` wraps it in three modes: `http` (no browser), `browser`
   (headless Chromium, images/fonts/media dropped) and `stealth` (anti-detection options
   and Cloudflare solving). CLI: `tools/omie_scrape.py`.
2. **egxpy's data, not egxpy's code.** egxpy is a thin layer over `tvDatafeed`
   (TradingView, MIT; pinned to commit e6f6aaa). Its code waits forever
   (`timeout=-1`), retries 20 times, hides every error and imports Streamlit and Plotly,
   which breaks the device rule (AGENTS.md rule 9); the original repository is gone.
   `egxdata.tradingview` keeps egxpy's function names (`get_OHLCV_data`, `get_EGXdata`,
   `get_EGX_intraday_data`) on `tvDatafeed`, with a 30 s deadline per symbol, the socket
   always closed, failed tickers named and skipped, polars output. CLI:
   `tools/omie_tradingview.py`. The older warehouse adapter (`egxdata.adapters.tradingview`,
   owner decision 2026-11-14) and its trial are unchanged.
3. **Licence gate.** Scrapling needs `tld`, offered as "MPL-1.1 OR GPL-2.0-only OR
   LGPL-2.1-or-later". The gate now lets a named package pass on an elected alternative
   (`ELECTED_ALTERNATIVE`; tld → MPL-1.1, exact expression pinned). The parser also strips
   grouping brackets (`orjson`: "MPL-2.0 AND (Apache-2.0 OR MIT)").
4. **Bounded.** Every fetch has a time limit, pages are 3 s apart, at most 50 per run, the
   browser closes after each page, tools run at low priority.

## Consequences

Install with `uv sync --all-packages --all-extras`; plain `--all-packages` uninstalls the
OCR extra. Scraped pages go to `egx_data/raw/scrape/`, TradingView bars to
`egx_data/raw/tradingview/`; neither feeds a registered result until a registered rule
says so (ADR 0054).
