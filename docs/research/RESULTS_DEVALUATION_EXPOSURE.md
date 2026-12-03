# Results: company exposure at the EGP devaluations

**Run 2026-10-17** by `tools/devaluation_exposure.py`, exactly as registered
in [`PREREG_DEVALUATION_EXPOSURE.md`](PREREG_DEVALUATION_EXPOSURE.md). 31
securities, 5 devaluations, 948 usable placebo dates (189 groups of 5 for
H3), 17 security-events excluded under the registered rules (short history
or missing prices). Bonferroni α = 0.0167 per test.

Per-company values are kept privately (`egx_data/research/`, ADR 0046);
this page reports only the registered statistics.

## Registered result

| test | statistic | p | verdict at α = 0.0167 |
|---|---|---|---|
| **H1** devaluations spread companies apart | Fisher over 5 events | **0.0038** | rejects the null — **but see the data defect below** |
| **H2** reactions repeat across devaluations | Spearman ρ = −0.03, n = 29 | 0.57 | **no persistence** |
| **H3** prices moved before the event | mean CAR[−5,−1] = −0.9%, n = 138 | 0.56 | **no pre-event movement** |

H1 per event, as percentiles of placebo dispersion: 2016-11-03 p = 0.044;
2022-03-21 p = 0.003; 2022-10-27 p = 0.19; 2023-01-11 p = 0.60;
2024-03-06 p = 0.15.

## A data defect found after the run

The 2022-03-21 dispersion is driven by **one** security-event: COSG's
six-session "reaction", more than three times larger than any other
company's that day (value kept privately). Its filings (via ESTHMR, read-only) show a
**rights issue at 0.10 EGP** with entitlement ending 20 March 2022 (EGX filing
NewsID 220619): 2022-03-21 was its **ex-rights day**, which coincided with
the devaluation. The corporate-actions ledger is built from splits and
dividends and **does not record rights issues**, so the mechanical ex-rights
drop entered the adjusted prices as a return.

## Superseded: a one-off exclusion (2026-10-17)

On 2026-10-17 the COSG security-event alone was excluded as an unregistered
robustness check (H1 p = 0.054). That COSG-specific exclusion is **withdrawn**
and replaced by the general correction below.

## Corrected data, registered method — 2026-10-18

**What changed in the data, not the method.** `warehouse.corporate_actions`
now (a) applies documented actions from issuers' filings (two 10-for-1
splits missing from the Yahoo feed: GPIM 2023-10-03, SNFC 2021-05-25), and
(b) quarantines every unexplained one-session move above |log r| = 0.25 and
every documented action without a factor (COSG's 2022-03-21 rights issue).
A quarantined session is dropped from estimation, and any reaction or
pre-event window containing one is excluded — **on event and placebo dates
alike**. 86 sessions were quarantined across the 43 securities, 48 of them
in 2008 (17 securities break on 2008-10-26 with no matching volume change:
a discontinuity in the source series, not a corporate action).

| test | ORIGINAL (2026-10-17) | CORRECTED (2026-10-18) | verdict at α = 0.0167 |
|---|---|---|---|
| **H1** dispersion vs placebo | Fisher p = 0.0038 | **p = 0.074** | **not significant** |
| **H2** persistence, early vs late | ρ = −0.03, p = 0.57 | **ρ = +0.11, p = 0.29** (n = 29) | no persistence |
| **H3** pre-event drift | −0.9%, p = 0.56 | **−1.1%, p = 0.50** (n = 138) | no pre-event movement |

H1 per event, corrected (n, placebo percentile p): 2016-11-03 (23, 0.042);
2022-03-21 (27, 0.15); 2022-10-27 (29, 0.47); 2023-01-11 (29, 0.58);
2024-03-06 (29, 0.12). 946 placebo dates, 189 groups for H3, 18
security-events excluded.

The original output is kept privately
(`egx_data/research/devaluation_exposure_ORIGINAL_2026-10-17.json`).

## What this says

* **Measured:** on these 31 companies, a company's reaction to one
  devaluation **did not predict its reaction to later ones** (H2: ρ = −0.03
  original, +0.11 corrected; neither near significance).
  Treating a stock as an "FX winner" because it rose at one devaluation is
  not supported by this sample.
* **Measured:** no pooled drift in the five sessions before the
  devaluations (H3). This is weak evidence — 5 events — not proof that no
  one knew.
* **Not established:** that devaluations differentiate companies more than
  ordinary days (H1). The registered rejection rested on a data defect;
  on corrected data p = 0.074.
* **Hypothesis, untested here:** exposure may be real but change between
  regimes (a company's FX debt and export share change over 8 years). That
  needs fundamentals (filing extraction, roadmap F), not prices.

## Consequences

1. **Data integrity — done 2026-10-18:** documented actions and the
   quarantine are now part of the price build, and every study must pass the
   quarantine to `event_car` (events and placebos). Still open: two large
   unexplained moves checked against filings found nothing (IEEC 2024-03-25,
   POUL 2026-09-27) and stay quarantined; the 2008 break is unexplained.
2. The engine (`eventstudy.exposure`) is reusable for any registered
   market-wide event set (CBE rate decisions, fuel-price changes).
