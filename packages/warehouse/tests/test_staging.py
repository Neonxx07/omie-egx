"""The scheduled job runs from outside ~/Documents. These assert it can.

macOS TCC blocks launchd from the repository, so the capture runtime is
copied to ~/Library/Application Support/OMIE. That copy is only viable while
the capture path stays stdlib-only and the staged module list stays complete
--- both of which are easy to break and silent when broken, because the
failure happens at 17:30 with nobody watching. So both are tested.
"""

from __future__ import annotations

import ast
import json
from datetime import date
from pathlib import Path

from warehouse.daily import capture_all
from warehouse.layout import Warehouse
from warehouse.staging import (
    ENTRY_POINT,
    RUNTIME_MODULES,
    default_staging_root,
    import_staged,
    stage_runtime,
    staged_warehouse,
)

SOURCE = Path(__file__).resolve().parents[1] / "src" / "warehouse"
GOOD = json.dumps({"data": {"data": [{"isin": "EGS60121C018"}]}, "success": True})


def _fetch(url: str, **_: object):
    return (200, GOOD, "")


# ------------------------------------------- the runtime must be complete


def _warehouse_imports(path: Path, *, module_level: bool) -> set[str]:
    """The ``warehouse.*`` modules this file imports.

    ``module_level`` distinguishes the two cases, which have very different
    consequences. A module-level import must be staged or the file cannot be
    imported at all. A function-local import is only paid if that function is
    called --- which is how ``egx_http.make_fetcher`` reaches the browser
    without the scheduled job ever carrying one.
    """
    tree = ast.parse(path.read_text())
    nodes = tree.body if module_level else list(ast.walk(tree))
    found: set[str] = set()
    for node in nodes:
        if isinstance(node, ast.ImportFrom) and (node.module or "").startswith("warehouse"):
            found.add(node.module.split(".")[1])
        elif isinstance(node, ast.Import):
            found.update(
                a.name.split(".")[1] for a in node.names
                if a.name.startswith("warehouse.")
            )
    return found


def test_the_staged_module_list_covers_every_module_level_import() -> None:
    """If someone adds an import to the capture path and does not stage it,
    the scheduled job dies on ImportError at 17:30 and the day is lost."""
    staged = {name[:-3] for name in RUNTIME_MODULES if name != "__init__.py"}
    frontier, seen = set(staged), set()
    while frontier:
        module = frontier.pop()
        seen.add(module)
        source = SOURCE / f"{module}.py"
        if not source.exists():
            continue
        for dependency in _warehouse_imports(source, module_level=True):
            if dependency not in seen:
                frontier.add(dependency)

    missing = seen - staged
    assert not missing, (
        f"the capture path reaches {sorted(missing)}, which is not staged; "
        "add it to RUNTIME_MODULES or the scheduled job will not start"
    )


def test_the_scheduled_job_carries_no_browser() -> None:
    """``egx_http.make_fetcher`` can return a ``BrowserFetcher``, and the
    staged runtime deliberately does not ship ``egx_browser``.

    That is the point, not an oversight. Chromium costs 510 MB against the
    whole capture's 33.9 MB (docs/RESOURCE_BUDGET.md), and the unattended job
    is the one place where that must never be reachable by accident. The
    entry point constructs ``HttpFetcher`` directly rather than calling
    ``make_fetcher``, so the browser branch is never taken; if EGX starts
    rejecting plain clients, the operator runs ``daily --browser`` by hand.
    """
    assert "egx_browser.py" not in RUNTIME_MODULES
    assert "make_fetcher" not in ENTRY_POINT, (
        "the entry point must construct HttpFetcher directly; make_fetcher "
        "can reach a browser the staged runtime does not have"
    )
    reachable = _warehouse_imports(SOURCE / "egx_http.py", module_level=True)
    assert "egx_browser" not in reachable, (
        "egx_browser became a module-level import of egx_http; the staged "
        "runtime would now fail to start"
    )


def test_the_capture_path_needs_nothing_outside_the_standard_library() -> None:
    """The whole staging approach rests on this. A third-party import here
    would mean staging a virtualenv too, which defeats the point."""
    import sys

    stdlib = set(sys.stdlib_module_names)
    for name in RUNTIME_MODULES:
        source = SOURCE / name
        for node in ast.walk(ast.parse(source.read_text())):
            roots: set[str] = set()
            if isinstance(node, ast.Import):
                roots = {a.name.split(".")[0] for a in node.names}
            elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
                roots = {node.module.split(".")[0]}
            outside = {r for r in roots if r not in stdlib and r != "warehouse"}
            assert not outside, f"{name} imports {sorted(outside)}, which is not stdlib"


