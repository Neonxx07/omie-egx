# Task 013c — the correct 2026 stamp duty as a new cost schedule

`trader.costs.BROKER_2026` charges stamp duty of 0.025% per side. Law No. 153 of 2026
(gazette 28 July 2026, effective 29 July 2026) sets **0.05% on the buyer and 0.05% on the
seller**, and 0.025% each for a same-day round trip (PwC tax summary; EY tax news
2026-1750; KPMG taxnewsflash 2026-09). the broker's own example (EGP 5,000 buy → EGP 11.75)
is consistent with 0.05% per side.

`BROKER_2026` is used by the frozen paper portfolio, so it is **not changed** (that is
an owner decision). Add a second schedule instead.

1. `packages/trader/src/trader/costs.py`: add
   `BROKER_2026_LAW153 = CostSchedule("broker fees + Law 153/2026 stamp duty 0.05% per side, read 2026-11-14", stamp_rate=0.0005, stamp_rate_same_day=0.00025)`
   and export it in `__all__`. Add two lines to the module docstring naming the law and
   saying BROKER_2026 is kept unchanged for the paper portfolio pending the owner.
2. `packages/trader/src/trader/value_quality.py`: `_trade_cost` uses
   `order_cost(value, BROKER_2026_LAW153)`.
3. `packages/trader/tests/test_costs_check.py`: add a test — on an EGP 10,000 order, order_cost under
   BROKER_2026_LAW153 minus order_cost under BROKER_2026 = EGP 2.50 (0.05% vs 0.025%).

Acceptance:
```
.venv/bin/python -m pytest packages/trader/tests/test_costs_check.py packages/trader/tests/test_value_quality.py -q
.venv/bin/python -m mypy
```
