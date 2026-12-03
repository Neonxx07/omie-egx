# Task 013b — B2-VQ engine: holdings must never depend on future prices

Review of task 013 found two defects in `packages/trader/src/trader/value_quality.py`.
Fix only these; touch only that file and `packages/trader/tests/test_value_quality.py`.

1. **Selection uses the future.** `backtest` keeps a selected stock only if
   `_forward_return` finds a close on the exact exit day. A stock that stops trading next
   month is silently dropped, which hides losses. Change `_forward_return` (and its use):
   * entry price = the stock's close on the first of its own sessions ≥ `entry`, at most
     5 market sessions after `entry`; none → the stock cannot be bought this month (it is
     not held; its slot earns the T-bill, as now). This uses only the entry window.
   * exit price = the stock's **last close ≤ exit_day** (a stock that stopped trading is
     valued at its last price). Exit price before the entry date is impossible here since
     the entry close exists.
   * `new_held` = selected stocks that have an entry price. Never filter on the exit.
   * The equal-weighted universe and `group_check` use the same entry/exit rule.
2. **Holding-month quarantine (addendum 2 §1):** a stock with a quarantined session in
   (T, exit_day] is ineligible that month: remove it before selection and from the
   universe and group check. (Registered rule; it is applied as written.)

Tests to add:
* A selected stock with no sessions after entry+2 days → still held; its return is
  last close / entry close − 1 (not dropped).
* A stock whose first own session is 3 sessions after entry → entry at that close; one
  6 sessions after → not held, slot earns the T-bill.
* A quarantined session inside the holding month → stock not held, not in ew_universe.

Acceptance:
```
.venv/bin/python -m pytest packages/trader/tests/test_value_quality.py -q
.venv/bin/python -m mypy
```
Never run the tool.