def test_the_entry_point_imports_only_what_is_staged() -> None:
    for node in ast.walk(ast.parse(ENTRY_POINT)):
        if isinstance(node, ast.ImportFrom) and (node.module or "").startswith("warehouse."):
            assert f"{node.module.split('.')[1]}.py" in RUNTIME_MODULES


# ------------------------------------------------------------- staging out


def test_staging_writes_a_runnable_tree(tmp_path: Path) -> None:
    entry = stage_runtime(SOURCE, tmp_path)
    assert entry.exists()
    for name in RUNTIME_MODULES:
        assert (tmp_path / "runtime" / "warehouse" / name).exists()


def test_staging_refuses_an_incomplete_source(tmp_path: Path) -> None:
    """Better a loud failure at install time than a silent one at 17:30."""
    import pytest

    empty = tmp_path / "nothing"
    empty.mkdir()
    with pytest.raises(FileNotFoundError):
        stage_runtime(empty, tmp_path / "out")


def test_restaging_overwrites_rather_than_leaving_stale_code(tmp_path: Path) -> None:
    stage_runtime(SOURCE, tmp_path)
    staged = tmp_path / "runtime" / "warehouse" / "daily.py"
    staged.write_text("# stale\n")
    stage_runtime(SOURCE, tmp_path)
    assert staged.read_text() == (SOURCE / "daily.py").read_text()


def test_the_staging_root_is_outside_every_tcc_protected_location() -> None:
    """Documents, Desktop and Downloads are the ones launchd cannot reach."""
    root = str(default_staging_root())
    for protected in ("/Documents", "/Desktop", "/Downloads"):
        assert protected not in root


# ------------------------------------------------------------- importing in


def _staged_run(tmp_path: Path, day: date) -> Warehouse:
    staged = staged_warehouse(tmp_path)
    capture_all(staged, _fetch, capture_date=day)
    return staged


def test_a_staged_capture_is_imported(tmp_path: Path) -> None:
    _staged_run(tmp_path, date(2026, 10, 8))
    repo = Warehouse(root=tmp_path / "repo")
    report = import_staged(repo, tmp_path)
    assert report.imported == ["2026-10-08"]
    assert (repo.raw / "daily" / "2026-10-08" / "market-watch.json").exists()


def test_importing_twice_does_not_duplicate_or_overwrite(tmp_path: Path) -> None:
    _staged_run(tmp_path, date(2026, 10, 8))
    repo = Warehouse(root=tmp_path / "repo")
    import_staged(repo, tmp_path)
    second = import_staged(repo, tmp_path)
    assert second.imported == []
    assert second.already_present == ["2026-10-08"]


def test_an_existing_day_is_left_alone_unless_overwrite_is_asked_for(tmp_path: Path) -> None:
    """The repository copy may already be migrated downstream; replacing it
    silently would make bronze disagree with raw."""
    _staged_run(tmp_path, date(2026, 10, 8))
    repo = Warehouse(root=tmp_path / "repo")
    import_staged(repo, tmp_path)
    marker = repo.raw / "daily" / "2026-10-08" / "market-watch.json"
    marker.write_text("EDITED")

    import_staged(repo, tmp_path)
    assert marker.read_text() == "EDITED"
    import_staged(repo, tmp_path, overwrite=True)
    assert marker.read_text() != "EDITED"


def test_the_index_is_merged_not_replaced(tmp_path: Path) -> None:
    """The repo may hold days captured interactively that staging never saw."""
    repo = Warehouse(root=tmp_path / "repo")
    capture_all(repo, _fetch, capture_date=date(2026, 10, 1))
    _staged_run(tmp_path, date(2026, 10, 8))

    import_staged(repo, tmp_path)
    index = json.loads((repo.manifests / "daily_index.json").read_text())
    assert sorted(index) == ["2026-10-01", "2026-10-08"]


def test_the_days_manifest_travels_with_the_capture(tmp_path: Path) -> None:
    _staged_run(tmp_path, date(2026, 10, 8))
    repo = Warehouse(root=tmp_path / "repo")
    import_staged(repo, tmp_path)
    assert (repo.manifests / "daily_2026-10-08.json").exists()


def test_importing_from_an_empty_staging_root_is_not_an_error(tmp_path: Path) -> None:
    """The scheduled job may simply not have run yet."""
    report = import_staged(Warehouse(root=tmp_path / "repo"), tmp_path / "nothing")
    assert report.imported == [] and report.files == 0


def test_import_is_one_directional(tmp_path: Path) -> None:
    """Staged captures are the original evidence and are never modified."""
    staged = _staged_run(tmp_path, date(2026, 10, 8))
    before = sorted(p.name for p in (staged.raw / "daily" / "2026-10-08").iterdir())
    import_staged(Warehouse(root=tmp_path / "repo"), tmp_path)
    after = sorted(p.name for p in (staged.raw / "daily" / "2026-10-08").iterdir())
    assert before == after
