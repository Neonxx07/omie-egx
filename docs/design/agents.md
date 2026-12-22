# How OMIE's agents are built

**2026-12-21.** For contributors. The list of agents lives in code:
`packages/trader/src/trader/agents/__init__.py` (`CATALOG`, one line each, checked by a
test). Governing ADRs: 0049 (prediction journal), 0050 (research first), 0052 (the
advisor), 0054 (prove the advantage before signals).

## 1. The contract every agent keeps

1. **Code computes, the model writes.** Every figure an agent states comes from a
   table or a tool's output, never from a model's memory or arithmetic.
2. **Output is evidence with its source and date.** A fixed check writes a `Finding`
   (`trader/findings.py`): the claim, the figures, the source table and file hash, and
   `known_at`, the day the market could know it. A reader may only use findings whose
   `known_at` has passed.
3. **Advice is a prediction, scored.** A buy or avoid goes into the prediction journal
   *before* the outcome (`trader/advisor.py`); the journal scores it once, against cash
   and against the stock's own base rate. Until its record beats that bar, the advice
   is labelled unproven.
4. **No agent trades, places orders or publishes advice.** The owner trades at the
   broker. Advice to others would need a licence from Egypt's FRA.
5. **No new signals until one is proven** (ADR 0054). Facts (Sharia index membership,
   insider trades) can be shown; a rule that says buy or sell needs a pre-registered
   test first (`docs/research/atlas/`).

## 2. What we took from `HKUDS/Vibe-Trading` (MIT, README read 2026-12-21)

The full review is §7 of `docs/research/2026-08-29-multi-agent-trading-frameworks.md`.

| Vibe-Trading idea | For OMIE | Status |
|---|---|---|
| One-line tool catalog, detail loaded only when needed | **adopt**: `trader.agents.CATALOG` | built |
| Theses reviewed at 1/3/6 months with prices only up to each review date | **adopt as a test**: later prices never change a journal score | built (`test_prices_after_the_window_never_change_a_score`) |
| Data source shown on every result | **adopt**: every dossier line names its source | built for the new lines; older card lines to follow |
| Owner's rules in a file the agent reads but never edits; recalled memory labelled "not evidence" | **adopt the idea**: the owner's settings and holdings are read-only to agents; journal entries are append-only | already true; keep it |
| Shadow account: replay the owner's real trades under a fixed rule | **modify**: from the holdings file and a trade export, no broker connection | next candidate |
| Walk-forward folds exported with their settings | already stronger in `packages/inference` (Deflated Sharpe, PBO, t > 3.0) | have |
| Multi-agent "desk teams", LLM-written strategy code, live broker trading | **reject**: ADR 0050 §7 and this doc's §1 | — |
| 25 price sources | **reject**: none covers EGX | — |

## 3. The agents being built (roadmap C9)

| agent | state |
|---|---|
| Movement | **built 2026-12-22**: nightly findings for each session's biggest moves; shown on cards for 7 days |
| Whale | insider table nightly; findings wait for the S25 study (insider notices stay forward-only) |
| Macro | **built 2026-12-22**: monthly facts (inflation, real T-bill yield, reserves, pound, Brent, wheat, gold) dated by publication; in the brief and the advisor's notes |
| Fundamentals | nightly since 2026-12-22, after the Movement agent and before the cards |

## 4. Adding an agent (the checklist a pull request is reviewed against)

1. Library code in `packages/<pkg>/src/<pkg>/`, pure where possible: tables in, findings
   or lines out. No network request inside library code.
2. A runner in `tools/` if it needs one, reading only what is already on disk.
3. Tests in `packages/<pkg>/tests/` with **made-up data** (`tmp_path`), never the
   private `egx_data/`. Include one test that the agent uses no data dated after the
   day it is evaluating.
4. One line in `CATALOG`. The catalog test fails if a path is wrong.
5. `mypy` strict passes; the package's tests pass.
6. If it would ever say buy or sell: stop and write a pre-registration first.
