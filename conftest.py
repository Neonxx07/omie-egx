"""Shared pytest configuration.

Hypothesis applies a per-example deadline (200ms by default) to catch code
that is pathologically slow. Every property test in ``tests/leakage/``
constructs a fresh ``BitemporalStore`` per example, which creates a DuckDB
database and seeds the structural-break table — fixture setup cost, not the
behaviour under test. That cost is variable enough under load to make the
deadline fire spuriously, which it began doing as the suite grew.

Disabling the deadline is the right call here rather than masking a
regression: nothing in these tests is performance-sensitive, and a leakage
suite that fails intermittently for timing reasons is a suite people learn
to re-run instead of read.
"""

from hypothesis import settings

settings.register_profile("omie", deadline=None)
settings.load_profile("omie")
