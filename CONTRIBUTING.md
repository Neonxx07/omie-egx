# Contributing to OMIE

Welcome. Issues and pull requests are welcome in English or Arabic.

## Set up (about 5 minutes)

Needs [`uv`](https://docs.astral.sh/uv/) and Python 3.11+, on macOS or Linux.

```bash
uv sync --all-packages --all-extras
uv run pytest -q          # every test uses made-up data; no market data needed
uv run mypy               # strict; must say "no issues found"
```

## Where things are

| path | what |
|---|---|
| `packages/<name>/src/<name>/` | library code (`trader`, `warehouse`, `egx`, `news`, `core`, …) |
| `packages/<name>/tests/` | that package's tests |
| `tools/` | scripts the nightly run calls; repo-level tests in `tests/` |
| `docs/design/agents.md` | how agents are built, and the checklist for adding one |
| `docs/adr/` | every design decision and why |
| `docs/research/` | pre-registered studies and their results, failures included |

Good first areas: a new fixed check in an agent (see `docs/design/agents.md` §4), a
parser test for an EGX wording we do not read yet, or a documentation fix.

## Rules a pull request must keep

1. **No data in git.** Never commit market data, `egx_data/`, databases, cookies,
   `.env`, API keys or anyone's holdings. Tests build their own made-up data in
   `tmp_path`.
2. **No network in tests.** A test that needs a page uses a saved, made-up fixture.
3. **No invented numbers.** Every figure in code or docs comes from data or a cited source.
4. **No look-ahead.** Code that evaluates a past day uses only data dated on or before it.
5. **Append-only records stay append-only.** Never edit a ledger (`*.jsonl`), a frozen
   rule or its hash, a pre-registration or an ADR; a change is a new version.
6. **No trading.** OMIE never places orders. A rule that says buy or sell needs a
   pre-registered test first (ADR 0054).
7. **Small and typed.** Type hints everywhere, `from __future__ import annotations`,
   short docstrings saying *why*, plain English in anything a user reads.

Contributions are made under the Developer Certificate of Origin: sign off each commit
(`git commit -s`). See [`GOVERNANCE.md`](GOVERNANCE.md) §3. Coding agents follow
[`AGENTS.md`](AGENTS.md) as well.
