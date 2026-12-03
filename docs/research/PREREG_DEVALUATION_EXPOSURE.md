# Pre-registration: company exchange-rate exposure, measured at the EGP devaluations

**Written 2026-10-17, after the inputs were located and before any
company-level devaluation return was computed.** Registry edge family:
`company_exposure_market` (roadmap phase E). Any change made after results
are seen is reported as a change.

**Disclosed prior look:** the relationship proof-of-concept
(`relationship-map/10_PROOF_OF_CONCEPT.md`) already reported **CASE30
index** returns around these devaluations. No per-company return around them
has been computed before this document.

## Question

When the Egyptian pound is devalued, do listed companies react
**differently and repeatably** — some rising relative to the market
(foreign-currency earners), some falling (importers, foreign-currency
debtors)? And did prices move **before** the announcement?

## Data (private; ADR 0046)

| input | source | use |
|---|---|---|
| 31 securities with checked corporate actions | `gold/adjusted_prices` (split-adjusted, **not** dividend-adjusted) | security prices |
| CASE30 daily close | `silver/index_daily` | market, and the session calendar |
| Devaluation dates | store table `structural_breaks` (registered before this study): **2016-11-03, 2022-03-21, 2022-10-27, 2023-01-11, 2024-03-06** | events |

t = 0 is the event date if it is a CASE30 session, else the next session.

## Method

* Log returns on the CASE30 calendar. A security's price on a session it did
  not trade is its last traded price **only if that is ≤ 3 sessions old**;
  otherwise the return is missing. Estimation drops missing days on both
  sides; an event whose window has a missing price is excluded and reported.
* Normal return: **Dimson market model, 1 lead and 1 lag**, estimated on
  t−250 … t−31; at least **100** usable returns, else the security-event is
  excluded and reported.
* **CAR[0,+5]** (reaction) and **CAR[−5,−1]** (pre-event), each the sum of
  daily abnormal returns `r − (α + β·r_m)`.
* **Placebo dates:** 1,000 sessions drawn with seed `20261017` from
  2008-01-01 … 2026-06-30, excluding ±60 sessions around every structural
  break (including the 2011 closure). Same computation on each.

## Hypotheses — three primary tests, Bonferroni α = 0.05 / 3 = 0.0167

| | hypothesis | statistic | p-value |
|---|---|---|---|
| **H1 exposure exists** | devaluations spread companies apart more than ordinary days do | per event, the cross-sectional SD of CAR[0,+5]; percentile against the placebo SDs; combined over events by Fisher's method | Fisher χ² on the 5 placebo p-values |
| **H2 exposure repeats** | a company's reaction in the early devaluations predicts its reaction in the later ones | Spearman ρ between each company's mean CAR[0,+5] over {2016-11-03, 2022-03-21} and over {2022-10-27, 2023-01-11, 2024-03-06} | one-sided (ρ > 0), 10,000 permutations, seed `20261017` |
| **H3 pre-event movement** | prices moved before the announcement | mean CAR[−5,−1] over all company-events | two-sided, against the placebo distribution of the same mean |

H2 is the project's main question in miniature: a **repetitive** pattern,
judged on events the pattern was not fitted on.

## Secondary (exploratory, labelled as such)

Per-company mean CAR[0,+5] and its sign count across events. Per-company
values are a derived per-security series: kept **privately**
(`egx_data/research/`), never in the repository (ADR 0046 condition 2). The
repository reports only the three statistics above and aggregate counts.

## Known limitations, stated in advance

* **Not dividend-adjusted:** an ex-dividend date inside a window lowers its
  CAR. Not corrected.
* **31 securities selected by data quality**, not at random: the result is
  about these companies, not the whole exchange.
* **5 events**: H1 and H3 have little power; a null is weak evidence of no
  effect.
* **Devaluations are not independent of the market**: CASE30 itself moves on
  these days, which the market model absorbs; CAR measures exposure *relative
  to the market*, not in absolute terms.
* 2023-01-11 is a market-driven slide rather than an announced decision; its
  t = 0 is the registered date.
