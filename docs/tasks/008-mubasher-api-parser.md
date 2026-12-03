# Task 008 — turn captured Mubasher API answers into statement rows

Task 007 saves, per company, gzipped JSON answers under
`egx_data/raw/mubasher_api/TICKER/` with an `index.jsonl` (one line per file:
`ticker, url, endpoint, sha256, bytes, captured_at`). Load the statement ones into
the same table task 006 writes (`silver/mubasher_statements`). You never read
`egx_data/`; tests build tiny fake files in `tmp_path`.

## The answer format (statement endpoints)

URL: `.../api/v1/tadawuly/companyFinancials/v2/financials/{kind}?companyId=13337&from=2016&to=2026&viewType=A&amountScaleEnum=MILLION&periodBasis=C`
with `kind` ∈ `income-statement`, `balance-sheet`, `cash-flow`.

```json
{"status": 200, "message": "...", "data": [
  {"name": "Calendar Year", "level": 0, "values": ["2025", "2024"], "children": []},
  {"name": "From Date", "level": 0, "values": ["01-Jan-2025", "01-Jan-2024"], "children": []},
  {"name": "To Date", "level": 0, "values": ["31-Dec-2025", "31-Dec-2024"], "children": []},
  {"name": "Period Length", "level": 0, "values": ["12 Months", "12 Months"], "children": []},
  {"name": "Disclosure URL", "level": 0, "values": ["https://a.pdf", "https://b.pdf"], "children": []},
  {"name": "Total Assets", "level": 1, "values": ["1442494.12", "1300000.00"], "children": [
     {"name": "Net loans", "level": 3, "values": ["542394.54", ""], "children": [
        {"name": "(Loan loss allowances)", "level": 4, "values": ["(38306.47)", "(30000.00)"], "children": []}]}]}
]}
```
Header rows are the five named rows (also accept "Fiscal Year" for "Calendar Year").
Line items may also be top-level rows, and may nest to any depth. Values: strings,
`""` = no value, `(x)` = −x, plain decimals (no thousands commas, but strip any).
Scale from the URL's `amountScaleEnum`: ONE ×1, THOUSAND ×1e3, MILLION ×1e6. **A label
containing "EPS" or "per share" is never scaled.** Currency: from the company's
`.../companyFinancials/{id}/financials/initialData` answer in the same folder
(`data.currency`), else "".

## 1. Add to `packages/egx/src/egxdata/mubasher_export.py`

`StatementValue` gains an optional last field `path: str = ""` (labels from the top
row down, joined with " > ", e.g. "Total Assets > Net loans > (Loan loss allowances)")
— existing callers and tests must keep working unchanged.

```python
STATEMENT_KINDS = {"income-statement": "Income Statement",
                   "balance-sheet": "Balance Sheet", "cash-flow": "Cash Flow"}
def statement_kind(url: str) -> str | None        # the kind from .../financials/{kind}?...; None otherwise
def scale_from_url(url: str) -> float              # amountScaleEnum; missing → 1.0; unknown → ValueError
def parse_api_tree(payload: bytes, url: str, currency: str) -> list[StatementValue]
```
`parse_api_tree`: `statement` = `STATEMENT_KINDS[kind]`; `line` = the row's own name;
`path` as above; one value per period column with a value; `months` from
"Period Length"; dates `%d-%b-%Y`; `disclosure_url` per column. Raise `ValueError`
if `status` ≠ 200, `data` is not a list, or the header rows are missing.

## 2. `tools/omie_mubasher_load_api.py`

`load_captures(root: Path, *, isin_by_ticker: Mapping[str, str], now: datetime) -> dict[str, Any]`:
- Read `root/"raw"/"mubasher_api"/"index.jsonl"`; for each line whose
  `statement_kind(url)` is not None, open `root/"raw"/"mubasher_api"/TICKER/` + the
  file whose name ends with `_{sha256[:12]}.json.gz`, parse with the currency from
  that ticker's initialData file (newest by `captured_at` if several).
- Skip a file whose sha256 is already in the table's `file_sha256` column.
- Append rows with the table's columns plus `path` (polars `concat(how="diagonal")`
  so older rows simply have `path` null). Atomic write (tmp + replace).
- Ticker missing from `isin_by_ticker` → list it in `unknown_tickers`, add nothing.
- Return `{"files": n, "rows_added": n, "skipped_duplicates": n, "unknown_tickers": [...], "errors": {file: message}}`.

`main()`: root `egx_data`; `isin_by_ticker` from the securities table (as
`tools/tv_trial.py` reads it); print the summary. No network.

## 3. Tests (fake files only)

`packages/egx/tests/test_mubasher_api.py`:
1. The sample above: rows for Total Assets, Net loans, (Loan loss allowances) with
   paths, ×1e6, negative parentheses, the blank skipped, dates, months, URLs.
2. THOUSAND and missing scale; an "EPS" label unscaled; "Fiscal Year" header accepted.
3. `status` 500 → ValueError; `statement_kind` for each kind and for initialData (None).
4. Existing `parse_export` tests still pass (path defaults to "").

`tests/test_mubasher_load_api.py`:
5. A tmp root with index.jsonl, an initialData file (currency EGP) and one
   balance-sheet file → rows written with currency EGP and the right isin.
6. Loading twice adds nothing the second time.
7. An existing CSV-style row (no `path`) in the table survives and the new rows have `path`.
8. An unknown ticker is reported and adds nothing.

## Acceptance

```
.venv/bin/python -m pytest packages/egx/tests/test_mubasher_api.py packages/egx/tests/test_mubasher_export.py tests/test_mubasher_load_api.py tests/test_mubasher_import.py -q
.venv/bin/python -m mypy
```
Never run the tools.
