# Task 004 — cash-or-market switch engine (pure functions) for pilot P2

Rules: `docs/research/atlas/old_data_review_2026-11-14.md` §P2. You build only the
engine; the planner runs it on real data. Made-up data in tests only.

## Create `packages/trader/src/trader/cash_switch.py`

All series are monthly, keyed by `str` month "YYYY-MM", month-end values.

```python
def months_between(first: str, last: str) -> list[str]   # inclusive, "YYYY-MM"

def lagged(series: Mapping[str, float], month: str, lag: int) -> float | None:
    """Value at `month` minus `lag` months, or None."""

# Signals: return True = HOLD T-BILLS in the month AFTER `month`; None = not computable.
def signal_trend(index: Mapping[str, float], month: str, window: int = 10) -> bool | None:
    # index[month] < mean of index over the `window` months ending at `month` (inclusive);
    # None if any of those months is missing.
def signal_reserves(reserves: Mapping[str, float], month: str, lag: int = 2, span: int = 6) -> bool | None:
    # reserves[month-lag] < reserves[month-lag-span]
def signal_realrate(tbill_pct: Mapping[str, float], cpi: Mapping[str, float], month: str,
                    lag: int = 2, threshold: float = 5.0) -> bool | None:
    # inflation = (cpi[month-lag] / cpi[month-lag-12] - 1) * 100;
    # True when tbill_pct[month] - inflation > threshold
def signal_fx(egp_per_usd: Mapping[str, float], month: str, span: int = 3, threshold: float = 0.05) -> bool | None:
    # egp_per_usd[month] / egp_per_usd[month-span] - 1 > threshold

@dataclass(frozen=True)
class SwitchResult:
    months: tuple[str, ...]          # the months HELD (each month after a decision)
    in_cash: tuple[bool, ...]
    monthly: tuple[float, ...]       # switched portfolio's return each held month, after costs
    always_index: tuple[float, ...]
    always_cash: tuple[float, ...]
    switches: int

def run_switch(index: Mapping[str, float], tbill_pct: Mapping[str, float],
               signal: Callable[[str], bool | None], first: str, last: str, *,
               cost: float = 0.005) -> SwitchResult:
```

`run_switch` rules:
- For each decision month `m` from `first` to the month before `last`: held month
  `h` = next month. Index return = index[h] / index[m] − 1. Cash return =
  tbill_pct[m] / 100 / 12 (the yield known at the decision). Skip `h` if either is
  missing.
- `signal(m)` None → keep the previous position (start invested).
- A change of position from the previous held month costs `cost`, subtracted from
  that month's return; count it in `switches`.

```python
def annualised(monthly: Sequence[float]) -> float          # prod(1+r)^(12/n) - 1
def worst_window(monthly: Sequence[float], months: int = 12) -> float | None  # min compounded return over any run of `months`
def max_drawdown(monthly: Sequence[float]) -> float          # <= 0
def to_usd(monthly_egp: Sequence[float], months: Sequence[str],
           egp_per_usd: Mapping[str, float]) -> tuple[float, ...]
    # (1 + r) * rate[prev month] / rate[month] - 1 ; ValueError if a rate is missing
```

Docstring: why (pilot P2), and that every signal reads only data dated at or before
the decision month (lags model publication delays). Type hints, `__all__`.

## Create `packages/trader/tests/test_cash_switch.py` (made-up series)

1. `months_between` across a year end; `lagged` hits and misses.
2. Each signal: one True case, one False case, one None case (missing data).
3. **Look-ahead guard**: for each signal, changing any value dated after the decision
   month leaves the signal unchanged; for reserves/realrate, so does changing the
   value at `month` and `month-1` (the lag).
4. `run_switch` with a signal always False equals the index's returns; always True
   equals cash returns; an alternating signal charges `cost` on each change and
   counts switches.
5. The position decided at `m` is applied to month `m+1` only (hand-built 4-month case).
6. `annualised`, `worst_window` (None when too short), `max_drawdown` on hand-computed
   examples; `to_usd` hand example and missing-rate ValueError.

## Acceptance

```
.venv/bin/python -m pytest packages/trader/tests/test_cash_switch.py -q
.venv/bin/python -m mypy
```

## Out of scope

Reading any file, `tools/`, any existing module.
