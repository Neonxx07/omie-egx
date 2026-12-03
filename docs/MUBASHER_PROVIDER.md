# The Mubasher financials provider

**Status: implemented, collecting, and deliberately positioned as a
corroboration source rather than a fundamentals source.**

Mubasher supplies four balance-sheet totals, net income, sometimes gross
profit, and the cash-flow activity lines — for five years. It supplies no
revenue, no cost of sales, no operating income and no EPS, at any access
tier, and it states no unit. That makes it useful for cross-checking figures
obtained elsewhere and unsuitable as the thing being checked.

How it reaches that conclusion is in
[`MUBASHER_PUBLIC_FINANCIALS_DISCOVERY.md`](MUBASHER_PUBLIC_FINANCIALS_DISCOVERY.md).

## Commands

```bash
uv run omie-warehouse collect mubasher-financials COMI
uv run omie-warehouse collect mubasher-financials COMI AIFI TMGH
uv run omie-warehouse collect mubasher-financials --from-registry
uv run omie-warehouse collect mubasher-financials COMI --json
```

`--from-registry` collects every security with a **verified** Mubasher
mapping, which today is three. It is not a universe switch: widening it means
registering more securities with their evidence, and that is gated on reading
Mubasher's terms.

`--min-interval` defaults to **5 seconds**, matching the `Crawl-delay: 5` in
`english.mubasher.info/robots.txt`.

```bash
uv run omie-warehouse db rebuild     # expose the collected rows to DuckDB
```

## Where it sits

```
egxdata.providers.base.DailyBarProvider          bars — untouched
egxdata.providers.financials.FinancialStatementProvider   ← new, separate protocol
    └── egxdata.providers.mubasher.MubasherFinancialsProvider
            ↓  FinancialObservation, one per reported figure
warehouse.collect_financials
    ↓ raw      the page bytes + how they were requested
    ↓ bronze   the provider's object, unaltered
    ↓ silver   one typed Parquet row per observation
DuckDB view: silver_financial_observations
```

The two protocols are separate on purpose, and a test asserts the financials
provider does **not** satisfy `DailyBarProvider`. A daily bar and a reported
figure are different kinds of observation; merging the contracts would make
every field optional.

## What a row carries

Every observation travels with its own citation, so a figure selected out of
DuckDB can be traced without a join:

| group | fields |
|---|---|
| identity | `canonical_symbol`, `isin`, `provider`, `provider_symbol`, `provider_security_id` |
| period | `period_label` (verbatim), `period_year`, `period_type`, `period_start`, `period_end` |
| figure | `statement_type`, `field_label` (verbatim), `value`, `presence`, `consolidation` |
| units | `currency`, `unit_scale`, `unit_scale_reason` |
| provenance | `source_url`, `source_reference`, `retrieved_at`, `ingestion_run_id`, `raw_record_reference` |

`source_reference` is a path into the response, e.g.
`periods[0].sections[1].records[0].values['2025']`.

## Three things the model refuses to do

**Assume a unit.** `unit_scale` is `null` on every Mubasher row and the
dataclass *rejects* a null scale with no reason, so silence about units is
impossible to express. Nothing in the pipeline multiplies a value.

**Confuse zero with missing.** `presence` is one of `reported`,
`null_in_source`, `not_present`. A reported `0.0` is a number. The dataclass
raises if `value` and `presence` contradict each other, which makes
`value or fallback` unrepresentable rather than merely discouraged.

**Invent a period start.** Mubasher does not say whether `Second Quarter`
means Q2 alone or the half-year. `period_end` is derived; `period_start` stays
null, with the reason on the row.

## Reconciliation

`egxdata.providers.reconcile_financials.compare` returns a verdict with
arithmetic — never a chosen value. `Comparison` has `left_value` and
`right_value` and no `value` field, so "a or b" cannot be expressed.

| verdict | when |
|---|---|
| `MATCH` | within tolerance (0.5 absolute or 0.5% relative) |
| `MISMATCH` | they genuinely differ |
| `MISSING` | one side has no number — including an explicit null, which is not zero |
| `UNCOMPARABLE` | different periods, different consolidation bases, a ratio near a power of ten (a unit problem), or a real difference with an unstated scale |

A factor-of-1000 gap is `UNCOMPARABLE`, not `MISMATCH` — calling a
thousands-vs-units difference a disagreement would be wrong.

## Current coverage

| company | rows | periods | years | notes |
|---|---|---|---|---|
| COMI | 250 | 5 | 2021–2025 | bank: no gross profit; has dividends paid |
| AIFI | 250 | 5 | **2019–2024** | coverage stops before the 2026 filing |
| TMGH | 250 | 5 | 2021–2025 | real estate: schema identical to AIFI |

750 rows in `silver_financial_observations`. Of these, 690 are reported
numbers and 60 are explicit nulls — mostly the newest year, which Mubasher
populates late.

## The AIFI reconciliation, and why it returns nothing

The project holds the real filing (`344385_1.pdf`, six months to 2026-06-30)
with six figures read from it. Against Mubasher:

Filing figures below: SYNTHETIC — not company data; mirrors the EGX filing
layout observed 2026-09-21 (see `EGX_FINANCIAL_PDF_TEST.md`).

| field | filing | Mubasher | verdict |
|---|---|---|---|
| Revenue | 4,812,450 | — | `MISSING` — not a field this provider carries |
| Cost of sales | −3,027,450 | — | `MISSING` — not a field this provider carries |
| EPS | 0.0001 | — | `MISSING` — not a field this provider carries |
| Gross Profit | 1,785,000 | — | `MISSING` — 2026 outside coverage (2019–2024) |
| Net Income or Loss | 134,555 | — | `MISSING` — 2026 outside coverage |
| Total Assets | 195,920,188 | — | `MISSING` — 2026 outside coverage |

**Three can never reconcile** — the fields do not exist. **Three are blocked
only by coverage**, and would become testable if AIFI's window advances to
2026.

A companion test builds a matching-period observation and shows it reconciles
`MATCH`, proving the framework works and the verdicts above are about
coverage rather than a broken comparison.

## Limitations

1. **No revenue, cost of sales, operating income or EPS.** Confirmed at both
   access tiers.
2. **Unit scale unstated and internally inconsistent.** The blocking defect
   for any analytical use.
3. **No ISIN on the page.** Identity is the EGX symbol; the ISIN comes from
   OMIE's registry.
4. **No consolidation basis.**
5. **Interim semantics ambiguous** — standalone or cumulative is unknown.
6. **Five-year rolling window**, newest year often null.
7. **Headless browsers are served a sign-in page**; the collector uses plain
   HTTP, which is unaffected.
8. **Terms of use unread.** `robots.txt` permits the path; the terms are a
   separate question and gate any scaling.

## Not built, on purpose

Whole-universe collection, TradingView, StockAnalysis, Investing.com,
AskBorsa, gold-layer ratios, and any change to `FinancialStatement` or the
`financials` table. The existing bitemporal model is untouched; observations
live beside it until a second provider proves what the common shape is.
