# Rules for coding agents (OpenCode / DeepSeek)

You implement task files written by the planner (`docs/tasks/NNN-*.md`). Do exactly
what the task file says, nothing more. If the task is unclear or seems wrong, stop and
say so instead of guessing.

## Commands

- Python: always `.venv/bin/python` (3.11). Never `pip install` or change dependencies.
- One test file: `.venv/bin/python -m pytest path/to/test_file.py -q`
- Types (strict): `.venv/bin/python -m mypy`  (must say "no issues found")
- Full suite takes ~3 minutes; run it only when the task says so.

## Layout

- `packages/<name>/src/<name>/` — library code (trader, warehouse, egx, core, news …);
  tests in `packages/<name>/tests/`.
- `tools/` — command-line scripts run by the nightly job; repo-level tests in `tests/`.
- `docs/` — documents. `docs/tasks/` — your task files.

## Hard rules (breaking any of these makes the work unusable)

1. **Touch only the files the task names.** No drive-by refactors, renames or reformatting.
2. **Never open, read, print, copy or edit** `egx_data/`, `omie_egx.duckdb*`, `egx.cookies`,
   `*.cookies`, `.env`, the Keychain, or anything holding keys or market data. Tests use
   `tmp_path` and made-up data only.
3. **No network requests** of any kind (EGX, EODHD, ESTHMR, Yahoo, web). No scraping.
4. **Never edit** ledgers (`*.jsonl`), frozen rules (`RULES`, `RULES_V2`, their SHA-256
   constants), pre-registrations under `docs/research/atlas/`, or ADRs. A change to those
   is a new version, decided by the owner, never by you.
5. **Never invent a number** (a price, ratio, rate, factor, date) in code or docs. Every
   figure comes from data or from the task file.
6. **No look-ahead**: code that evaluates a past date may only use data dated on or before it.
7. **Do not commit, push, or change git config.** Leave changes in the working tree for review.
8. Keep the existing style: type hints everywhere, `from __future__ import annotations`,
   short docstrings saying *why*, plain English in user-facing text.
9. **Device and speed (owner rule, 2026-11-16): nothing gets stuck, nothing overheats,
   nothing is slow.**
   - **Every wait has a limit.** No `timeout=0`, no unbounded `while True`, no wait for an
     event or input that may never come. Each loop ends on a deadline, a count or a budget.
   - **Waiting sleeps.** Poll with `time.sleep` or `wait_for_timeout` (≥ 1 s); never spin.
   - **Everything you start, you stop.** Browsers, subprocesses and files close in
     `finally` (Python) or `trap ... EXIT` (shell), also on errors and Ctrl-C.
   - **Background jobs run at low priority** (`nice -n 10`), one at a time, under a lock.
   - **Light on CPU and RAM:** vectorised polars/numpy instead of Python row loops over big
     tables; read only the needed columns; no whole-table copies in a loop; bounded caches;
     at most 4 worker processes.
   - **A stuck job is a bug:** a long job logs progress and stops itself with a clear
     message when it passes its time limit.

## When you finish

Reply with: the files changed, the exact commands you ran and their last lines of output,
and anything you were unsure about. Do not claim a command passed unless you ran it.
