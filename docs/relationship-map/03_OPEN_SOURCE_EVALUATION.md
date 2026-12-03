# 03 — Open-source projects: evaluated against OMIE

**2026-10-09.** Deliverable 3. Each repository was queried on GitHub on this
date for licence, last push, archive status and stars; licence is then checked
against `tools/license_gate.py` (permissive allowlist; **NCSA is not on it**).
Stars are context, never a reason.

Verdicts: **adopt** (add as dependency) · **borrow** (reimplement a small
part, with attribution) · **reference** (use to cross-check results, not in
code) · **reject**.

| project | licence | last push | what it offers OMIE | verdict |
|---|---|---|---|---|
| **statsmodels** | BSD-3 | 2026-10-08 | ADF/KPSS stationarity, Engle–Granger & Johansen cointegration, VAR/VECM, **Granger tests**, distributed-lag regression, HAC errors | **adopt** — the brief's §5 toolbox, permissive, not installed yet. Operator-run analysis only (lightness rule). |
| **ruptures** | BSD-2 | 2026-10-06 | structural-break / change-point detection | **adopt, later** — tests regime boundaries beyond the 6 seeded breaks |
| **networkx** | BSD-3 (GitHub shows NOASSERTION) | 2026-10-06 | graph algorithms: paths, centrality | **defer** — the relationship graph lives in DuckDB tables; networkx only if path analysis is needed (doc 08) |
| **arch** | NCSA | 2026-10-08 | GARCH volatility models | **defer** — NCSA needs an allowlist decision first |
| **linearmodels** | NCSA | 2026-10-08 | panel regressions, IV | **defer** — same; statsmodels covers the first needs |
| **dowhy** | MIT | 2026-10-09 | explicit causal graphs, identification, refutation tests | **reference** — the evidence-class discipline borrows its idea (assumptions written down, refutations run); too heavy as a dependency now |
| **tigramite** | **GPL-3.0** | 2026-01-14 | causal discovery for time series (PCMCI) | **reject** — fails the licence gate |
| **fredapi** | Apache-2.0 | 2026-01-28 | FRED client | **reject** — OMIE's FRED adapter is point-in-time and tested; this would replace it with a thinner one |
| **sdmx1** (khaeru/sdmx) | Apache-2.0 | 2026-09-15 | SDMX client for IMF, BIS, ECB… | **reference** — small project (50 stars); OMIE needs ~3 query shapes, a stdlib client is lighter. Revisit if SDMX use grows. |
| **exchange_calendars** | Apache-2.0 | 2026-10-07 | trading calendars | **reject for EGX** — **no Cairo calendar**; EGX's observed sessions are better evidence |
| **Qlib** (Microsoft) | MIT | 2026-10-08 | quant research platform: data layer, models, backtests | **reject as a platform** — it replaces OMIE's data layer and is built for alpha models and backtests, which this project rules out. Its point-in-time database design is worth reading. |
| **OpenBB** | Apache-2.0 (LICENSE file) | 2026-10-02 | data-aggregation platform over many vendors | **reject as dependency** — most of its value is vendor connectors, mostly paid; heavy. **Note:** the repository now redirects to an organisation named **`openbq-org`** — verify it before depending on anything there. |
| **FinBERT** (ProsusAI) | Apache-2.0 | **2022-09-09** | English financial sentiment model | **reference** — unmaintained for 4 years, English only; OMIE's disclosures are largely Arabic, and sentiment is not on the critical path |
| **CAMeLBERT** | MIT | 2024-06-21 | Arabic BERT models | **reference** — the candidate if Arabic disclosure NLP is ever needed; weights' licence to be checked separately (as with `surya-ocr`) |
| **AraBERT** | none declared | 2022-10-17 | Arabic BERT | **reject** — no licence means no permission |

## Conclusions

1. **One dependency is justified now: `statsmodels`.** Every validation
   method in the brief that OMIE lacks — stationarity, cointegration, Granger,
   VAR/VECM — is there, BSD-licensed and maintained.
2. **No platform should be adopted.** Qlib and OpenBB would each replace
   working, point-in-time, licence-gated infrastructure with something larger
   and less strict.
3. **No graph database.** Nothing found needs one; see `08_ARCHITECTURE.md`.
4. **The NCSA question** (for `arch`, `linearmodels`) is an owner decision:
   it is an OSI-approved permissive licence, but adding it to the gate is a
   policy change and belongs in an ADR, not a commit.
