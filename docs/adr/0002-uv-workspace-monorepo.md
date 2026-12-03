# 2. uv workspace as the monorepo layout

Date: 2026-08-15

## Status

Accepted

## Context

`docs/BRIEF.md` §2 (Phase 0) mandates `uv` for packaging and a "monorepo
workspace layout." The venue and asset-class extensibility seams (§6) imply
several packages over time (`core`, future data-loader, event-study, gold
model, UI) that need to share a lockfile and dependency resolution without
becoming separately-versioned PyPI projects prematurely.

## Decision

- A single `uv` workspace rooted at the repo root, with members under
  `packages/*` (`[tool.uv.workspace]`).
- The root `pyproject.toml` is a **virtual root** (`[tool.uv] package = false`)
  — it exists only to define the workspace and shared dev dependencies
  (pytest, Hypothesis, mypy, pip-licenses), not to be an installable package
  itself.
- Only `packages/core` is created in Phase 0. No other package directories are
  scaffolded ahead of the phase that needs them (per §10: "do not scaffold
  ahead").

## Consequences

- `uv sync` at the repo root resolves and locks the whole workspace in one
  `uv.lock`, which is committed.
- Adding `packages/data`, `packages/event-study`, etc. in later phases is a
  matter of adding a directory with its own `pyproject.toml` — no workspace
  reconfiguration needed.
