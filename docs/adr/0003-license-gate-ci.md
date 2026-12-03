# 3. License gate: pip-licenses denylist in CI

Date: 2026-08-15

## Status

Accepted

## Context

`docs/BRIEF.md` §6 requires: "Zero copyleft dependencies in `packages/`. Any
GPL/AGPL integration lives in `contrib/` under its own license as an optional
install. CI enforces this." §2 (Phase 0) requires CI to fail the build on any
GPL or AGPL dependency.

## Decision

Use [`pip-licenses`](https://pypi.org/project/pip-licenses/) against the
resolved `uv` environment for `packages/` (excluding any future `contrib/`,
which is out of scope for this gate by design):

```bash
uv run pip-licenses --fail-on="GPL;GPL v2;GPL v3;LGPL;AGPL;AGPL v3"
```

This runs as its own CI job/step, separate from lint/typecheck/test, so a
license violation is reported unambiguously rather than buried in test
output.

## Consequences

- License strings reported by PyPI metadata are not always normalized
  (`GPL-3.0-or-later` vs `GNU General Public License v3`); the denylist may
  need broadening as new dependencies are added. This is a known limitation
  of metadata-based license scanning, not a gap specific to this project.
- `contrib/` packages (not yet created — no Phase 0 use case for one) will
  need their own, separate CI job with a different license policy when they
  exist. Not built now, per "do not scaffold ahead."
