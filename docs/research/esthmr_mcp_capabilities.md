# ESTHMR MCP: capability audit and acquisition design

**2026-11-07.** Audit of ESTHMR's MCP server (`https://esthmr.com/mcp`,
`.mcp.json`) by real requests, and the design OMIE uses to get the most
investment research from each call. Implementation: `news.mcp_intel`,
`tools/omie_acquire.py`, `/omie-acquire`. Decision: ADR 0053.

## 1. Access and limits (from ESTHMR's own instructions and guide)

* Reached only through Claude's connection (OAuth held by Claude Code).
  OMIE's Python never reads those credentials, so **every call is made by the
  agent**; code plans and records.
* **Allowance:** 300 requests and 40 different companies a day; a day that
  reaches either is extended once to 600 / 50; the owner can raise requests
  to 900 by answering two feedback questions (never answered for them).
  OMIE plans within **half** (150 / 20), leaving the rest to the owner.
* **Terms:** use answers "for the person's own questions and analysis; do not
  reproduce it in bulk". OMIE therefore stores **events** (what happened,
  when, the original's link) and a hash of each response, never the
  responses.
* Prices 15 minutes behind during a session. Answers in English or Arabic
  (`language`); company names accepted in either, tickers too.

## 2. The tools (tested 2026-11-07 unless marked)

| tool | what it returns | search / filters | paging & limits | dates & provenance | verdict |
|---|---|---|---|---|---|
| `what_moved` | latest session: EGX 30, breadth, sectors, flows by nationality, top risers/fallers (≥ EGP 1m) each with that day's filings and news count and volume vs usual | `count` 3–15, `sector` | one session only: **no date parameter**, a missed day is lost | session date; filings by title | **best single call** (16 useful/call) |
| `insider_activity` | market: each company with insider trades in a window, roles, net shares; company: each trade, with names where the form gives them | `company`, `days` ≤ 90 market / 365 company, `side`, `sort_by` | `limit` ≤ 50, `offset` | trade dates; EGX bulletins | high (11/call) |
| `upcoming_events` | ex-dates, splits, assemblies, rights issues, CBE and Fed dates, ~6 weeks ahead | `company` | none | event dates; filings | high (12/call); feeds corporate actions |
| `rates_and_macro` | CBE corridor, interbank, FX, gold, silver, oil, world indices, GDP/CPI/FDI/remittances, each move vs its 2-year record | none | — | dated, sources named (CBE, World Bank, IMF PortWatch) | medium (3/call); found a rate change OMIE lacked |
| `search_filings` | keyword search of filings since 2010: heading, short quote, kind, EGX link; plus the recent feed after the archive's end | words (AR/EN), `company`, `kind` (28 kinds), `since`, `until` | 25 a page, first 200 matches | filing date; EGX URL | high for themes and history (4/call) |
| `company_filings` | one company's filings since 2010: kind, title, EGX link, PDF link | `kind` (19), `since` | 50 a page | date; EGX URL + PDF | low count, high value: found what OMIE missed |
| `market_news` | outlet headlines (translated), outlet, time, event tag, article link | `company`, `days` ≤ 14 | 50 a page, `offset`; **no keyword search**; headlines only, no text | publish time; outlet URL | **firehose: 0 useful in 50**; use with `company` only |
| `company_checks` | one company: liquidity, volatility, latest profit, P/E vs sector, borrowings, free float, insiders, filings, events | — | one company | each with filing link | per question |
| `screen_stocks` | every company matching bounds on P/E, P/B, D/E, ROE, ROA, growth, moves, insiders, events | ~40 numeric bounds, `sector`, `sort_by` | 50 a page | as of a date | per question; holds debt/equity OMIE lacks |
| `crash_warning` | ESTHMR's EGX 30 stress model reading, history since its research ended, its record | — | — | dated | context only (their backtest) |
| `big_orders` | "whale watch": orders ≥ 10× median trade, by aggressor side | `company`, `days` ≤ 10, `side`, `min_value` | top 30 | intraday times | context only |
| `net_profit_history`, `financial_results` | net income per period since 2010, basis, unit, filing links | — | one company | filing dates | per question (*not tested*) |
| `ownership`, `company_connections` | shareholders and board; stakes, customers, suppliers, lenders from filings | `role` | one company | filing dates | per question (*not tested*) |
| `investor_flows`, `index_history`, `price_history`, `market_overview`, `sector_overview`, `todays_brief`, `month_record`, `company_snapshot`, `find_company` | market data and summaries | various | — | dated | OMIE collects most of this itself; `find_company` is free of the company allowance |
| `get_stock_research_context`, `search_research_memory` | ESTHMR community findings | — | — | dated | reading allowed; *not tested* |
| posting, voting, portfolio-change, feedback tools | write to ESTHMR | — | — | — | **never called by OMIE's acquisition** |

