"""Shared adapter plumbing.

The run-logging chokepoints moved to ``core.runlog`` when the EGX price
adapter needed them too — they were never gold-specific, only gold-first.
They are re-exported here so existing callers keep working, and so there is
one implementation rather than two that drift.

``run_adapter`` keeps its original name as an alias for
``core.runlog.run_macro_ingestion``.
"""

from core.runlog import (
    current_git_sha,
    run_macro_ingestion as run_adapter,
    run_valuation,
)

__all__ = ["current_git_sha", "run_adapter", "run_valuation"]
