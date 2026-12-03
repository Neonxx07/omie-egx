# Task 012b — combine table: reject impossible announcement dates

Real data showed annual results "announced" on the fiscal year end itself (e.g. 2023-12-31
for a 2023-12-31 year). Full-year results cannot be out that fast; those matches are
mislabelled announcements and would leak future figures into the past.

In `packages/trader/src/trader/combine.py` add `MIN_ANNOUNCE_LAG_DAYS = 14`. An
announcement whose date is less than 14 days after `fiscal_year_end` is ignored, both
for `known_at` and for the EGX cross-check. Nothing else changes.

Add to `packages/trader/tests/test_combine.py`: an announcement 0 days after year end
plus one 40 days after → known_at is the 40-day one; only the 0-day one → fallback +100 days.

Acceptance:
```
.venv/bin/python -m pytest packages/trader/tests/test_combine.py -q
.venv/bin/python -m mypy
```
Never run the tool.
