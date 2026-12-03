# Task 014 — a 10,000 EGP paper test beside v1, from tonight

Owner, 2026-11-14: "… you are testing it … until next month we need to
know how our strategy is actually performing in reality." It is a **paper** test run by
OMIE (no orders, no broker). Same rules as v1 except the capital, so the gap to v1 shows
what small size costs (whole shares, the fixed EGP 2 per order).

Touch only `tools/omie_paper.py` and `tests/test_omie_paper_10k.py` (new). Do not edit
`packages/trader/src/trader/paper.py` or any ledger.

1. In `tools/omie_paper.py`:
   ```python
   RULES_10K = {**RULES, "name": "value top 10, monthly, equal weight — EGP 10,000 test",
                "initial_capital_egp": 10_000.0, "started": "2026-11-14",
                "purpose": "owner's 10k reality test: v1 rules at small size"}
   LEDGER_FILE_10K = Path("paper") / "value_top10_v1_10k.jsonl"
   def update_10k(root: Path = ROOT) -> list[str]
   ```
   `update_10k` is `update_v2` with v1's screen (`value_screen`), `RULES_10K` and
   `LEDGER_FILE_10K`, and no approval gate. It returns `report(lg, RULES_10K) +
   usd_line(root, lg)` preceded by a header line `"  Paper test EGP 10,000:"`.
   `update()` appends `update_10k(root)` after `update_v2(root)`.
2. CLI: `--10k` prints `report(PaperLedger(ROOT / LEDGER_FILE_10K), RULES_10K)` when the
   ledger exists, otherwise "10k test not started yet". `--verify` also verifies the 10k
   ledger when it exists (print which ledger each problem is in).
3. `tests/test_omie_paper_10k.py` (tmp_path, made-up data only; reuse the helpers the
   existing paper tests use if any — look in `tests/` and `packages/trader/tests/` for
   how `advance` is tested): `RULES_10K` differs from `RULES` only in the four keys
   above; its hash differs from v1's; `update_10k` on a tmp root with no data does not
   raise and does not touch the v1 ledger file.

Acceptance:
```
.venv/bin/python -m pytest tests/test_omie_paper_10k.py -q
.venv/bin/python -m mypy
```
Never run the tool.
