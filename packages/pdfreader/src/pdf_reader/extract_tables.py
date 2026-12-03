"""Stage 4: tables, with the page and vertical position they came from.

Position is recorded because a page routinely holds several tables and "table
2 on page 5" is not an identifier anybody can check. ``top`` is the distance
from the top of the page in PDF points, so tables sort into reading order
within a page.

Cells are written verbatim. No numeric coercion happens here: turning
``"1,234"`` into ``1234.0`` is an interpretation, it belongs to whichever
component knows what the column means, and doing it at extraction time
destroys the evidence of what the document actually said.
"""

from __future__ import annotations

import csv
from dataclasses import dataclass
from pathlib import Path
from typing import Any


@dataclass(frozen=True)
class ExtractedTable:
    """One table, its location, and where its CSV was written."""

    page_number: int
    index_on_page: int
    rows: int
    columns: int
    top: float | None
    csv_filename: str
    cells: list[list[str]]

    def to_json(self) -> dict[str, Any]:
        return {
            "page": self.page_number,
            "index_on_page": self.index_on_page,
            "rows": self.rows,
            "columns": self.columns,
            "top": self.top,
            "csv": self.csv_filename,
        }


def table_filename(page_number: int, index_on_page: int) -> str:
    """``table_p005_001.csv`` -- page first, so a directory listing sorts by page."""
    return f"table_p{page_number:03d}_{index_on_page:03d}.csv"


def _clean(cell: object) -> str:
    if cell is None:
        return ""
    return " ".join(str(cell).split())


def extract_page_tables(page: Any, page_number: int) -> list[ExtractedTable]:
    """Every table pdfplumber finds on one page, in reading order."""
    found: list[ExtractedTable] = []
    try:
        objects = page.find_tables()
    except Exception:  # noqa: BLE001 - a page whose tables cannot be located has none
        return found

    for index, table in enumerate(objects, start=1):
        try:
            raw_rows = table.extract()
        except Exception:  # noqa: BLE001 - skip this table, keep the rest of the page
            continue
        cells = [[_clean(c) for c in row] for row in raw_rows if row is not None]
        if not cells:
            continue
        top = None
        bbox = getattr(table, "bbox", None)
        if bbox is not None and len(bbox) >= 2:
            top = float(bbox[1])
        found.append(
            ExtractedTable(
                page_number=page_number,
                index_on_page=index,
                rows=len(cells),
                columns=max(len(r) for r in cells),
                top=top,
                csv_filename=table_filename(page_number, index),
                cells=cells,
            )
        )

    found.sort(key=lambda t: (t.top if t.top is not None else 0.0, t.index_on_page))
    return found


def write_table_csv(table: ExtractedTable, directory: Path) -> Path:
    """Write one table's CSV. Ragged rows are padded, never truncated."""
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / table.csv_filename
    width = table.columns
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        for row in table.cells:
            writer.writerow(row + [""] * (width - len(row)))
    return path
