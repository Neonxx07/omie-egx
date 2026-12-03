# 1. Record architecture decisions

Date: 2026-08-15

## Status

Accepted

## Context

`docs/BRIEF.md` §10 requires an ADR "for every non-obvious decision, at the
time you make it." This project spans multiple phases and contributors; a
build brief is the *plan*, not the *record of why we deviated from or
concretized it*.

## Decision

We use lightweight ADRs (Nygard format: Context / Decision / Consequences) in
`docs/adr/`, numbered sequentially, one file per decision, never edited after
merge — a reversal gets a new ADR that supersedes the old one.

## Consequences

Every phase boundary in this repo should leave a paper trail of *why*, not
just *what*, independent of git history (which records what changed, not why
it was the right call at the time).
