# Cost model check: what a round trip on EGX costs, by size and liquidity (2026-12-07)

Made by `tools/omie_cost_table.py` (rerun any day). Past results (S19–S22, B2-VQ, C3) keep the
costs they were registered with; this table governs **new** registrations only, and every new
test reports all three scenarios.

## Table (last 60 sessions held, 207 stocks)

| liquidity band | stocks | est. spread | median traded/day | order EGP | fees | optimistic | realistic | conservative |
|---|---|---|---|---|---|---|---|---|
| 30 most traded | 30 | 0.98% | EGP 92.8m | 1,000 | 0.94% | 0.94% | 1.50% | 1.99% |
| 30 most traded | 30 | 0.98% | EGP 92.8m | 5,000 | 0.46% | 0.46% | 1.10% | 1.59% |
| 30 most traded | 30 | 0.98% | EGP 92.8m | 10,000 | 0.40% | 0.40% | 1.10% | 1.59% |
| 30 most traded | 30 | 0.98% | EGP 92.8m | 25,000 | 0.37% | 0.37% | 1.19% | 1.68% |
| 30 most traded | 30 | 0.98% | EGP 92.8m | 50,000 | 0.36% | 0.36% | 1.31% | 1.81% |
| 30 most traded | 30 | 0.98% | EGP 92.8m | 100,000 | 0.35% | 0.35% | 1.50% | 1.99% |
| next 70 | 70 | 1.04% | EGP 27.0m | 1,000 | 0.94% | 0.94% | 1.58% | 2.10% |
| next 70 | 70 | 1.04% | EGP 27.0m | 5,000 | 0.46% | 0.46% | 1.25% | 1.77% |
| next 70 | 70 | 1.04% | EGP 27.0m | 10,000 | 0.40% | 0.40% | 1.31% | 1.82% |
| next 70 | 70 | 1.04% | EGP 27.0m | 25,000 | 0.37% | 0.37% | 1.49% | 2.01% |
| next 70 | 70 | 1.04% | EGP 27.0m | 50,000 | 0.36% | 0.36% | 1.74% | 2.26% |
| next 70 | 70 | 1.04% | EGP 27.0m | 100,000 | 0.35% | 0.35% | 2.09% | 2.61% |
| the rest | 107 | 1.16% | EGP 5.8m | 1,000 | 0.94% | 0.94% | 1.78% | 2.37% |
| the rest | 107 | 1.16% | EGP 5.8m | 5,000 | 0.46% | 0.46% | 1.63% | 2.21% |
| the rest | 107 | 1.16% | EGP 5.8m | 10,000 | 0.40% | 0.40% | 1.81% | 2.39% |
| the rest | 107 | 1.16% | EGP 5.8m | 25,000 | 0.37% | 0.37% | 2.26% | 2.84% |
| the rest | 107 | 1.16% | EGP 5.8m | 50,000 | 0.36% | 0.36% | 2.79% | 3.37% |
| the rest | 107 | 1.16% | EGP 5.8m | 100,000 | 0.35% | 0.35% | 3.56% | 4.14% |

* **Fees** (broker 0.1% + EGP 2, EGX and MCDR 0.01% each, FRA 0.005% with an EGP 1 floor,
  stamp duty 0.05% a side under Law 153/2026): 0.94% for a round trip at EGP 1,000, 0.40% at
  EGP 10,000, 0.35% at EGP 100,000. Small orders are dear because of the fixed EGP 2 and EGP 1.
* **Spread** is an estimate (Corwin–Schultz on daily highs and lows): about 1% for every band,
  barely lower for the most traded stocks. Real quoted spreads on EGX's most traded stocks are
  far narrower than that (COMI's tick is a hundredth of a pound on a ~128 pound price), so the
  estimator mostly measures daily volatility, not the spread. **Not verified:** OMIE holds no
  quotes; the owner's real broker fills, or a bid/ask snapshot from EGX's market watch, would
  measure it.
* **Impact** (addendum 2: 0.1 × √(order ÷ daily value traded)) is likely high for small orders;
  the common σ·√(Q/V) form with a ~2% daily volatility gives about a fifth of it.

## What it means

* S19–S22 charged the conservative column at EGP 1,000 (about 1.85–2.0%). For orders of
  EGP 10,000 in the 100 most traded stocks, the realistic round trip is about **1.1–1.3%**,
  and possibly much lower if spreads are as narrow as the tick size suggests.
* None of the failed tests passes with the realistic column (S22's gross +0.98% is still under
  1.1%); re-scoring them would be a new test anyway. The point is for the next registrations:
  order size and liquidity are stated, and all three scenarios are reported.
* The cheapest real improvement: measure the spread (quotes or real fills) instead of estimating it.
