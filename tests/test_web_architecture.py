"""The website (``apps/web``) is a thin layer over the OMIE packages.

Like the Streamlit rule in ``test_ui_architecture.py``: the web app may import
its web stack, the OMIE workspace packages and the standard library — and no
numerical or data-frame library, so engine logic cannot drift into it. It
must also never become public by configuration.
"""

from __future__ import annotations

import ast
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
WEB_DIR = REPO_ROOT / "apps" / "web" / "src" / "omie_web"
PACKAGE_ROOTS = {p.name for p in (REPO_ROOT / "packages").glob("*/src/*") if (p / "__init__.py").exists()}
WEB_STACK = {"fastapi", "starlette", "jinja2", "sqlalchemy", "alembic", "uvicorn", "pydantic", "omie_web"}
FORBIDDEN = {"numpy", "polars", "pandas", "scipy", "statsmodels", "duckdb"}


def _roots(path: Path) -> set[str]:
    roots: set[str] = set()
    for node in ast.walk(ast.parse(path.read_text(), filename=str(path))):
        if isinstance(node, ast.Import):
            roots.update(a.name.split(".")[0] for a in node.names)
        elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
            roots.add(node.module.split(".")[0])
    return roots


WEB_FILES = sorted(p for p in WEB_DIR.rglob("*.py") if "__pycache__" not in p.parts)


def test_the_web_app_exists() -> None:
    assert WEB_FILES, "no modules under apps/web/src/omie_web"


@pytest.mark.parametrize("path", WEB_FILES, ids=lambda p: str(p.relative_to(WEB_DIR)))
def test_web_imports_only_its_stack_packages_and_stdlib(path: Path) -> None:
    roots = _roots(path)
    assert not roots & FORBIDDEN, f"{path.name} imports {sorted(roots & FORBIDDEN)}: engine logic belongs in packages/"
    unknown = {r for r in roots if r not in WEB_STACK | PACKAGE_ROOTS and r not in sys.stdlib_module_names
               and r != "__future__"}
    assert not unknown, f"{path.name} imports {sorted(unknown)}"


def test_no_public_mode_can_be_configured() -> None:
    settings = (WEB_DIR / "settings.py").read_text()
    assert "PUBLIC_SITE_ENABLED = False" in settings and 'BIND_HOST = "127.0.0.1"' in settings
    assert "os.environ" not in settings.split("BIND_HOST")[1].split("\n")[0], "the bind host is not configurable"
