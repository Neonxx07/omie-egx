"""A throwaway PostgreSQL cluster per test session (never the owner's database).

Uses the local PostgreSQL 16 binaries; skips the web tests with a clear
reason if they are not installed. Trust auth on a private Unix socket and a
random localhost port, all inside pytest's temporary directory.
"""

from __future__ import annotations

import os
import shutil
import socket
import subprocess
from collections.abc import Iterator
from pathlib import Path

import pytest

BIN = Path(os.environ.get("OMIE_PG_BIN", "/opt/homebrew/opt/postgresql@16/bin"))


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


@pytest.fixture(scope="session")
def pg_url(tmp_path_factory: pytest.TempPathFactory) -> Iterator[str]:
    if not (BIN / "initdb").exists():
        pytest.skip(f"PostgreSQL binaries not found in {BIN}")
    root = tmp_path_factory.mktemp("pg")
    data, port = root / "data", _free_port()
    sock = Path("/tmp") / f"omie-pg-{port}"          # socket paths must be short
    sock.mkdir(exist_ok=True)
    subprocess.run([str(BIN / "initdb"), "-D", str(data), "-U", "test", "--auth=trust", "-E", "UTF8",
                    "--locale=C"], check=True, capture_output=True)
    subprocess.run([str(BIN / "pg_ctl"), "-D", str(data), "-l", str(root / "log"), "-w", "-o",
                    f"-p {port} -k {sock} -c listen_addresses=127.0.0.1", "start"],
                   check=True, capture_output=True)
    try:
        subprocess.run([str(BIN / "createdb"), "-h", "127.0.0.1", "-p", str(port), "-U", "test", "omie_test"],
                       check=True, capture_output=True)
        yield f"postgresql+pg8000://test@127.0.0.1:{port}/omie_test"
    finally:
        subprocess.run([str(BIN / "pg_ctl"), "-D", str(data), "-w", "-m", "fast", "stop"], capture_output=True)
        shutil.rmtree(sock, ignore_errors=True)
