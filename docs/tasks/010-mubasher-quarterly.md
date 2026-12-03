# Task 010 — Mubasher quarterly figures into a table, checked against the yearly ones

Do this after task 009. The overview page (now captured, task 009) also loads a quarterly
summary. It is under the existing `API_MARK`, so it is already saved; its endpoint name is
`financials`. Load it into a table and check it adds up to the yearly statements. You never
read `egx_data/`; tests use made-up files in `tmp_path`.

## The answer (seen for COMI, 2026-11-14)

URL: `https://english.mubasher.info/api/v1/tadawuly/companyFinancials/financials/13337?from=2022-01-01&to=2026-12-31&viewType=Q&amountScaleEnum=MILLION&...`

```json
{"data": {"ratios": [...], "dateString": "...", "sector": "...",
  "netIncome":   [{"time": "Q2 2026", "value": "21491.37"}, {"time": "Q1 2026", "value": "17822.09"}],
  "totalAssets": [...], "totalEquity": [...], "operatingIncomeRevenue": [...],
  "cashFlowFromOperatingActivities": [...], "cashFlowFromInvestingActivities": [...],
  "pb_Ratio": ..., "pe_Ratio": ...}}
```
Only these six series are loaded: `netIncome, totalAssets, totalEquity,
operatingIncomeRevenue, cashFlowFromOperatingActivities, cashFlowFromInvestingActivities`.
Ignore `ratios`, `pb_Ratio`, `pe_Ratio` (we compute ratios ourselves). `time` is
`"Qn YYYY"`; `value` a string, `""`/null = no value, `(x)` = −x. Scale from the URL's
`amountScaleEnum` exactly as `scale_from_url` (task 008). Only URLs with `viewType=Q`
are this format; skip any other `financials` URL (count it in `skipped`).

Whether a quarter's flow figures (net income, cash flows) are **for that quarter alone or
year-to-date** is not known. Do not assume: §3 measures it.

## 1. `packages/egx/src/egxdata/mubasher_export.py` — add

```python
QUARTERLY_SERIES = ("netIncome", "totalAssets", "totalEquity", "operatingIncomeRevenue",
                    "cashFlowFromOperatingActivities", "cashFlowFromInvestingActivities")
def is_quarterly_summary(url: str) -> bool     # path ends with /financials/<digits> and query viewType=Q
def parse_quarterly(payload: bytes, url: str) -> list[QuarterValue]
```
`QuarterValue` (frozen dataclass): `series: str, year: int, quarter: int, value: float`.
Raise `ValueError` on `status` ≠ 200 when present, missing `data`, or a bad `time`.

## 2. `tools/omie_mubasher_load_quarterly.py` (new)

`load_quarterly(root: Path, *, isin_by_ticker: Mapping[str, str], now: datetime) -> dict[str, Any]`
→ `root/"silver"/"mubasher_quarterly"/"mubasher_quarterly.parquet"` with columns
`isin, ticker, series, year, quarter, value, file_sha256, captured_at`.
The newest capture of a ticker replaces that ticker's rows (Mubasher may restate).
Same index/file lookup, unknown-ticker and error handling, atomic write and summary shape
as task 009's loader. Add it to `scripts/mubasher-overnight` after the other two loaders.

## 3. Check: does it add up? (pure function + `main()` in the same tool)

`reconcile(quarterly: pl.DataFrame, yearly: pl.DataFrame) -> pl.DataFrame`
* `yearly` is `silver/mubasher_statements` rows with `months == 12`, `line ==
  "Net income (loss)"`, statement `Income Statement`; year = year of `period_to`.
* For each isin and year with all four quarters of `netIncome`:
  `sum_q` = Q1+Q2+Q3+Q4, `q4` = Q4 value, `annual` = yearly value.
  `matches_sum` = |sum_q − annual| ≤ 0.01·|annual|; `matches_q4` = |q4 − annual| ≤ 0.01·|annual|.
* Return per (isin, year): `isin, year, annual, sum_q, q4, matches_sum, matches_q4`.

`main --check` prints counts: years compared, matching as standalone quarters
(`matches_sum`), matching as year-to-date (`matches_q4`), neither. The planner decides
from that output how the series is used; your code does not decide.

## 4. Tests (made-up data only)

`packages/egx/tests/test_mubasher_api.py` (add):
1. `parse_quarterly` on the sample: values ×1e6, `(x)` negative, blank skipped, Q/year parsed.
2. `is_quarterly_summary`: Q summary URL yes; `viewType=A` no; `v2/financials/balance-sheet` no.

`tests/test_mubasher_load_quarterly.py`:
3. A tmp root with one quarterly file → rows with the right isin; a newer capture replaces them.
4. `reconcile`: quarters 1,2,3,4 summing to the annual → `matches_sum` true; year-to-date
   style (Q4 equal to annual) → `matches_q4` true; a year with 3 quarters → not compared.

## Acceptance

```
.venv/bin/python -m pytest packages/egx/tests/test_mubasher_api.py tests/test_mubasher_load_quarterly.py tests/test_mubasher_load_daily.py -q
.venv/bin/python -m mypy
```
Never run the tools or the script.
