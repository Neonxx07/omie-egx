# 24. Phase 3c UI: a rendering layer with an enforced boundary

Date: 2026-08-16

## Status

Accepted.

## Context

docs/BRIEF.md §6 requires UI/logic separation "from commit one": all engine
logic in `packages/`, the Streamlit app "a thin rendering layer that only
calls those packages. No business logic in UI files." §5 constrains the page
itself — one asset, one page, extremely simple, every number traceable,
never BUY/SELL, and an explicit statement of what would invalidate the
thesis.

The hard part is not writing the page. It is that "no business logic in the
UI" erodes the moment someone needs one small calculation and the UI is the
convenient place to put it.

## Decisions

### The boundary is tested, not just documented

`apps/ui/` sits outside `packages/`. `tests/test_ui_architecture.py` parses
the AST of every UI module and fails if it imports anything except
`streamlit`, `core`, or `gold` — **standard library included**. If a UI file
needs `datetime` or `math`, it is almost certainly computing something, and
computing belongs in `packages/`.

The mirror rule is tested too: nothing under `packages/` may import
`streamlit` (or any other frontend framework). Streamlit is a root dev
dependency, deliberately not a dependency of any package, so the research
layer cannot acquire one by accident.

Both directions were mutation-tested — adding `import numpy` and
`from datetime import datetime` to the page made the guard fail, confirming
it is not passing vacuously.

### Judgement calls live in `packages/`, not the page

Two things that look like presentation are actually research integrity, and
were placed accordingly:

- **`core.interpretation.read_divergence`** decides whether the evidence is
  inconclusive. The governing rule — if the uncertainty interval spans zero,
  say so in those words regardless of how large the point estimate looks —
  is a correctness rule, not copy. A large central estimate whose interval
  runs through zero is the single most misleading thing this system could
  display, so it is handled first and explicitly, and tested without
  launching a UI.
- **`gold.research.build_research_view`** assembles the whole page: risks,
  invalidation conditions, provenance, plain-language regime gloss. The UI
  receives a finished view and only decides layout.

Risks and invalidation conditions are derived deterministically from the
model's own recorded limitations. docs/BRIEF.md §7 envisages an adversarial
LLM analyst populating these; that is explicitly a later phase, and until it
exists these come from what the model already knows about itself rather than
from nothing.

### Forbidden-verdict checking uses word boundaries

The first version of the no-BUY/SELL check used substring matching and
immediately produced a false positive: it flagged the *disclaimer* "not a
recommendation to do anything". Substring matching would also flag "net gold
**buy**ing by central banks" and "**hold**ing a non-yielding asset" — both
legitimate.

`core.interpretation.find_verdict_language` therefore matches on word
boundaries, and `recommend` was dropped from the list entirely: forbidding
it bans the safest sentence on the page. A guard that produces false
positives gets weakened by whoever hits it, so precision here protects the
rule.

### `st.cache_resource` on the view

Every valuation logs an `ExperimentRun`. Without caching, each page refresh
would append another entry and inflate the multiple-testing count the log
exists to support. The view is computed once per session.

## Consequences

- The page is testable end-to-end via `streamlit.testing.v1.AppTest`
  (`tests/test_ui_page.py`), so a broken format string or bad attribute
  fails the build rather than waiting for a human to open a browser. The
  assertions check content rules from §5 — required sections, no verdict
  language, inconclusive wording — not layout, which is free to change.
- `testpaths` in `pyproject.toml` was widened from `tests/leakage` to
  `tests`. The UI guards live at `tests/` root and were **not being
  collected** by the default run, which meant they would not have run in CI
  — a guard CI does not collect is not a guard.
- Replacing Streamlit with FastAPI + React should require no change under
  `packages/`. That claim is now enforced by a test rather than asserted in
  a document.
- `apps/ui/` is not under `mypy --strict`, which covers `packages/core` and
  `packages/gold`. The UI holds no logic worth type-checking by design, and
  Streamlit's own annotations are uneven; the boundary test is the guard
  that matters here.
