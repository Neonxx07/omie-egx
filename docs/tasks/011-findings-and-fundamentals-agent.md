# Task 011 — the findings table, and the first agent: Fundamentals

Design: `docs/design/omie-blend.md`. Every agent writes **findings** into one table; the
blend reads only that table. This task builds the table and the first agent. The agent
is **code, not a language model**: it applies fixed checks to the statements table and
writes what it sees, with the figures, the source and when the market could know it.
You never read `egx_data/`; tests use made-up data.

## 1. `packages/trader/src/trader/findings.py` (new)

```python
KINDS = ("fundamental", "event", "movement", "macro")
TIERS = ("direct", "indirect", "none")

@dataclass(frozen=True)
class Finding:
    isin: str
    ticker: str
    agent: str          # e.g. "fundamentals"
    kind: str           # one of KINDS
    check: str          # short id, e.g. "cfo_below_net_income_2y"
    claim: str          # one plain-English sentence built from the figures
    figures: Mapping[str, float]   # from data only
    period_to: date | None
    known_at: date      # when the market could know it
    source: str         # table or file the figures came from
    source_sha256: str  # sha256 of the source rows/file ("" if not available)
    evidence_tier: str  # one of TIERS

def finding_id(f: Finding) -> str   # sha256 of isin|agent|check|period_to, first 16 hex
def validate(f: Finding) -> None    # ValueError: unknown kind/tier, empty claim, known_at before period_to, NaN/inf figure
def write_findings(root: Path, findings: Sequence[Finding], *, now: datetime) -> dict[str, int]
def read_findings(root: Path, *, as_of: date | None = None) -> pl.DataFrame
```
* Table: `root/"silver"/"findings"/"findings.parquet"`, columns: `finding_id, isin, ticker,
  agent, kind, check, claim, figures_json, period_to, known_at, source, source_sha256,
  evidence_tier, first_written_at, last_written_at`.
* `write_findings`: validate each; same `finding_id` already present → keep
  `first_written_at`, update the rest and `last_written_at`; atomic write (tmp + replace).
  Return `{"added": n, "updated": n}`.
* `read_findings(as_of=d)` returns only rows with `known_at <= d` (no look-ahead).

## 2. `packages/trader/src/trader/agents/fundamentals.py` (new; add `agents/__init__.py`)

`fundamental_findings(statements: pl.DataFrame) -> list[Finding]` — pure. Input is
`silver/mubasher_statements` (`isin, ticker, statement, line, period_to, months, value,
file_sha256`). Use **12-month rows only**; if a (isin, statement, line, period_to) appears
more than once, take the row from the latest `file_sha256` order given (last one wins).

Exact line names (most companies have them; skip a company-year that lacks one):
* `Net income (loss)` (Income Statement)
* `Cash flow from operations CFO` (Cash Flow)
* `Total equity`, `Total Assets`, `Total liabilities` (Balance Sheet)

`known_at` = `period_to` + 100 days (until EGX announcement dates are joined — a later task).
`source` = `"silver/mubasher_statements"`; `source_sha256` = the file_sha256 of the newest
row used; tier `"direct"`; kind `"fundamental"`; agent `"fundamentals"`.

Checks (one finding per company per year where it holds; figures are the values used):
1. `cfo_below_net_income_2y`: in year Y and Y−1, net income > 0 and CFO < net income.
   Claim: `"Operating cash flow was below net income in {Y-1} and {Y}."`
2. `negative_equity`: Total equity < 0 at year end Y.
   Claim: `"Total equity was negative at the end of {Y}."`
3. `profit_turn`: net income ≤ 0 in Y−1 and > 0 in Y (`"turned to profit"`), or > 0 in
   Y−1 and ≤ 0 in Y (`"turned to loss"`). Check ids `profit_turn_up` / `profit_turn_down`.
4. `balance_sheet_gap`: |Total Assets − (Total liabilities + Total equity)| > 0.01 × Total
   Assets. Claim: `"The balance sheet does not add up in {Y}."` (a data-quality flag).

No thresholds other than these. No scores, no ranking, no advice in claims.

## 3. `tools/omie_agent_fundamentals.py` (new)

`main()`: read `egx_data/silver/mubasher_statements` (all parquet files in it), run
`fundamental_findings`, `write_findings(Path("egx_data"), ...)`, print counts per check.
No network.

## 4. Tests (made-up data only)

`packages/trader/tests/test_findings.py`:
1. `validate` rejects an unknown kind, an empty claim, `known_at` before `period_to`, a NaN figure.
2. Write two findings, write one again changed → `added` 2 then `updated` 1;
   `first_written_at` kept.
3. `read_findings(as_of=...)` hides a finding whose `known_at` is later.

`packages/trader/tests/test_agent_fundamentals.py`:
4. A company with CFO < net income in 2 years → one `cfo_below_net_income_2y` for the second
   year, figures right, `known_at` = period_to + 100 days.
5. Negative equity; profit turn up and down; balance-sheet gap; a company missing a line → no
   finding for that check, no error.
6. A 3-month row is ignored.

## Acceptance

```
.venv/bin/python -m pytest packages/trader/tests/test_findings.py packages/trader/tests/test_agent_fundamentals.py -q
.venv/bin/python -m mypy
```
Never run the tool.
