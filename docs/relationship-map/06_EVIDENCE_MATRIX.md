# 06 — Evidence matrix

**Generated from [`relationships.json`](relationships.json) (as of 2026-10-09) by `tools/render_evidence_matrix.py`. Do not edit by hand.**

Each relationship's rationale, expected direction, horizon, confounders, evidence class and validation status. `data` says whether its nodes are held today: **yes** all, **part** some, **no** none.

| id | relationship | class | sign | horizon | mechanism | confounders | status | evidence / test | data |
|---|---|---|---|---|---|---|---|---|---|
| C1 | Dated EGP floats/devaluations → EGX30 (CASE30), EGP | C causal (identified) | + (nominal repricing) | 0-20 sessions | Assets reprice in a cheaper currency; foreign buyers return at a lower USD entry |  | **verified_in_omie** | EGP [0,+5] positive 5/5 devaluations (sign test p≈0.031); pass-through small: +1.1% vs a 60% float in 2024 (doc 10). | yes |
| C2 | Dated EGP floats/devaluations → EGX30 in USD (CASE30USD) | C causal (identified) | - | 0-20 sessions | Incomplete local repricing leaves USD value lower |  | **verified_in_omie** | USD [0,+5] negative 5/5 (p≈0.031); largely mechanical via M1 (doc 10). | yes |
| M1 | EGP per USD → EGX30 in USD (CASE30USD) (via EGX30 (CASE30), EGP) | M mechanical | - | same day | Translation: r_usd = (1+r_egp)/(1+r_fx) - 1. True by construction if EGX computes CASE30USD with the same rate. |  | **verified_in_omie** | Passes as registered after ADR 0047 re-dated Yahoo FX: median residual 0.084 pp over 2,403 sessions; residual outliers only in the Nov-2016 float month (EGX used the CBE rate). Before the fix it failed (0.141 pp) and exposed the dating defect (doc 10). | yes |
| M2 | Gold, USD/oz → Gold, EGP per gram (24k) (via EGP per USD) | M mechanical | + | same day | EGP/gram = USD/oz x EGP/USD / 31.1035, plus any local premium |  | **verified_in_omie** | ESTHMR 2026-10-08: USD/oz x EGP/USD / 31.1035 matched ESTHMR's quoted EGP/gram to 0.002% (figures not reproduced). One observation. | part |
| M3 | Fed total assets (QE/QT) → US net liquidity proxy = WALCL - TGA - RRP | M mechanical | + | definition | Definition of the proxy |  | **verified_in_omie** |  | no |
| S3 | Calendar & streak patterns in EGX30 → EGX30 (CASE30), EGP | S statistical | Thursday up-share +5-6 pts; up days follow up days | next session | Calendar effect; persistence likely thin-trading (stale constituents) |  | **verified_in_omie** | repeated 1998-2011 -> 2012-2026 (research/PATTERNS_FIRST_LOOK.md); 15 patterns examined | yes |
| C3 | Company results announcements → Company results announcements | C causal (identified) | pre-event leakage | sessions -10..-1 | Information leakage before scheduled results |  | **refuted_in_omie** | COMI n=31 null; 10 mid-caps n=242: 7.0% vs 7.7% placebo, p=0.68 (research/PREREG_FCA_RESULTS_MIDCAPS.md) | part |
| E1 | Fed funds effective rate → Broad USD index | E economic | + | days-months | Rate differential attracts USD demand | global growth, risk shocks | **literature** |  | no |
| E2 | US 10y real yield (TIPS) → Gold, USD/oz | S statistical | - | weeks-months | Opportunity cost of holding non-yielding gold | central-bank gold buying (weakened the link after 2022), USD | **literature** |  | no |
| E3 | Broad USD index → Gold, USD/oz | S statistical | - | days-months | Gold priced in USD |  | **literature** |  | no |
| E8 | EGP per USD → Egypt CPI incl. food (COICOP CP01) | E economic | + | 1-12 months | Exchange-rate pass-through to import prices |  | **literature** | OMIE test (PREREG_PHASE_B): cumulative 13-month pass-through +0.280 (se 0.063), t=4.49, p<0.0001, front-loaded (~5% month 0, ~5% month 1). Registered repeat check not estimable (39 parameters); unregistered sensitivity +0.285 (2010-17) and +0.296 (2018-26). | part |
| M4 | Remittances, tourism, Suez receipts → Egypt FX reserves (incl. gold) | M mechanical | + | quarter | Balance-of-payments identity: inflows not offset elsewhere accumulate as reserves |  | **literature** |  | no |
| E10 | CBE overnight corridor → EGX banks | E economic | + earnings / ? price | quarters | Net interest margin on rate-sensitive assets |  | **unverified** |  | part |
| E11 | EGP per USD → FX earners: fertilisers, petrochemicals, exporters | E economic | + (EGP earnings) | quarters | USD revenues translate into more EGP |  | **unverified** |  | part |
| E12 | EGP per USD → Import-dependent consumer/food | E economic | - (margins) | quarters | Imported input costs rise faster than prices |  | **unverified** |  | part |
| E4 | Fed funds effective rate → Foreigners' net T-bill trading (EGX) | E economic | - | weeks-months | Carry trade: higher US rates and a stronger USD reduce the appeal of Egyptian T-bills; foreigners sell | Egypt-specific risk, CBE rate moves, IMF programme news | **unverified** | gap: flows history starts 2026-10-08 | part |
| E5 | Foreigners' net T-bill trading (EGX) → EGP per USD | E economic | outflow -> EGP weaker | days-months | Portfolio outflows demand USD |  | **unverified** | gap: flows history | part |
| E6 | Brent crude → Egypt CPI incl. food (COICOP CP01) | E economic | + | 1-6 months | Fuel import costs and administered fuel-price adjustments | subsidy policy timing, FX | **unverified** | OMIE test (PREREG_PHASE_B): cumulative 7-month pass-through +0.008 (se 0.020), p=0.35 — null. Fits administered fuel prices; a smooth lag is the wrong shape. Next: event study on dated fuel-price decisions. | no |
| E7 | Wheat → Egypt CPI incl. food (COICOP CP01) | E economic | + | 1-6 months | Egypt is among the largest wheat importers; food is a large CPI weight (CP01) | bread subsidy, FX | **unverified** | OMIE test (PREREG_PHASE_B): food CPI pass-through -0.033 (se 0.061), p=0.71 — null. Fits subsidised bread; FX dominates food prices. | no |
| E9 | CBE overnight corridor → EGX30 (CASE30), EGP | E economic | - | days-months | Higher T-bill yields compete with equities; higher discount rates | inflation, FX | **unverified** |  | part |
| H1 | Egypt CPI incl. food (COICOP CP01) → Real estate developers | H hypothesis | + | months | Real assets as an inflation hedge for households |  | **unverified** |  | part |
| H2 | Gold, EGP per gram (24k) → EGX30 (CASE30), EGP | H hypothesis | - | months | Household savings shift to gold away from equities |  | **unverified** | gap: no gold EGP history held | part |
| H3 | US net liquidity proxy = WALCL - TGA - RRP → Bitcoin, USD | H hypothesis | + | weeks | Liquidity flows into risk assets; widely asserted, evidence mixed |  | **unverified** |  | no |
| H4 | Bitcoin, USD → Foreigners' net share trading (EGX) | H hypothesis | + | weeks | Shared global risk appetite. Weak a priori: EGX foreign investors are mostly EM institutions |  | **unverified** |  | no |
| H5 | Dated EGP floats/devaluations → EGX30 (CASE30), EGP | H hypothesis | + before the event | sessions -10..-1 | Anticipation: investors buy EGP equities as a currency hedge ahead of an expected devaluation |  | **unverified** | Exploratory, not pre-registered: 4/5 pre-windows positive, 2/5 above the 98th placebo percentile (2022-10, 2023-01) (doc 10). Test on the next dated FX shock. | yes |
| S1 | Stablecoin supply, USD → Bitcoin, USD | S statistical | + | weeks | Stablecoins as crypto settlement liquidity |  | **unverified** |  | no |
| S2 | Emerging-market equities (EEM proxy) → EGX30 in USD (CASE30USD) | S statistical | + | same day-weeks | Common EM factor; expected weak for a frontier market |  | **unverified** |  | part |

## Summary

27 relationships: **6** verified_in_omie, **1** refuted_in_omie, **5** literature, **15** unverified.

Verification order is set by `09_ROADMAP.md`, not by which arrows look most interesting.
