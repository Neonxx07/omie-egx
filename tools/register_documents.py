"""Register downloaded financial-statement files into OMIE's private document store.

    .venv/bin/python tools/register_documents.py FOLDER MANIFEST.csv

MANIFEST.csv columns: ``file,issuer,period,scope,language,source,retrieved_at,published_at``.
Only ``file`` and ``issuer`` are required. ``source`` should be the URL the
file came from; when it was not recorded, say how it was obtained instead.
The owner's workflow: download statements in a browser into one folder, list
them in a CSV, run this once. Files already held (same bytes) are skipped.
"""

from __future__ import annotations

import argparse
import csv
from datetime import date
from pathlib import Path

from warehouse.documents import register_document
from warehouse.layout import Warehouse

ROOT = Path("egx_data")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("folder", type=Path)
    parser.add_argument("manifest", type=Path)
    args = parser.parse_args()

    warehouse = Warehouse(root=ROOT)
    added = skipped = missing = 0
    with args.manifest.open(encoding="utf-8") as fh:
        for row in csv.DictReader(fh):
            path = args.folder / row["file"]
            if not path.exists():
                print(f"  missing: {path}")
                missing += 1
                continue
            record, new = register_document(
                warehouse, path, issuer=row["issuer"].strip().upper(),
                source=(row.get("source") or "").strip() or "not recorded",
                retrieved_at=(row.get("retrieved_at") or "").strip() or date.today().isoformat(),
                published_at=(row.get("published_at") or "").strip() or None,
                period=(row.get("period") or "").strip() or None,
                scope=(row.get("scope") or "").strip() or None,
                language=(row.get("language") or "").strip() or None)
            flag = "" if record.complete else "  INCOMPLETE (truncated copy)"
            print(f"  {'added' if new else 'held '} {record.issuer:6s} {record.period or '-':10s} "
                  f"{record.text_layer:11s} {record.size:>10,} B{flag}")
            added += new
            skipped += not new
    print(f"{added} added, {skipped} already held, {missing} missing")


if __name__ == "__main__":
    main()
