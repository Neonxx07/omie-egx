# 07 — Data gap analysis

**2026-10-09.** Deliverable 7. For each important relationship: what is
missing to test it, where it would come from (doc 02), and what it costs.
All routes listed are free.

| relationship | missing | free route | effort | blocks |
|---|---|---|---|---|
| **M1** USD translation of EGX30 | nothing — both indices and USD/EGP held | — | none | — (PoC, doc 10) |
| **C1/C2** devaluations → EGX30 | nothing for the index; dates are seeded | — | none | — (PoC) |
| **E4/E5** Fed → foreign T-bill flows → EGP | **flow history** (held from 2026-10-08 only; ESTHMR ~26–60 sessions); Fed series | daily capture accumulates; FRED (free key) | wait + key | needs **≥ 1 year** of flows before a test means anything |
| **E6/E7/E8** oil, wheat, FX → Egypt CPI | Egypt CPI; Brent; wheat | IMF CPI (no key), EIA (free key), World Bank monthly | small: two adapters | — |
| **E2/E3** real yields, USD → gold | gold daily; DFII10; DTWEXBGS | FRED (key); gold monthly from World Bank; daily gold only via Yahoo (conditional) | small | daily official gold series |
| **E9/E10** CBE rate → EGX, banks | **CBE decision history as dated events** | IMF `MFS_IR` (monthly levels); decision dates from ESTHMR `rate_decision_record` (research use) | small–medium | CBE site blocked; dates must be assembled |
| **E11/E12** FX → exporters / importers | **sector and company classification**; adjusted prices for the relevant names | sectors from `silver_securities`; prices for 179 more securities (ADR 0046, ~25/run) | medium: about a week of polite collection | — |
| **fundamental exposures** (FX revenue, FX debt, energy cost) | **filing table extraction** | filings route proven (18/18), extraction not built | **large** — the project's top open item | Arabic text order |
| **H2** gold EGP → equities | gold EGP history | derive from gold USD × USD/EGP (M2 verified to 0.002%) | small once gold is held | — |
| **H3/S1** liquidity, stablecoins → BTC | BTC history with clean terms | DefiLlama (stablecoins, free); BTC via FRED is private-use only | small | licence terms for any publication |
| **S2** EM equities → EGX30 USD | EEM history | Yahoo (conditional) | small | — |
| **C3** results leakage | — tested, refuted for scheduled results | — | — | next: **unscheduled** events need disclosure history |

## Structural gaps (not tied to one edge)

1. **Survivorship.** The universe is today's listing (ADR 0041). Every
   cross-company result inherits the bias until observations span the study
   period.
2. **Thin trading.** Many EGX names trade intermittently; any lagged
   correlation on them is suspect until Dimson-corrected.
3. **Official daily FX.** The 10-year daily series is Yahoo's; the official
   CBE rate is monthly via IMF only.
4. **Publication timestamps.** FRED and IMF carry vintages; EIA, World Bank,
   BIS and DefiLlama do not, so their lags must be set conservatively by hand.
