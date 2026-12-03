# 10 — Proof of concept: the EGP devaluations and EGX30

**2026-10-09.** Deliverable 10: one small, reproducible, end-to-end test on
real data already held, through the relationship registry. Reproduce with
`tools/relationship_poc.py`.

## Pre-registration (written before the script was run)

### Relationships tested (from `relationships.json`)

* **M1 — mechanical.** EGX30 in USD equals EGX30 in EGP translated at
  EGP/USD: `r_usd = (1 + r_egp) / (1 + r_fx) − 1`. If this fails, the data is
  wrong, not the economy.
* **C1 / C2 — causal, identified by dated policy shocks.** On and after each
  EGP devaluation, EGX30 **rises in EGP** (C1) and **falls in USD** (C2).

### Data

| | source | span |
|---|---|---|
| EGX30 EGP and USD | warehouse `silver_index_daily` (EGX BFF, CASE30 / CASE30USD) | 1998 → 2026-09-20 |
| EGP per USD | research store `macro_observations`, `EGP_PER_USD` (Yahoo, ADR 0036) | 2016-08-29 → 2026-08-28 |
| devaluation dates | research store `structural_breaks` (deduplicated) | 2016-11-03, 2022-03-21, 2022-10-27, 2023-01-11, 2024-03-06 |

### Method

* **M1:** daily over the overlap of the three series; residual =
  observed `r_usd` − translated `r_usd`. Pass if the median absolute residual
  is below 0.1 percentage points. Days where it fails are listed, not hidden —
  they reveal timing or rate-source differences between EGX and Yahoo.
* **C1/C2:** day 0 = first EGX session on or after the devaluation date.
  Cumulative index return over **[0, +5]** and **[0, +20]** sessions, in EGP
  and in USD. Also the **pre-event window [−10, −1]** — did the market move
  before the announcement? Each window's return is ranked against every
  same-length window in the two years before the event, excluding ±30
  sessions around any break (the placebo distribution).
* **Expected:** [0,+5] EGP > 0 and USD < 0 for each event.
* **n = 5.** No pooled significance beyond the sign count. A 5/5 sign match
  would have one-sided probability 1/32 ≈ 0.031 under a coin flip; anything
  less is reported as such.

### Not claimed

Price impact only. No claim about *why* beyond the stated mechanism; no
claim that a sixth devaluation would behave the same.

---

## Results — 2026-10-09

### M1 (mechanical translation): failed as registered, and the failure is the finding

| | Yahoo FX as dated | Yahoo FX one observation earlier (post-hoc diagnostic) |
|---|---|---|
| days compared | 1,939 | 1,939 |
| median absolute residual | **0.141 pp — fails** the 0.1 pp criterion | **0.061 pp — passes** |
| share within 0.1 pp | 39.4% | 66.4% |
| days with gap > 2 pp | 43 | 7 |

On every devaluation, the residual flips sign across two days. On 2024-03-06
EGX's USD index already reflects the new rate (residual −36.5 pp) while
Yahoo's FX is still flat; on 2024-03-07 Yahoo catches up with the whole float and
the residual reverses (+39.9 pp). The same pair appears in 2022 and 2023.

**Conclusion:** the identity holds; **Yahoo's EGP/USD is dated one
observation late** relative to EGX's own translation. The shift is a post-hoc
diagnostic, so it is reported as a data-alignment defect, not as a test that
passed. The 2016 float week still disagrees after the shift — EGX probably
translated at a different rate that week.

**Consequence for existing code:** `core.numeraire` USD returns (ADR 0036)
use this series as dated, so **USD returns on devaluation days are misdated
by one session** today. Logged as a defect in `01_CURRENT_STATE_AUDIT.md`.

### C1 / C2 (devaluations → EGX30): supported, n = 5

| devaluation | EGX30 EGP [0,+5] | pctile | EGX30 USD [0,+5] | pctile | EGP [0,+20] | USD [0,+20] |
|---|---|---|---|---|---|---|
| 2016-11-03 | **+25.4%** | 1.00 | **−34.3%** | 0.00 | +35.5% | −33.5% |
| 2022-03-21 | +2.4% | 0.80 | −12.2% | 0.01 | −2.3% | −16.6% |
| 2022-10-27 | +6.7% | 0.99 | −13.3% | 0.00 | +21.1% | −2.8% |
| 2023-01-11 | +3.4% | 0.88 | −3.5% | 0.12 | +13.9% | +3.3% |
| 2024-03-06 | +1.1% | 0.49 | **−35.5%** | 0.00 | −8.9% | −40.6% |

* **Registered decision:** EGP [0,+5] positive in **5 of 5**, USD [0,+5]
  negative in **5 of 5** — one-sided sign-test probability 1/32 ≈ **0.031**
  each. Both supported, at the modest strength five events allow.
* **C2 is mostly mechanical.** A 15–72% fall in the pound swamps any local
  repricing, so the USD loss follows almost by construction (M1). The
  informative quantity is **pass-through**: in the first week the EGP index
  recovered only a fraction of the currency move — +25% against a 72% float
  in 2016, **+1.1% against a 60% float in 2024**. Holders measured in dollars
  lost most of the devaluation.
* By 20 sessions the picture diverges by episode (2024: EGP −8.9%), so the
  effect is not uniform and five events cannot say why.

### Before the announcement (measured, no decision rule was registered)

| devaluation | EGX30 EGP [−10,−1] | placebo percentile |
|---|---|---|
| 2016-11-03 | +4.5% | 0.81 |
| 2022-03-21 | −1.1% | 0.33 |
| **2022-10-27** | **+7.7%** | **0.985** |
| **2023-01-11** | **+7.5%** | **0.983** |
| 2024-03-06 | +4.6% | 0.76 |

Two of five devaluations were preceded by a rise in the top 2% of comparable
windows, and four of five by a rise. This was measured, not tested — no rule
was set in advance — so it is **exploratory**. It fits *anticipation* — buying
EGP-priced equities as a hedge ahead of an expected devaluation. That
explanation, and the claim that these devaluations were widely expected, are
**context, not verified here**. It is the
kind of "before the effect" pattern OMIE exists to study, and it is now a
registered hypothesis (H5) for the next dated FX shock.

### What the proof of concept proves about the pipeline

Registry → two stores → test → evidence → registry update ran end to end on
real data, and its first output was a **defect in the project's own FX
alignment** that no unit test had caught. That is the value of testing
mechanical edges first.

## After the fix — 2026-10-09 (ADR 0047)

Yahoo bars re-dated at ingestion, store re-pulled, **the same script re-run
unchanged**:

| | before | after |
|---|---|---|
| M1 verdict (registered rule) | fail, 0.141 pp | **pass, 0.084 pp** |
| days tested | 1,939 (no Sundays) | **2,403** |
| devaluations confirmed on their seeded date | 0 of 5 (all T+1) | **5 of 5 (T+0)** |
| C1 / C2 sign counts | 5/5, 5/5 | 5/5, 5/5 |

The remaining large residuals are all in November 2016, the float month, when
EGX translated at the CBE's rate rather than the market's.
