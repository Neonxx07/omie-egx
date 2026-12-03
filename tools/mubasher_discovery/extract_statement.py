"""Compatibility shim. The parser now lives in the package.

Production code must not import from ``tools/``, so the implementation moved
to ``egxdata.providers.mubasher_parse``. This re-export keeps the discovery
scripts in this directory working.
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "packages" / "egx" / "src"))

from egxdata.providers.mubasher_parse import (  # noqa: F401,E402
    NotFound,
    UnsafeLiteral,
    extract,
    line_items,
    parse_object,
)
