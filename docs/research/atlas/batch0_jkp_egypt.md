# Batch 0 (pre-registered 2026-10-30, before running): do the world's replicated factors hold in Egypt?

**Data:** Jensen, Kelly & Pedersen Global Factor Data, Egypt (`egy`).
* 144 signed long-short factors, capped value-weighted, monthly,
  1997-04 → 2025-12.
* Built by an independent team from the whole Egyptian market, delisted
  firms included.
* Licence CC BY-NC 4.0: private use with attribution; the data is never
  committed (`egx_data/external/jkp/`).
* Themes follow JKP's documentation, Table 9 (13 clusters; 2 factors
  unassigned by the parser and left so).

**Fixed rules:**
* Two halves: 1997-2012 and 2013-2025.
* Mean monthly return with a Newey-West t, 6 lags.
* Benjamini–Hochberg across all 144 factors at q ≤ 0.05.
* Harvey–Liu–Zhu hurdle t ≥ 3.

**Verdicts:**

| verdict | rule |
|---|---|
| holds | full-sample t ≥ 3 and positive in both halves |
| supported | q ≤ 0.05 and positive in both halves |
| weak | positive in both halves, not significant |
| unstable | positive overall, sign flips between halves |
| fails | negative overall |
| too short | under 60 months |

Themes: JKP's method (equal-weight the signed factors in a cluster each
month), with the same statistics.

**What this can and cannot show:**
* It shows whether a factor *existed* in Egyptian returns, gross of costs,
  as a long-short portfolio.
* It does **not** show a tradable long-only edge for an EGX investor:
  * no short selling for most stocks;
  * costs;
  * the market is thin.
* Atlas class effect: "holds" or "supported" raises a hypothesis to
  **Promising (Egypt factor evidence)**. **Proven** still requires OMIE's own
  out-of-sample, net-of-cost, long-only test and the live journal
  (ADR 0050).

Run: `.venv/bin/python tools/jkp_egypt.py` → `egx_data/research/jkp_egypt.json`.
