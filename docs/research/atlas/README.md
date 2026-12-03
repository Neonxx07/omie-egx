# OMIE Global Stock Research Atlas

**2026-10-30, first edition** (ADR 0050, roadmap R-A). The fixed catalogue
of what OMIE will investigate: where each idea comes from, how strong the
evidence is worldwide and in Egypt, what data it needs, and the rules that
decide whether it works here.

**Worldwide evidence is not proof for Egypt.** No hypothesis is
**Proven** yet: that class needs OMIE's own out-of-sample, net-of-cost test
**and** a live journal record.

## The eight parts

| # | part | where |
|---|---|---|
| 1 | Methodologies to investigate (91, by family) | [`catalogue.csv`](catalogue.csv) |
| 2 | Academic research and replication evidence | [`survey_global_replication.md`](survey_global_replication.md), [`survey_egypt_mena.md`](survey_egypt_mena.md), [`batch0_jkp_egypt.md`](batch0_jkp_egypt.md) |
| 3 | Open-source repositories and datasets (licence-checked) | [`survey_open_source.md`](survey_open_source.md); the standing register [`../README.md`](../README.md) |
| 4 | Jake's repository mapped to OMIE | [`../RESULTS_MARKET_DRIVERS_2026.md`](../RESULTS_MARKET_DRIVERS_2026.md) §F |
| 5 | Signal catalogues by family (fundamental, technical, behavioural, event, macro, risk, calendar) | `catalogue.csv`, column `family` |
| 6 | Data required for every signal, and whether OMIE has it | `catalogue.csv`, columns `data` and `testable` |
| 7 | Testing protocol (look-ahead, survivorship, overfitting, costs, classes) | [`protocol.md`](protocol.md), [`trial_ledger.csv`](trial_ledger.csv) |
| 8 | EGX implementation and validation plan | below, and [`batch1_prereg.md`](batch1_prereg.md) |

**`testable` column:**
* `NOW`: OMIE's data suffices.
* `NOW*`: a proxy, or a free external series.
* `HIST`: collected, too short.
* `DISC`: needs disclosure history.
* `FIN`: needs financial statements.
* `INTRA`: intraday or order-book data.
* `NF`: not falsifiable.

## What the first edition found

### 1. In Egypt, company fundamentals are where the evidence is

Jensen–Kelly–Pedersen build 144 replicated factors for Egypt from the whole
market, delisted firms included, 1997–2025. Tested under fixed rules
([`batch0_jkp_egypt.md`](batch0_jkp_egypt.md)), the **nine that hold**
(t ≥ 3, positive in both halves) are all fundamental:

| factor | what it is | Egypt, % a month (t) |
|---|---|---|
| `ni_me` | earnings yield: profit relative to price | +1.42 (4.60) |
| `eq_dur` | short equity duration (value) | +1.21 (3.62) |
| `niq_be` | quarterly return on equity | +1.08 (3.58) |
| `o_score` | low bankruptcy risk | +1.32 (3.41) |
| `niq_be_chg1`, `niq_at_chg1` | improving quarterly profitability | +0.95 (3.37), +1.02 (3.30) |
| `dgp_dsale` | gross margin growing faster than sales | +1.44 (3.25) |
| `f_score` | Piotroski F-score | +1.67 (3.20) |
| `qmj_growth` | quality: profit growth | +1.11 (3.02) |

**Themes:**
* **Value** +0.57% a month (t 2.97), **profit growth** +0.29% (t 2.18), both
  strongest since 2013.
* **Momentum** +0.33% (t 1.58): negative in 1997–2012, positive since 2013.
* **Low risk, seasonality, accruals, investment:** about zero or negative.
* **Price-only factors are weak or unstable in Egypt:**
  * 12-1 momentum: unstable, t 0.78;
  * 52-week high: unstable;
  * MAX: unstable;
  * low beta: unstable;
  * Amihud: weak;
  * short-term reversal: weak.

**Caveats:**
* long-short and gross of costs; Egypt largely forbids shorting;
* about 60–140 stocks a month;
* these are factor premia, not a tradable long-only EGX strategy.

They fit OMIE's own result: about two thirds of weekly movement is
company-specific, and the price signals barely work.

### 2. The price evidence agrees across three sources

* **OMIE's own test:** continuation kept its sign; every reversal signal
  was rejected.
* **EGX studies:**
  * continuation over 1–4 weeks, gone after costs (Bassiouny–Ragab);
  * reversal profits removed by costs (Fares).
* **Global replication:** short-term reversal has decayed; momentum holds
  but is weak in markets like Egypt.

**The one provisional OMIE signal (20-day breakout, 5 sessions)** may be a
lottery or illiquidity effect. Batch 1 item 1 tests exactly that.

### 3. What is untested anywhere on EGX, and OMIE could be first

* calibration of price-range forecasts;
* drift after earnings;
* returns after EGX price inquiries, FRA suspensions and auditor
  reservations;
* MSCI events;
* a joint data-mining-corrected test of technical rules on EGX.

## EGX implementation and validation plan

In dependency order.

1. **R-B, financial statements: now the highest-value missing data.** Every
   factor that holds in Egypt needs them.
   * Text-native EGX filings (D7).
   * EODHD fundamentals: a paid plan; an owner decision with a cost. Free
     tier returns 403.
   * Mubasher: corroboration only.
   * ESTHMR: never an input (ADR 0048).
   * Point-in-time rule: figures are usable from their filing date.
2. **R-B, disclosure history.** Dated events unlock eight event hypotheses
   and announcement-dated corporate actions. First step: one honest request
   to see whether the disclosure feed pages back in time, within ADR 0046's
   budget.
3. **Batch 1 now, price-only** ([`batch1_prereg.md`](batch1_prereg.md)): a
   pilot on the stocks held, then an unchanged confirmatory run at ≥ 150
   stocks.
   * Includes the data-validation check against JKP.
   * Includes the range-forecast calibration that the forecast report card
     needs.
4. **Once financials exist, Batch 2:** OMIE's own long-only, net-of-cost
   tests of the nine Egypt factors, and the composites:
   * Piotroski within value;
   * Quantitative Value;
   * Magic Formula against EBIT/EV alone;
   * quality.

   Then live in the journal.
5. **Infrastructure the protocol requires:**
   * the joint luck test (Reality Check/SPA/StepM): `arch` needs an owner
     licence decision (NCSA); otherwise OMIE writes its own;
   * an IC module;
   * per-stock spread and impact estimates;
   * a verified EGX price-limit regime table.

## Surveyors' unverified items (check before relying)

* EGX price-limit regimes by date.
* Short-selling availability.
* Treasury-share and buyback rules.
* The EGX 30 review schedule.
* Several effect sizes marked † in the surveys.
* The FRA fair-value trigger text.
* Whether Egypt is in specific papers' samples (Rouwenhorst, Kaniel et al.,
  Ramadan).
* Practitioner thresholds (IBD follow-through, Minervini's 52-week-low
  distance, Dorsey's ratios).
* "Penman & Pope" treated as Penman's textbook plus Pope's research.

## Licences and data

* **JKP data:** CC BY-NC 4.0, private use with attribution, kept in
  `egx_data/external/jkp/`, never committed. Theme mapping from the JKP
  documentation, Table 9.
* **OSAP signal definitions:** used as definitions only (their code is
  GPL).
* Book and investor rules are paraphrased from public sources and
  described as rules to test, not as advice.
