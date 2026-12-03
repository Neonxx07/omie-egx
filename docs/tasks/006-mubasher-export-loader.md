# Task 006 — load the owner's Mubasher statement exports (CSV) into OMIE

**Why:** the owner exports statements by hand from Mubasher (logged in; Mubasher's
robots.txt forbids automated access, so OMIE never fetches from Mubasher). The COMI
income statement matched EGX's filed net profit to the rounding for 2017–2025
(consolidated, after tax) and fills years OMIE lacks. OMIE must take each export
out of the inbox, keep it unchanged as evidence, and turn it into rows.

You never read `egx_data/`, `~/Downloads` or any real file. Everything takes paths
as arguments; tests use `tmp_path` and the sample below.

## The export format (copy this sample into the tests, values as given)

```
"Income Statement"
"Value in Millions (EGP)"
"Calendar Year","2025","2024","2023"
"From Date","01-Jan-2025","01-Jan-2024","01-Jan-2023"
"To Date","31-Dec-2025","31-Dec-2024","31-Dec-2023"
"Period Length","12 Months","12 Months","12 Months"
"Disclosure URL","https://ir.feedgfm.com/filecontent//2B88.pdf","https://ir.feedgfm.com/filecontent//E1A1.pdf","https://ir.feedgfm.com/filecontent//A7A8.pdf"
"Net interest income","107,699.63","91,064.22","52,929.66"
"Other expense","","(23,702.99)","(6,590.74)"
"Net Income (loss) after tax","82,258.82","55,256.73","29,668.87"
"Net income (loss)","82,238.85","55,196.39","29,634.54"
"Reported EPS, basic","18.250","16.390","8.590"
```
Line 1 = statement name; line 2 = `Value in <Scale> (<CURRENCY>)` (Scale: Thousands,
Millions, Billions, or absent = units); then header rows ("Calendar Year" or "Fiscal
Year", "From Date", "To Date", "Period Length", "Disclosure URL"); then line items.
Numbers: thousands commas, parentheses = negative, "" = no value. **EPS rows
("EPS" in the label) are per share: never scaled.**

## 1. `packages/egx/src/egxdata/mubasher_export.py` (pure parsing + matching)

```python
@dataclass(frozen=True)
class StatementValue:
    statement: str          # "Income Statement", "Balance Sheet", ...
    line: str               # label exactly as exported
    period_from: date
    period_to: date
    months: int             # from "12 Months" / "3 Months"
    value: float            # in currency units: scaled, sign applied; EPS unscaled
    currency: str           # "EGP", "USD", ...
    disclosure_url: str | None

def parse_export(text: str) -> list[StatementValue]          # ValueError with a clear message on an unknown layout
def net_profit_by_period(rows: Sequence[StatementValue]) -> dict[tuple[date, date], float]
    # the "Net Income (loss) after tax" value per period; else "Net income (loss)"
def identify(rows: Sequence[StatementValue],
             candidates: Mapping[str, Mapping[tuple[date, date], Sequence[float]]],
             *, tolerance: float = 0.001, min_years: int = 2) -> str | None
```
`identify`: `candidates` = isin → (period_from, period_to) → EGX filed net profits for
that period (consolidated and standalone, any number). An isin **matches** a period
when the export's "after tax" **or** "Net income (loss)" value is within `tolerance`
(relative) of any of its EGX values. Return the isin that matches on ≥ `min_years`
periods **if exactly one isin does**; otherwise None (ambiguous or unknown).

## 2. `tools/omie_mubasher_import.py` (the owner's one command; also safe to schedule)

`import_inbox(inbox: Path, root: Path, *, candidates, isin_to_ticker, now: datetime,
same_session_minutes: int = 30) -> dict[str, Any]`:
- Consider files in `inbox` named `*.csv` whose first line is a known statement
  name (`"Income Statement"`, `"Balance Sheet"`, `"Cash Flow"`, `"Cash Flow Statement"`);
  ignore everything else.
- Company: a ticker at the start of the filename (`COMI_...`, `COMI-...`, `COMI ...`,
  case-insensitive, must be in `isin_to_ticker` values) wins. Otherwise income
  statements via `identify`; then any other statement file whose modified time is
  within `same_session_minutes` of exactly one identified income statement's
  inherits that company. Still unknown → leave the file in place, list it in
  `unidentified`.
- For each identified file: SHA-256 of the bytes; move it (never copy-and-leave) to
  `root/"raw"/"mubasher"/TICKER/f"{statement-slug}_{sha[:12]}.csv.gz"` (gzip the
  original bytes unchanged); if that path already exists, the file is a duplicate:
  delete it from the inbox, count it in `duplicates`.
- Append parsed rows to `root/"silver"/"mubasher_statements"/"mubasher_statements.parquet"`
  with columns: isin, ticker, statement, line, period_from, period_to, months, value,
  currency, disclosure_url, file_sha256, imported_at. Rows already present with the
  same file_sha256 are not added twice. Atomic write (tmp + replace).
- Return `{"imported": [...], "duplicates": n, "unidentified": [...], "rows_added": n}`.

`main()`: inbox default `~/Downloads`, root `egx_data`; builds `candidates` from
`egx_data/silver/statement_announcements/statement_announcements.parquet` (12-month
and shorter forms: key = (period_start, period_end) as dates; value = net_profit list,
non-null) and `isin_to_ticker` from the securities table (see how `tools/tv_trial.py`
reads it); prints a 3-line summary. Makes **no network request**.

## 3. Tests (made-up files in `tmp_path` only)

`packages/egx/tests/test_mubasher_export.py`:
1. Parses the sample: values scaled ×1e6, parentheses negative, blanks skipped, EPS
   unscaled, dates, months, disclosure URL per column.
2. "Value in Thousands (USD)" → ×1e3 and currency USD; no scale line → ×1.
3. Unknown layout → ValueError.
4. `identify`: unique match on 2 years → isin; matching only 1 year → None; two isins
   matching → None; matches through the "Net income (loss)" line too.

`tests/test_mubasher_import.py`:
5. A sample income statement + a balance sheet modified 5 minutes later are both
   filed under the identified ticker, gzipped, removed from the inbox; the gzip
   decompresses to the original bytes.
6. A filename starting `comi_` is used even when `identify` would fail.
7. Importing the same bytes again → duplicate, no new rows.
8. An unidentifiable file stays in the inbox and is listed.
9. Non-statement CSVs in the inbox are left untouched.

## Acceptance

```
.venv/bin/python -m pytest packages/egx/tests/test_mubasher_export.py tests/test_mubasher_import.py -q
.venv/bin/python -m mypy
```
Never run `tools/omie_mubasher_import.py` itself.

## Out of scope

Any request to Mubasher or anywhere; scheduling; wiring into `filed_earnings` or the
screens (the planner does that after review).
