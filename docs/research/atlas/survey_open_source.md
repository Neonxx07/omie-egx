# Atlas survey: open-source tools and datasets for signal research

**2026-10-30.** Part of the Global Research Atlas (ADR 0050).
* Licences come from `api.github.com`; verdicts come from
  `tools/license_gate.py` `evaluate()`.
* Downloaded files (JKP Egypt factors, JKP documentation, OSAP
  `SignalDoc.csv`) are in the session scratchpad only, not the repository.

## Corrections to earlier records

* **`bashtage/arch`:** the API now reports `NOASSERTION`. The licence text is
  NCSA, which the gate rejects because `ncsa` is not on the allowlist.
  `docs/relationship-map/03_OPEN_SOURCE_EVALUATION.md` records it as NCSA.
* **PyPI `egx` (`abed8080/egx`):** still sends a fake Chrome User-Agent and a
  forged Google Referer to `egx.com.eg`. ADR 0026's rejection stands.
* **`twopirllc/pandas-ta`:** repository gone (404); the PyPI package has no
  licence.

## Register additions

| project | licence (API) | gate | decision | why / what OMIE would reuse |
|---|---|---|---|---|
| **Signal and factor research** |||||
| `stefan-jansen/alphalens-reloaded` | Apache-2.0 | PASS | design + oracle | IC by date, quantile spreads, IC decay, turnover. Better to write our own ~100 lines: alphalens would treat carried-over closes as real prices |
| `stefan-jansen/pyfolio-reloaded`, `empyrical-reloaded` | Apache-2.0 | PASS | decline | portfolio reports; overlap `trader`/`inference` |
| `microsoft/qlib`, Alpha158/360 features only | MIT | PASS | design only | `Alpha158DL`: ~29 rolling operators over 5–60 days, a citable feature catalogue; about half need open/high/low data |
| `polakowo/vectorbt` | Apache-2.0 + **Commons Clause** | REJECT | decline | forbidden licence term; a backtest engine |
| `kernc/backtesting.py` | AGPL-3.0 | REJECT | decline | — |
| `pmorissette/bt`, `QuantConnect/Lean` alpha models, `zipline-reloaded` pipeline | MIT / Apache-2.0 | PASS | decline | portfolio backtesting or textbook indicators OMIE already has |
| `stefan-jansen/machine-learning-for-trading` | MIT | PASS | design only | the 101 WorldQuant formulas: cite Kakushadze (2016), not the unlicensed code |
| **Robustness and multiple testing** |||||
| `bashtage/arch` | NCSA text / NOASSERTION | PASS since ADR 0051 | **adopted 2026-10-30 (ADR 0051), `arch==8.0.0` in `omie-inference`** | the only maintained Python library with Hansen's SPA (also White's Reality Check), Romano–Wolf StepM, block-length selection, and GJR/EGARCH/HAR range forecasts |
| `hudson-and-thames/mlfinlab` | proprietary agreement | REJECT | decline, not even as oracle | using it accepts its terms; OMIE already has DSR and PBO |
| `esvhd/pypbo` | AGPL-3.0 | REJECT | oracle only, still not run | — |
| **Volatility and calibrated ranges** |||||
| `statsmodels` | BSD-3-Clause | PASS | adopt (already) | HAR by OLS with robust errors; quantile regression for direct ranges. No GARCH |
| `scikit-learn-contrib/MAPIE` | BSD-3-Clause | PASS | design only | conformal intervals around a volatility forecast |
| `frazane/scoringrules` | Apache-2.0 | PASS | design only | CRPS and interval scores for grading range forecasts |
| V-Lab NYU EGX30 EGARCH | terms not checked | — | oracle only (view) | the only EGX-tested published volatility series |
| **Technical indicators** |||||
| `TA-Lib` (C) / `ta-lib-python` | BSD-3 / BSD-2 | PASS (repo; PyPI has no licence field) | oracle only | reference implementation; OMIE's `rsi()` uses the same Wilder method |
| `bukosabino/ta`, `xgboosted/pandas-ta-classic` | MIT | PASS | decline | not needed |
| `peerchemist/finta` | LGPL-3.0, archived | REJECT | decline | — |
| **Replicated anomalies and factor data** |||||
| `OpenSourceAP/CrossSection` (Chen–Zimmermann) | code GPL-2.0; data CC-BY-4.0 | REJECT (code) | **design only** | `SignalDoc.csv`: 331 signals, 212 predictors, **58 built from price or trading data only**, each with the original sign, return, t-stat and definition. Implement from the definitions, never the GPL code |
| **JKP Global Factor Data** | data **CC BY-NC 4.0**; code MIT (needs WRDS) | data n/a | **adopt as private data** | **Egypt (`egy`) is covered:** 144 factors, daily and monthly, 1997-04 → 2025-12, three weightings; ~110–212 stocks in Dec 2025. Public S3, no login. Non-commercial use with attribution allows private OMIE use; keep it out of git. Check USD vs EGP before comparing levels |
| Kenneth French Emerging factors | copyright notice only | — | decline | Egypt is mixed into a 24-country aggregate |
| AQR datasets | site terms | — | decline | no Egypt series |
| **EGX- and Arabic-specific** |||||
| `abed8080/egx` | MIT | PASS | **declined (ADR 0026)** | fake browser identity, verified again |
| `fadl-7/egx-calendar` | NOASSERTION | REJECT | oracle only | EGX holidays (confirmed, computed and Hijri-estimated) and Ramadan hours; check against OMIE's observed sessions |
| `mmabas77/egxpy` | MIT | PASS | decline | data via an unofficial TradingView websocket |
| `armaaar/thndr-mcp` | Apache-2.0 | PASS | decline (default) | reverse-engineered private Thndr API with login; reading the owner's own account would be an owner decision |
| `abdelrahman-gouda/Jinn`, `EgxAlpha`, EGX MCP servers, EGX30 LSTM repos | none / MIT | mixed | decline | scaffolding, scrapers, or no licence |

## Ranked recommendations (surveyor)

1. **`arch` for the luck test and calibrated ranges.**
   * Now: run it offline as an oracle on the rule-by-day excess-return matrix.
   * Later: an **owner decision** to add `ncsa` (OSI-approved, permissive) to
     the gate's allowlist.
2. **JKP `egy` factors as the external benchmark.** Correlate OMIE's own
   EGX versions with JKP's over 2005–2025:
   * 12-1 momentum (`ret_12_1`);
   * reversal (`ret_1_0`);
   * MAX (`rmax5_21d`);
   * Amihud (`ami_126d`);
   * zero-trade days;
   * size.

   Agreement validates OMIE's adjustments; disagreement points to a data bug.
3. **OSAP SignalDoc as the pre-registration list.** The 58 price/trading
   predictors, each with its published sign as the prior. Expect decay after
   publication.
4. **A short IC module modelled on alphalens:** Spearman IC per date with
   Newey–West t, IC decay at 1/5/20/60 days, quantile spreads, turnover,
   carried-over closes masked.
5. **TA-Lib as an indicator oracle; Alpha158 as a feature list.**
   * statsmodels HAR or quantile regression plus an interval score is the
     permissive range-forecast baseline until the `arch` decision.

Still undone from the register: running `pypbo` as an oracle against
`packages/inference`.
