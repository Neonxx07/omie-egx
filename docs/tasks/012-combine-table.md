# Task 012 — the combine table: company × year fundamentals, dated by when the market knew

Roadmap §11 step 1. Every later rule and every card needs, per company and fiscal year,
a few clean figures **and the date the market could first know them**. Build that table
from two tables that already exist. You never read `egx_data/`; tests use made-up frames.

## Inputs (columns as they are today)

`silver/mubasher_statements/*.parquet` — `isin, ticker, statement, line, path,
period_from, period_to, months, value, currency, disclosure_url, file_sha256, imported_at`.
`statement` ∈ `Income Statement`, `Balance Sheet`, `Cash Flow`. Use `months == 12` only.

`silver/statement_announcements/statement_announcements.parquet` — EGX results
announcements: `isin, announced_at` (ISO string, e.g. `2017-08-14T09:33:40`),
`shape` (use only `"results"`), `scope` (`consolidated` / `standalone` / null),
`period_start, period_end` (ISO date strings), `net_profit` (float, may be null).

## 1. `packages/trader/src/trader/combine.py` (new)

```python
FIELDS = {  # output column -> (statement, exact line name)
    "net_income":        ("Income Statement", "Net income (loss)"),
    "revenue":           ("Income Statement", "Total revenue"),
    "eps":               ("Income Statement", "Reported EPS, basic"),
    "cfo":               ("Cash Flow", "Cash flow from operations CFO"),
    "capex":             ("Cash Flow", "Purchase of property, plant & equip."),
    "total_assets":      ("Balance Sheet", "Total Assets"),
    "total_liabilities": ("Balance Sheet", "Total liabilities"),
    "total_equity":      ("Balance Sheet", "Total equity"),
    "parent_equity":     ("Balance Sheet", "Parent equity"),
    "cash":              ("Balance Sheet", "Cash & cash balances, total"),
}
FALLBACK_LAG_DAYS = 100

def combine(statements: pl.DataFrame, announcements: pl.DataFrame) -> pl.DataFrame
```

Output: one row per (isin, fiscal_year_end) with columns
`isin, ticker, fiscal_year_end (date), currency, <every FIELDS key> (float, null if
missing), shares_est (float|null), known_at (date), known_at_source (str),
egx_net_profit (float|null), egx_match (bool|null), source_sha256 (str)`.

Rules:
* **Duplicates:** if a (isin, statement, line, period_to) appears more than once, the
  row with the latest `imported_at` wins.
* **fiscal_year_end** = `period_to`. Rows of one company with the same `period_to` form one output row.
* **known_at:** the earliest `announced_at` (date part) among announcements with the
  same isin, `shape == "results"`, `period_end == fiscal_year_end` and a 12-month span
  (`period_start` within 10 days of `fiscal_year_end` minus one year + one day).
  Then `known_at_source = "egx_announcement"`. If none:
  `known_at = fiscal_year_end + FALLBACK_LAG_DAYS`, `known_at_source = "fallback_100d"`.
  `known_at` is never earlier than `fiscal_year_end`.
* **EGX cross-check:** among those matching announcements prefer `scope ==
  "consolidated"`, then null, then `standalone`; take that one's `net_profit` as
  `egx_net_profit`. `egx_match` = |net_income − egx_net_profit| ≤ 0.02 × |egx_net_profit|,
  **also accepting** the EGX figure ×1e3 or ×1e6 (EGX filings are often in thousands or
  millions). Null when either side is missing.
* **shares_est** = net_income / eps when both exist, eps ≠ 0 and the result is > 0; else null.
  (An estimate only; the share history from task 009 will replace it.)
* **source_sha256**: the `file_sha256` of the income-statement net-income row, else "".
* No forward fill, no averaging, no invented values.

`as_of(table: pl.DataFrame, day: date) -> pl.DataFrame` — rows with `known_at <= day`,
then the latest `fiscal_year_end` per isin (what an investor could see on that day).

## 2. `tools/omie_combine.py` (new)

`main()`: read the two inputs under `egx_data/silver/`, run `combine`, write
`egx_data/silver/fundamentals_annual/fundamentals_annual.parquet` atomically (tmp +
replace), print: rows, companies, share with `known_at_source == "egx_announcement"`,
`egx_match` true / false / null counts. No network.

## 3. Tests — `packages/trader/tests/test_combine.py` (made-up frames only)

1. Two years for one company → two rows, every field mapped, 3-month rows ignored.
2. A duplicate line with a later `imported_at` wins.
3. known_at from a matching announcement (earliest of two); a half-year announcement for
   the same `period_end` is not used; no announcement → fallback + 100 days.
4. egx_match true when EGX net profit is in thousands (×1e3); false when 10% off; null when missing.
5. Scope preference: consolidated over standalone.
6. shares_est computed; null when eps is 0 or missing.
7. `as_of`: a year whose known_at is after the day is hidden; the previous year is returned.

## Acceptance

```
.venv/bin/python -m pytest packages/trader/tests/test_combine.py -q
.venv/bin/python -m mypy
```
Never run the tool.
