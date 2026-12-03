# ESTHMR against what happened: an audit, and the blind spots filled

**2026-11-07.** The owner asked whether ESTHMR's readings and claims hold up
against the record, where its blind spots are, and how to fill them with
evidence. Everything below was computed on OMIE's own data (EGX closes
1998–2026, EGX results forms, the CBE series) or checked against a primary
source. ESTHMR makes no price forecasts and says so; what it does claim is
tested here.

## 1. What held up

| ESTHMR claim | Test | Result |
|---|---|---|
| "A +0.99% EGX 30 move happens about once a week" (5 Nov) | share of sessions with a rise ≥ 0.99%, last two years, OMIE's closes | 18.5% of sessions = once every 5.4 sessions. **Holds.** |
| 17 crashes since 2008 (18% below a high within 60 sessions) | recounted on OMIE's closes with the same definition | **17 episodes, same dates** (2008 ×3, 2009 ×2, 2010, 2011 ×3, 2012 ×2, 2015 ×2, 2018, 2020, 2022, 2024). The definition is reproducible. |
| Early warnings before 15 of 17 crashes at 11.5% occupancy | chance baseline: 2,000 simulations of random alarm episodes with the model's occupancy and episode count | random alarms early-warn **22%** of crashes on average (95th percentile 41%); 88% never occurred by chance. The in-sample record is informative, not luck. |
| CBE corridor 20% / 21% in force from 1 Nov 2026 | press, three outlets | **Correct**: the CBE raised rates 100 bps on 29 Oct 2026, its first hike since March 2024. OMIE's cash yardstick had been stale at 19% ([`owner_settings.json`](../../egx_data/reference/owner_settings.json) corrected). |
| MASR group profit −20% for H1 2026 | EGX results form 293745 | **Correct**, and it exposed OMIE's own bug (the parent-only form filed eight minutes later had replaced it; fixed 2026-11-07). |

## 2. ESTHMR's blind spots, with evidence

1. **No out-of-sample record for the crash model.** Its research ends on
   2026-09-09; every published statistic is in-sample on the same 18 years
   the model was built on. The one live warning (25 Oct–3 Nov 2026) is
   unresolved: 9 sessions on, the EGX 30 is 0% below its 25 Oct level. The
   model's 52.9% in-sample precision also means about half of its alarms
   are false, and a false alarm acted on costs real money.
   **Filled:** OMIE now records the daily reading (`crash_warning` is in the
   daily acquisition) and scores every warning episode on EGX's own closes
   with the research's definition (`trader.claims`, `omie_acquire.py claims`).
   The bar is stated: a crash follows 19% of all sessions since 2008 on
   OMIE's series. First scorable readings fall due in December 2026.
2. **Stale annual P/E.** ESTHMR's P/E is "the latest close over the newest
   filed *annual* EPS". Consistent, but up to a year behind the filed
   half-year: ELKA 4.7 (FY2025) vs **2.7** on the filed last twelve months;
   EGBE 3.4 vs 2.6.
   **Filled:** `trader.filed_earnings` builds trailing-twelve-month profit
   from EGX's own results forms (FY + YTD − the same YTD a year earlier,
   group figure first) and the dossier and opportunity list show it beside
   EGX's P/E.
3. **Dollar filers show "no published figure".** Valmore (VLMR) files in
   USD; ESTHMR's checks show no earnings, no P/E, no debt for it.
   **Filled:** the form states its currency; OMIE converts at the CBE rate
   it holds (VLMR: P/E 4.1 on filed FY2025, consistent with EGX's 4.0).
4. **The debt-adjusted multiple ignores cash.** P/E × (1 + D/E) penalises a
   company holding cash against its debt the same as one without. Net debt
   needs the balance sheet, which neither ESTHMR's screen nor OMIE holds in
   structured form yet (roadmap: statements).
5. **"Nothing on the record"** for IFAP and GIHD on 5 Nov: ESTHMR's sources
   (EGX filings, three outlets) had nothing, as OMIE's had nothing. Neither
   side sees ministry statements, broker notes or social media.

## 3. OMIE's own blind spots found by the same audit

1. **EGX's P/E uses different years for different companies.** LCSW's P/E
   of 3.1 rests on FY2024 profit (EGP 979m); FY2025 (EGP 356m) had been
   filed eight months earlier: **7.9** on the filed year, and it ranked
   **first** in November's paper portfolio on the stale figure. EGX does not
   state its earnings period; the screen inherited the inconsistency.
   **Filled:** the filed-TTM P/E and a warning whenever EGX's P/E differs
   from it by more than half. The November portfolio is not changed (rules
   frozen); a v2 rule candidate is "rank on filed TTM earnings".
2. **Results forms with a stated unit were dropped.** EFG Holding's forms
   say "Net Profit : 2,898,967 Value In Thousand"; the reader refused the
   figure, so EFG had no net profit at all in OMIE. **Fixed** (unit applied;
   5,631 of 5,767 forms now carry a figure).
3. **The cash yardstick was stale by a 100 bp hike** for nine days.
   **Fixed**, and the daily `rates_and_macro` call now flags a corridor change.

## 4. What could not be tested, and how it could be

* **Whale watch (big orders):** one day of data, contemporaneous with the
  move. Testing whether big-order imbalance predicts next-day returns needs
  trade-level data across months; ESTHMR's terms forbid collecting that
  through the MCP. Route: a pre-registered test on licensed EGID trade data.
* **Insider trades as a signal:** ESTHMR calls them a record, not a signal.
  OMIE's acquisition now accumulates them daily; a test waits for about six
  months of events (Atlas protocol).
* **Dividend yield:** published Egyptian studies (2006–2010) found ex-day
  price drops of about half the dividend, a possible anomaly, but before
  the 10% dividend tax. Untested since; OMIE's paper portfolio records
  dividends and can test it in time.

## 5. The method, for next time

Every third-party claim gets: the definition reproduced on OMIE's data, a
chance baseline, a live score written before the outcome, and a stated
bar. A claim that cannot be scored is said to be unscorable, not believed.
