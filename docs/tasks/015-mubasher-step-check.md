# Task 015 — find Mubasher's adjustment days and explain them (roadmap §11a C0)

Mubasher back-adjusts old closes but its `market_cap` is the real value, so
`implied_shares = market_cap / close` (task 009 table `silver/mubasher_daily`) **steps on
every day Mubasher adjusted**. Find those steps for every stock, match them to known
corporate actions, and quarantine the unexplained ones for the B2-VQ run (addendum 2 §5).
You never read `egx_data/`; tests use made-up frames.

## 1. Add to `tools/omie_mubasher_check_daily.py` (keep `compare` and `main` behaviour)

```python
STEP_THRESHOLD = 0.01
MATCH_SESSIONS = 3
def share_steps(mub: pl.DataFrame, threshold: float = STEP_THRESHOLD) -> pl.DataFrame
def match_steps(steps: pl.DataFrame, actions: pl.DataFrame, sessions: Mapping[str, Sequence[date]],
                tolerance: int = MATCH_SESSIONS) -> pl.DataFrame
```
* `share_steps`: per isin, sorted by trade_date, consecutive rows with both implied_shares
  > 0: `ratio = implied_shares / previous implied_shares`; keep |ratio − 1| > threshold.
  Columns: `isin, trade_date, ratio`.
* `match_steps`: `actions` has `isin, ex_date, kind`. A step is **explained** by an action
  of the same isin whose ex_date is within `tolerance` of the step's position in that
  isin's own session list (`sessions[isin]`, sorted dates; ex_date not a session → use
  the first session on or after it). Adds `explained (bool)`, `matched_kind (str|null)`
  (the nearest action's kind; ties → the earlier).

## 2. New `main()` mode: `--steps`

* Mubasher: `egx_data/silver/mubasher_daily/mubasher_daily.parquet`.
* Actions = union of (a) `egx_data/silver/corporate_actions/corporate_actions.parquet`
  (`isin, ex_date, kind`) and (b) listed-share changes from
  `egx_data/silver/stock_info_history/stock_info_history.parquet`: for each isin sorted by
  trade_date, a row where `listed_shares` differs from the previous non-null value by more
  than 0.5% → `ex_date = trade_date, kind = "listed_shares_change"`.
* Write `egx_data/silver/mubasher_steps/mubasher_steps.parquet` (atomic) with
  `isin, trade_date, ratio, explained, matched_kind`.
* Print: stocks checked, steps, explained by kind, unexplained steps, stocks with any
  unexplained step, and how many explained steps are `cash_dividend` (this answers whether
  Mubasher adjusts for dividends).

## 3. `tools/omie_b2vq.py`

The quarantine passed to `backtest` = the existing gold quarantine **plus** every
unexplained step date from `mubasher_steps.parquet` when that file exists (print how many
were added). Nothing else changes.

## 4. Tests — `tests/test_mubasher_check_daily.py` (add)

1. A series whose implied shares jump ×1.1 once → one step with ratio 1.1; noise of 0.5% → none.
2. An action 2 sessions from the step → explained with its kind; 5 sessions away → not.
3. ex_date on a non-session day → matched via the next session.

## Acceptance
```
.venv/bin/python -m pytest tests/test_mubasher_check_daily.py -q
.venv/bin/python -m mypy
```
Never run the tools.

## Real-data note (planner, 2026-11-14, COMI from the survey; written before any B2-VQ return)

* Our EGX close ÷ Mubasher close for COMI was 1.10 until 2025-12-16 and 1.00 from
  2025-12-17: Mubasher back-adjusted the 1-for-10 bonus on its ex-date. The bonus is
  **missing** from `silver/corporate_actions` (no COMI rows).
* `market_cap / close` stayed 3.378bn across that date: Mubasher's market value is
  back-adjusted with the price (adjusted close × current shares). For a pure bonus or
  split that **equals the true market value at the time**, so E/P = net income /
  market_cap is valid across bonuses and splits.
* So `implied_shares` steps are not bonus days. They are real share-count changes (COMI
  3.217bn in 2019 → 3.405bn in 2026) or data glitches (COMI ±1.1% on 2021-04-28/05-04 and
  2026-02-12/15, reversing within days). Quarantining unexplained steps (§3) removes
  exactly those glitch windows.
* Dividends: COMI's 16 Jun 2026 cash dividend (EGP 5.95, ~4.7%) left the factor at 1.00:
  **Mubasher does not adjust for cash dividends**. B2-VQ returns are price returns, as
  addendum 2 §5 already states.
