from __future__ import annotations

from pathlib import Path

from trader.agents import CATALOG

REPO = Path(__file__).resolve().parents[3]


def test_every_catalog_path_exists_and_names_are_unique() -> None:
    assert len({a.name for a in CATALOG}) == len(CATALOG)
    for a in CATALOG:
        assert (REPO / a.code).is_file(), a.code
        assert (REPO / a.runner).is_file(), a.runner
        assert a.runs in ("nightly", "on demand"), a.name
        assert a.does.strip() and "\n" not in a.does, a.name
