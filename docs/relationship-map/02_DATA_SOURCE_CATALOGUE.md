# 02 — Data source catalogue

**2026-10-09.** Deliverable 2. Free sources only (owner constraint). Each row
was checked on this date by a request to the source or by reading its terms;
the evidence column says which. **[v]** verified by live request ·
**[t]** terms read · **[u]** unverified — stated, not checked.

Ranked by value to the relationship map × cleanliness of access.

## Tier 1 — official, free, automatable, fit the point-in-time store

| # | source | what it gives | access | cost / licence | lag | evidence |
|---|---|---|---|---|---|---|
| 1 | **IMF SDMX API** `api.imf.org/external/sdmx/2.1/` | **Egypt**: monthly CPI by COICOP group (headline 14.5% y/y Aug-2026), EGP/USD & EGP/EUR end-period and average (51.09, Jul-2026), reserves incl. FX ($35.6B) and gold ($17.1B), interest rates (`MFS_IR`), CBE balance sheet (`MFS_CBS`), money (`MFS_MA`), BoP (remittances, tourism), trade, commodity prices (`PCPS`), WEO. **223 dataflows, many as dated vintages** (`CPI_2026_MAY_VINTAGE`) | no key; SDMX 2.1/3.0 | free; IMF copyright & usage terms (attribution) **[u]** | ~1–2 months | **[v]** live queries for EGY CPI, ER, IL |
| 2 | **FRED API** `api.stlouisfed.org/fred/` (+ ALFRED vintages) | US liquidity: `WALCL` (Fed assets, $6.75T 2026-10-07), `RRPONTSYD`, `WTREGEN`, `M2SL`, `FEDFUNDS`; yields `DGS*`, real `DFII*`, breakevens; USD index `DTWEXBGS`; Brent/WTI/Henry Hub mirrors; `CBBTCUSD` | free key (`FRED_API_KEY`, not set) | free; **personal use**; third-party series need owner permission beyond that — e.g. Coinbase "reproduction … prohibited" | days (H.4.1: Thursday for Wednesday) | **[t]** terms; **[v]** WALCL, CBBTCUSD pages |
| 3 | **EIA API v2** | Brent, WTI, Henry Hub spot (daily), fuel prices | free key | **public domain** (US government), attribution | 1–2 days | **[t]** |
| 4 | **World Bank Pink Sheet** | monthly commodity prices since 1960: oil, natural gas incl. LNG, **gold, silver, platinum**, wheat, fertilisers | Excel download, monthly | World Bank data terms; CC BY 4.0 typical **[u]** | ~1 month | **[t]** page; licence not confirmed on the dataset page |
| 5 | **BIS SDMX API** `stats.bis.org/api/` | global policy rates, effective exchange rates, credit, debt securities | no key | free, attribution; no investment advice | varies | **[t]**; **[v] no Egypt** in policy rates or effective exchange rates |
| 6 | **DefiLlama** `stablecoins.llama.fi` | **stablecoin supply** daily since 2017-11 ($311.6B on 2026-10-08) | no key | terms **[u]** | ~1 day | **[v]** |

## Tier 2 — usable with conditions

| # | source | gives | condition | evidence |
|---|---|---|---|---|
| 7 | **EGX BFF** | prices (to 2005), universe, flows (from 2026-10-08), disclosures | ADR 0046: private, a block ends collection, ~25 requests/run tolerated | **[v]** |
| 8 | **Yahoo (yfinance)** | 25 y daily prices incl. global indices, gold futures, EM ETFs, BTC; corporate actions | terms not satisfied (`data-sources/yahoo.md`): never commit/display; adjusted levels defective (ADR 0045) | **[v]** |
| 9 | **ESTHMR (MCP)** | CBE corridor & decisions, FX reference rates, gold in EGP/gram, Suez traffic, insider trades, filings index | per-request research use, ≤40 companies/day, no bulk reproduction | **[v]** |
| 10 | **CoinGecko** free tier | BTC/ETH/market cap | **1 year history only**, 10k calls/month, attribution | **[t]** |
| 11 | **Binance public API** | perpetual **funding rates**, history | no key; terms **[u]** | **[v]** endpoint |

## Tier 3 — blocked or unsuitable

| source | why |
|---|---|
| **CBE website** (`cbe.org.eg`) | **"Request Rejected"** — the F5 appliance also guarding EGX. Under ADR 0046's principle a block is not worked around. CBE data comes via IMF (monthly) or ESTHMR (current). **[v]** |
| **CAPMAS** (`capmas.gov.eg`) | reachable; a JavaScript application — data access path not yet established. **[v]** reachability only |
| `www.egx.com.eg` | F5 reset (ADR 0039) |
| LBMA / WGC direct | terms unconfirmed in project docs; no verified free endpoint |
| EODHD fundamentals, MSCI, CDS, Eurobond yields | paid |
| LBMA gold on FRED | believed removed from FRED in 2022 **[u]** — fetch failed on 2026-10-09 |

## Coverage of the brief's categories

| category | free source that covers it | gap |
|---|---|---|
| precious metals | World Bank (monthly), IMF PCPS (monthly), Yahoo futures (daily, conditional), ESTHMR gold EGP/gram (current) | **no clean daily official gold series** |
| energy | EIA (daily, public domain), World Bank (monthly) | Egypt's own fuel prices |
| FX | IMF (monthly official), Yahoo (daily, conditional, 10 y held) | daily **official** CBE rate |
| rates & policy | FRED (US), IMF `MFS_IR` (Egypt), ESTHMR (CBE current) | CBE decision history as dated events |
| liquidity | FRED H.4.1, IMF `MFS_CBS`/`MFS_MA` | — |
| crypto | DefiLlama, Binance, FRED BTC (private use) | long free price history with clean terms |
| global equities | Yahoo (conditional) | licensed index data |
| EGX | EGX BFF, warehouse | 179 stocks unfetched; flows history |
| Egypt macro | IMF (CPI, reserves, BoP, trade), World Bank WDI annual | tourism/Suez monthly official (PortWatch unverified) |

## Integration fit

FRED and IMF both publish **vintages**, which map directly onto
`core.store.BitemporalStore` (`knowledge_date`). Point-in-time is free for
those two, and they cover most of the macro side. EIA, World Bank, BIS and
DefiLlama do not publish vintages; for them `knowledge_date` = retrieval date,
with the publication lag recorded per series so tests can lag conservatively.
