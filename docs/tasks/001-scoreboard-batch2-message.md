# Task 001 — correct the scoreboard's stale "Batch 2 cannot run" message

**Why:** the monthly scoreboard says Batch 2 waits for "the key in the Keychain". The key
has been stored since 2026-11-08 and the EODHD free-tier trial has run (it failed, 9 of 18).
What blocks Batch 2 now is price history: the free plan serves only one year.

## Change

File: `tools/omie_scoreboard.py`, function `_data`, the `board.risks.append(...)` inside
`if held < 200:`. Replace the message text with exactly:

```
f"Batch 2 cannot run: price history for {held} stocks, 200 needed. EODHD's free plan "
"serves one year and its trial failed on 2026-11-08 (egx_data/research/"
"eodhd_trial_2026-11-08.md); full history needs the owner's decision on a paid month "
"(ROADMAP_2027 §9)"
```

Nothing else in the file changes.

## Test (new file)

Create `tests/test_scoreboard_data.py` with one test,
`test_batch2_risk_names_the_real_blocker(tmp_path, monkeypatch)`:

- Make a fake market of 3 objects, each with an attribute `dates` holding 250 items
  (e.g. `types.SimpleNamespace(dates=list(range(250)))`).
- `monkeypatch.setattr("trader.data.load_market", lambda root: fake_market)`.
- If `filed_earnings` or `tbill_auctions` fail on an empty `tmp_path`, monkeypatch them
  too (`trader.filed_earnings.filed_earnings` → `lambda root: {}`,
  `trader.eye.tbill_auctions` → `lambda root: {}`). Do not create real data files.
- Import with `sys.path.insert(0, "tools")` as other tests in `tests/` do (check one first),
  then build `Scoreboard("2026-11", date(2026, 11, 14), [])` from `trader.scoreboard` and
  call `omie_scoreboard._data(tmp_path, board)`.
- Assert one risk starts with `"Batch 2 cannot run: price history for 3 stocks, 200 needed."`
  and that no risk contains `"awaits the key"`.

## Acceptance (run all three, report the last lines)

```
.venv/bin/python -m pytest tests/test_scoreboard_data.py -q
.venv/bin/python -m pytest packages/trader/tests/test_scoreboard.py tests/test_paper_v2_gate.py -q
.venv/bin/python -m mypy
```

## Out of scope

Any other message, function or file. Do not run the scoreboard against real data.
