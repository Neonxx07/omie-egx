# Task 002 — v2's ranking as a pure function on a panel (first piece of the Batch 2 engine)

**Why:** Batch 2 (`docs/research/atlas/batch2_addendum_2026-11-08.md` §1) must test the
*same* rule the live v2 portfolio uses. Today the rule lives inside
`trader.value_v2.filed_value_screen`, which reads files itself. The backtest needs the
rule as a function that takes the data as arguments, so the live screen and the
backtest can share one implementation. This task creates that function and proves it
gives **identical** results. It does not change the live screen.

## Create `packages/trader/src/trader/value_core.py`

```python
REQUIRED_COLUMNS: tuple[str, ...] = (
    "isin", "reuters", "sector", "trade_date", "close", "value_traded",
    "market_cap", "pe", "dividend_yield",
)

def filed_value_from_panel(
    hist: pl.DataFrame,
    *,
    earnings_at: Callable[[date], Mapping[str, FiledEarnings]],
    results_at: Callable[[date], Mapping[str, Sequence[str]]],
    quarantined_since: Mapping[str, date] | None = None,
) -> list[ValueRow]:
```

- `hist` has the columns of `silver/stock_info_history` and is **already limited by
  the caller** to rows on or before the data date. The function never reads a file.
- If a column in `REQUIRED_COLUMNS` is missing: `raise ValueError` whose message
  names every missing column. Extra columns are ignored.
- An empty `hist`, or one with no trade date having `MIN_SESSION_ROWS` rows → `[]`.
- Body: copy the logic of `filed_value_screen` from `counts = hist.group_by(...)` to
  the final `return sorted(...)`, **unchanged**, except:
  - `filed_earnings(root, as_of=t)` becomes `earnings_at(t)`;
  - `_results_flags(root, as_of=t)` becomes `results_at(t)`;
  - `results.get(isin, [])` must still give a list (wrap with `list(...)`).
- Call `earnings_at` and `results_at` **exactly once each, with `t`** (the data date).
  This is the no-look-ahead guarantee the backtest relies on.
- Import the constants (`WINDOW`, `MIN_VALUE_TRADED`, `MIN_TRADED_SHARE`,
  `STALE_TRADE_DAYS`, `SUSPICIOUSLY_CHEAP`, `STEEP_FALL`, `MIN_SESSION_ROWS`,
  `MIN_SECTOR_PEERS`) and nothing else from `trader.value_v2`; `ValueRow` and
  `_pct_rank` from `trader.value`; `FiledEarnings` from `trader.filed_earnings`.
  Never redefine a constant.
- `import polars as pl` at module top is fine. Module docstring: two or three
  sentences saying why it exists (shared by the live screen and the Batch 2 backtest;
  takes data, reads nothing). `__all__ = ["REQUIRED_COLUMNS", "filed_value_from_panel"]`.

**Do not edit `value_v2.py`** (the planner switches it over in a later task).

## Create `packages/trader/tests/test_value_core.py`

Reuse the helpers `write`, `fy`, `isin`, `SESSIONS`, `T` from
`packages/trader/tests/test_value_v2.py` (`from test_value_v2 import ...` works under
pytest; if it does not, copy them and say so). A helper in your test file:

```python
def core(root: Path, as_of: date | None = None) -> list[ValueRow]:
    hist = pl.read_parquet(root / "silver" / "stock_info_history" / "stock_info_history.parquet")
    if as_of is not None:
        hist = hist.filter(pl.col("trade_date") <= as_of)
    return filed_value_from_panel(
        hist,
        earnings_at=lambda d: filed_earnings(root, as_of=d),
        results_at=lambda d: _results_flags(root, as_of=d),
        quarantined_since=...,  # same dict passed to filed_value_screen in that test
    )
```

Tests (each asserts `core(...) == filed_value_screen(...)` on the same tmp data, plus
`len(...) > 0` so an empty-equals-empty pass is impossible, except where noted):

1. `test_same_ranking_as_the_live_screen` — forms for stocks 1–6 with different
   profits, `pe={1: 2.0}`.
2. `test_same_with_illiquid_and_rarely_traded_stocks` — `vt={7: 1e5}`, `skip={8: 5}`,
   forms for stocks 1–8.
3. `test_same_flags_with_a_quarantine_and_a_low_pe` — a quarantine dict
   `{isin(2): SESSIONS[3]}` and a form giving stock 3 a filed P/E below 3
   (market cap is EGP 1bn, so a profit of 400e6 → P/E 2.5); assert the rows'
   `flags` are non-empty for stocks 2 and 3 as well as equality.
4. `test_same_on_an_earlier_data_date` — compare with `as_of=SESSIONS[6]` on both.
5. `test_data_is_asked_for_only_at_the_data_date` — wrap `earnings_at` and
   `results_at` to record the dates they receive; after the call assert each list
   equals `[T]`.
6. `test_missing_columns_are_named` — drop `market_cap` and `close`;
   `pytest.raises(ValueError)` and both names appear in the message.
7. `test_an_empty_panel_gives_nothing` — `hist.head(0)` → `[]` (no `len > 0` here).

## Acceptance (run all, report the last lines)

```
.venv/bin/python -m pytest packages/trader/tests/test_value_core.py -q
.venv/bin/python -m pytest packages/trader/tests/test_value_v2.py packages/trader/tests/test_value.py -q
.venv/bin/python -m mypy
```

## Out of scope

`value_v2.py`, `paper.py`, any tool in `tools/`, any data file, the backtest itself.
