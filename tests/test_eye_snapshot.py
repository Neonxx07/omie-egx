"""The nightly records snapshot holds every record file, opens again, and never removes an older one."""

from __future__ import annotations

import sys
import tarfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))

from omie_eye import snapshot  # noqa: E402


def test_the_snapshot_holds_the_records_and_keeps_older_ones(tmp_path: Path) -> None:
    (tmp_path / "paper").mkdir()
    (tmp_path / "paper" / "ledger.jsonl").write_text('{"event": "genesis"}\n')
    (tmp_path / "journal").mkdir()
    (tmp_path / "journal" / "journal.jsonl").write_text("{}\n")
    (tmp_path / "silver").mkdir()  # rebuildable: not in the snapshot
    (tmp_path / "silver" / "x.parquet").write_text("x")

    assert "2 files" in snapshot(tmp_path, "2026-12-14")
    snapshot(tmp_path, "2026-12-15")

    kept = sorted(p.name for p in (tmp_path / "backups").iterdir())
    assert kept == ["records_2026-12-14.tar.gz", "records_2026-12-15.tar.gz"]
    with tarfile.open(tmp_path / "backups" / "records_2026-12-15.tar.gz") as tar:
        assert sorted(tar.getnames()) == ["journal", "journal/journal.jsonl", "paper", "paper/ledger.jsonl"]