Not available through the MCP: article text (headlines and links only), a
news keyword search, any past session for `what_moved`, bulk export.

## 3. Retrieval strategy

1. **Layer 1, daily, ~5 calls:** `what_moved` (must: perishable),
   `insider_activity` (7 days), `upcoming_events`, `rates_and_macro`, and one
   page of `market_news`, kept only while its measured yield justifies it.
2. **Layer 2, OMIE-triggered:** `company_filings` for each top mover that
   `trader.intel` could not explain from OMIE's own data, first; then a
   weekly check of every holding, paper-portfolio and value-list company.
   Bounded by OMIE's 20 companies a day.
3. **Layer 3, selective detail:** `company_checks`, `ownership`,
   `net_profit_history` only when the agent investigates one company.
4. **Layer 4, history:** `search_filings` with words and a `kind` for a theme
   (e.g. "natural gas"), never exhaustively.

The planner (`news.mcp_intel.plan`) orders calls by priority, then by each
tool's measured useful-events-per-call.

## 4. Pilot, 2026-11-07 (10 recorded calls)

| tool | calls | new events | useful (≥ 7) | tied to the day's movers | useful/call |
|---|---|---|---|---|---|
| what_moved | 1 | 19 | 16 | 8 | 16.0 |
| upcoming_events | 1 | 14 | 12 | 2 | 12.0 |
| insider_activity | 1 | 20 | 11 | 4 | 11.0 |
| search_filings ("natural gas") | 1 | 5 | 4 | 3 | 4.0 |
| rates_and_macro | 1 | 10 | 3 | 0 | 3.0 |
| company_filings (4 unexplained movers) | 4 | 3 | 3 | 3 | 0.8 |
| market_news (one page) | 1 | 50 | 0 | 0 | 0.0 |

**Same budget, two strategies:** five pages of news ≈ 0 useful events; the
five layer-1 calls 46. **What OMIE had missed:** AMES's board-meeting
invitation on the day it rose 12.2%, SIPC's nine-month results, VLMR's
gas-supply release (VLMR is in the November paper portfolio), a CBE rate
corridor reported at 20%/21% from 2026-11-01 (OMIE's yardstick says 19%;
**not yet confirmed from the CBE**), and an ex-dividend, a stock dividend
and a 10-for-1 split due 10–12 November. OMIE's own disclosure capture
reads one page a day, which is why. IFAP and GIHD stayed unexplained by
every source.

**Not measured yet:** whether any of this improves returns. The events feed
explanations and research now; a signal built on them needs a
pre-registered test and the journal's record, like any other.

## 5. Known limits

* No article text: an outlet's headline is evidence that a story exists,
  not of what it says.
* `what_moved` cannot be backfilled: days without a run are lost.
* Filing dates from `company_filings` carry no time of day, so "before the
  close" is assumed and labelled.
* The pilot news links were stored as placeholders to keep the pilot small;
  normal runs keep the outlets' URLs.
