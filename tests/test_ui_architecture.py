"""Enforces the UI/logic separation docs/BRIEF.md §6 demands "from commit
one": all engine logic in ``packages/``, the Streamlit app a thin rendering
layer that only calls those packages.

A convention nobody checks is a convention that erodes. This checks it.
"""

import ast
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
UI_DIR = REPO_ROOT / "apps" / "ui"
PACKAGES_DIR = REPO_ROOT / "packages"

def _workspace_package_roots() -> set[str]:
    """Importable top-level names of every package under ``packages/``.

    Derived from the filesystem rather than hardcoded, so adding a package
    does not silently require loosening this guard by hand — and so the guard
    keeps rejecting everything that is not a workspace package.
    """
    roots: set[str] = set()
    for src in PACKAGES_DIR.glob("*/src/*"):
        if src.is_dir() and (src / "__init__.py").exists():
            roots.add(src.name)
    return roots


# The only things a UI module may import: Streamlit, plus the OMIE packages.
ALLOWED_UI_IMPORT_ROOTS = {"streamlit"} | _workspace_package_roots()

# Modules that must never appear in packages/ -- if research code imports
# the UI framework, swapping the frontend stops being a swap.
FRONTEND_MODULES = {"streamlit", "flask", "fastapi", "django", "dash", "gradio"}


def _python_files(directory: Path) -> list[Path]:
    return sorted(p for p in directory.rglob("*.py") if "__pycache__" not in p.parts)


def _imported_roots(path: Path) -> set[str]:
    """Top-level module name of every import in a file."""
    tree = ast.parse(path.read_text(), filename=str(path))
    roots: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                roots.add(alias.name.split(".")[0])
        elif isinstance(node, ast.ImportFrom):
            # A relative import has no module root to police; level > 0 means
            # it stays inside the UI package, which is fine.
            if node.level == 0 and node.module:
                roots.add(node.module.split(".")[0])
    return roots


def test_ui_directory_exists_and_has_modules() -> None:
    """Guards against this whole suite silently passing because the UI moved
    or was renamed."""
    assert UI_DIR.is_dir(), f"expected a UI directory at {UI_DIR}"
    assert _python_files(UI_DIR), "no Python modules found under apps/ui"


def test_allowed_import_roots_are_discovered_not_assumed() -> None:
    """If package discovery silently returned nothing, the UI guard would
    still pass while permitting only Streamlit — or, worse, a typo in the
    glob would make it permit everything. Pin the expectation."""
    roots = _workspace_package_roots()

    assert {"core", "gold", "research"} <= roots, f"package discovery found only {roots}"
    assert "streamlit" not in roots, "Streamlit must not be a workspace package"


@pytest.mark.parametrize("path", _python_files(UI_DIR), ids=lambda p: p.name)
def test_ui_modules_import_only_streamlit_and_packages(path: Path) -> None:
    """The core architectural rule: a UI module may import Streamlit and the
    OMIE packages, and nothing else.

    Standard-library imports are excluded too, deliberately. If a UI file
    needs ``datetime`` or ``statistics`` it is almost certainly computing
    something, and computing is what ``packages/`` is for.
    """
    offending = _imported_roots(path) - ALLOWED_UI_IMPORT_ROOTS

    assert not offending, (
        f"{path.relative_to(REPO_ROOT)} imports {sorted(offending)}, which is outside the "
        f"UI's allowed set {sorted(ALLOWED_UI_IMPORT_ROOTS)}. Business, research or formatting "
        "logic belongs in packages/, not in the rendering layer."
    )


@pytest.mark.parametrize(
    "path", _python_files(PACKAGES_DIR), ids=lambda p: f"{p.parent.name}/{p.name}"
)
def test_packages_never_import_a_frontend_framework(path: Path) -> None:
    """The mirror image of the rule. Research code that imports Streamlit
    would make the frontend impossible to replace without touching the
    engine."""
    offending = _imported_roots(path) & FRONTEND_MODULES

    assert not offending, (
        f"{path.relative_to(REPO_ROOT)} imports {sorted(offending)}. Nothing in packages/ may "
        "depend on a UI framework."
    )


def test_ui_contains_no_arithmetic_on_research_quantities() -> None:
    """A weaker but useful smell check: the UI should not be doing its own
    statistics.

    Formatting arithmetic (``* 100`` to render a percentage) is legitimate
    presentation and is allowed. What is not allowed is importing a numerical
    library to do work the model should have done.
    """
    for path in _python_files(UI_DIR):
        roots = _imported_roots(path)
        assert not roots & {"numpy", "scipy", "pandas", "statsmodels", "math"}, (
            f"{path.relative_to(REPO_ROOT)} imports a numerical library; computation belongs in packages/"
        )
