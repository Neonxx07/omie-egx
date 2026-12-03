"""Where the app finds its databases, and the rule that it stays local.

**No public mode exists.** ``PUBLIC_SITE_ENABLED`` is a constant ``False``:
the app binds only to the loopback address and rejects requests whose
``Host`` header is not local (which also defeats DNS-rebinding). Opening it
to anyone else needs display rights (ROADMAP F2) and legal review (D14)
first, and a code change that cannot happen by configuration.

The application database is PostgreSQL (``scripts/omie-appdb``); the market
data stays in the DuckDB/Parquet warehouse and is read through the engine.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

__all__ = ["LOCAL_HOSTS", "PUBLIC_SITE_ENABLED", "Settings", "load_settings"]

PUBLIC_SITE_ENABLED = False
LOCAL_HOSTS = frozenset({"127.0.0.1", "localhost", "testserver"})
BIND_HOST = "127.0.0.1"


@dataclass(frozen=True)
class Settings:
    database_url: str
    warehouse_root: Path
    port: int = 8765


def _default_database_url() -> str:
    root = Path(os.environ["HOME"]) / "Library" / "Application Support" / "OMIE" / "appdb"
    secret = root / "password"
    if not secret.exists():
        raise RuntimeError("application database not initialised: run scripts/omie-appdb init")
    port = os.environ.get("OMIE_APPDB_PORT", "5433")
    return f"postgresql+pg8000://omie:{secret.read_text().strip()}@127.0.0.1:{port}/omie"


def load_settings() -> Settings:
    url = os.environ.get("OMIE_APP_DB_URL") or _default_database_url()
    if not url.startswith("postgresql"):
        raise RuntimeError("the application database must be PostgreSQL")
    return Settings(database_url=url,
                    warehouse_root=Path(os.environ.get("OMIE_WAREHOUSE_ROOT", "egx_data")),
                    port=int(os.environ.get("OMIE_WEB_PORT", "8765")))
