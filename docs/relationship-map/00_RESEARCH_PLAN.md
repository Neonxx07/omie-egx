# 00 — Research plan: the OMIE relationship map

**2026-10-09.** How the ten deliverables of the relationship-mapping brief
will be produced, and the rules that keep them honest. Read with
`01_CURRENT_STATE_AUDIT.md`.

## Principle

A small number of well-validated relationships beats a large web of
correlations. Every arrow in the map carries: traceable data, a documented
mechanism, a validation method, an evidence class, and an uncertainty. An
arrow without evidence is drawn and labelled **unverified**, not omitted and
not promoted.

Evidence classes (the brief's five):

| class | meaning | example |
|---|---|---|
| **M** mechanical / accounting | true by construction | EGX30 in USD = EGX30 in EGP ÷ USD/EGP |
| **E** economic transmission | a documented mechanism, sign known a priori | oil price → Egypt's fuel import bill |
| **S** statistical association | measured co-movement, no causal claim | rolling correlation |
| **C** causal, identified | credible identification (event study around a dated shock, natural experiment) | returns around a CBE devaluation date |
| **H** hypothesis | plausible, untested | BTC risk appetite → EGX foreign flows |

## Sequence

1. **Audit** — done (`01`).
2. **Data source catalogue** — official sources first (FRED/ALFRED, IMF,
   World Bank, BIS, EIA, ECB, WGC, CBE, CAPMAS, EGX), each verified for
   endpoint, coverage, frequency, publication lag, auth, cost, licence,
   redistribution, and fit with the point-in-time store. Free sources only.
3. **GitHub / library research** — OpenBB, Qlib, FinBERT and alternatives,
   each checked on its actual repository: licence against the gate, Python
   compatibility, maintenance, dependency weight against the lightness
   budget. Verdict per item: adopt, borrow, reference, or reject.
4. **Taxonomy** — entities, variables, mechanisms; machine-readable.
5. **Spider blueprint** — graph schema as **tables in DuckDB** (nodes,
   edges, evidence), plus a readable diagram. No graph database unless
   evidence demands one.
6. **Evidence matrix** — every edge: rationale, expected sign, horizon,
   confounders, evidence class, validation status.
7. **Data gaps** — per important edge, what is missing to test it.
8. **Architecture** — how nodes/edges/evidence, macro series and company
   exposures fit the existing store + warehouse, without disruption.
9. **Roadmap** — ordered by information value × feasibility × cost (zero).
10. **Proof of concept** — one end-to-end, reproducible relationship test on
    data already held. Candidate: **USD/EGP devaluation dates → EGX30 in EGP
    vs USD** — six dated, documented shocks (the store's structural breaks),
    28 years of index data and 10 years of FX are on disk; the numeraire
    module and event-study engine exist.

## Rules for every statistical claim

* **Returns, not levels** for association tests; levels only inside
  cointegration tests that say so.
* **Publication time, not reference date.** A US Thursday release first
  reaches EGX on Sunday. FRED vintages (`realtime_start`) are used.
* **EGX calendar** from observed sessions; no interpolation across the six
  structural breaks.
* **Thin trading** handled with the existing Dimson / Scholes-Williams
  machinery; lead-lag findings on illiquid names are suspect by default.
* **Out-of-sample**: discover on one period, confirm on another; walk-forward
  where a model is fitted.
* **Every test counted** in the trial log; significance reported after
  Harvey–Liu–Zhu / Bonferroni as appropriate, with n, effect size and
  interval.
* **Granger ≠ cause.** Predictability is reported as predictability.
* **Regimes.** Relationships are reported per regime (pre/post each float),
  never as one number spanning a 71% devaluation.

## What will not be done

No paid data, no bulk ESTHMR use, no new heavy framework or graph database
without demonstrated need, no production-code changes before deliverables
4–8 are written, no "signals" or recommendations.
