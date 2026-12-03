"""A machine-readable statement about every dataset.

Written next to the data, not inside it, so a dataset can be inspected
without being loaded and so a validation failure has somewhere to be recorded
other than a log nobody reads.

``validated`` is set only by a validator that ran. It is never a default: a
manifest saying ``"validated": false`` and a manifest with no ``validated``
key mean different things, and the second should not exist.
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from datetime import date, datetime, timezone
from pathlib import Path


@dataclass(frozen=True)
class DatasetManifest:
    dataset: str
    source: str
    layer: str
    path: str
    rows: int
    validated: bool
    ingestion_run_id: str
    collected_at: str
    first_date: str | None = None
    last_date: str | None = None
    duplicates: int = 0
    columns: tuple[str, ...] = ()
    notes: tuple[str, ...] = ()
    """Facts a reader needs that the numbers do not carry -- for example that
    a quarter of one index's high/low values are genuinely absent at source
    rather than lost in transit."""

    schema_version: int = 1

    def to_json(self) -> dict[str, object]:
        return asdict(self)

    def write(self, directory: Path) -> Path:
        directory.mkdir(parents=True, exist_ok=True)
        target = directory / f"{self.dataset}.json"
        target.write_text(json.dumps(self.to_json(), indent=2), encoding="utf-8")
        return target

    @classmethod
    def read(cls, path: Path) -> "DatasetManifest":
        payload = json.loads(path.read_text(encoding="utf-8"))
        payload["columns"] = tuple(payload.get("columns", ()))
        payload["notes"] = tuple(payload.get("notes", ()))
        return cls(**payload)


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def load_all(directory: Path) -> list[DatasetManifest]:
    if not directory.exists():
        return []
    out: list[DatasetManifest] = []
    for path in sorted(directory.glob("*.json")):
        try:
            out.append(DatasetManifest.read(path))
        except (TypeError, ValueError, KeyError):
            # A manifest we cannot read is reported by its absence from the
            # list rather than crashing `status`; the file is still on disk.
            continue
    return out
