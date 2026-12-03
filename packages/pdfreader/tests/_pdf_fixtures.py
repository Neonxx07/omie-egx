"""Minimal PDF writer for the test suite. Standard library only.

The brief suggested ``fpdf2`` for generating fixtures. It is **LGPL-3.0**, and
``tools/license_gate.py`` fail-closes on any ``gpl`` substring, so pulling it
in — even as a test-only dependency — would break the build it was added to
support. Writing the handful of bytes a PDF actually needs costs less than the
exemption would.

These are real PDFs: catalog, page tree, content streams, a cross-reference
table with true byte offsets, and a trailer. pdfplumber parses them the same
way it parses anything else, which is the point — a fixture that only works
because the parser is lenient tests nothing.
"""

from __future__ import annotations

from pathlib import Path

PAGE_WIDTH, PAGE_HEIGHT = 612, 792


def _escape(text: str) -> str:
    return text.replace("\\", r"\\").replace("(", r"\(").replace(")", r"\)")


def text_content(lines: list[str], start_y: int = 720, size: int = 12) -> str:
    """A content stream drawing each line of text, top down."""
    if not lines:
        return ""
    parts = [f"BT /F1 {size} Tf 72 {start_y} Td"]
    for index, line in enumerate(lines):
        if index:
            parts.append(f"0 -{size + 4} Td")
        parts.append(f"({_escape(line)}) Tj")
    parts.append("ET")
    return "\n".join(parts)


def table_content(rows: list[list[str]], start_y: int = 700) -> str:
    """A ruled grid with text in each cell.

    Ruled, not whitespace-aligned, because pdfplumber's default strategy finds
    tables from line segments. A fixture using the text strategy would pass
    while the production path — which uses the default — found nothing.
    """
    row_count, column_count = len(rows), max(len(r) for r in rows)
    cell_w, cell_h = 76, 22
    xs = [72 + i * cell_w for i in range(column_count + 1)]
    ys = [start_y - j * cell_h for j in range(row_count + 1)]

    parts = ["0.7 w"]
    for y in ys:
        parts.append(f"{xs[0]} {y} m {xs[-1]} {y} l S")
    for x in xs:
        parts.append(f"{x} {ys[0]} m {x} {ys[-1]} l S")

    for j, row in enumerate(rows):
        for i, cell in enumerate(row):
            if not cell:
                continue
            tx, ty = xs[i] + 4, ys[j] - cell_h + 7
            parts.append(f"BT /F1 9 Tf {tx} {ty} Td ({_escape(cell)}) Tj ET")
    return "\n".join(parts)


def graphics_only_content() -> str:
    """A page with no text at all — the stand-in for a scanned page.

    A grey rectangle yields zero characters, which is exactly the condition
    that must be distinguished from "this page said nothing".
    """
    return "0.85 g\n100 400 400 300 re f"


def build_pdf(path: Path, pages: list[str]) -> Path:
    """Assemble a PDF from one content stream per page."""
    count = len(pages)
    page_ids = [3 + 2 * i for i in range(count)]
    content_ids = [4 + 2 * i for i in range(count)]
    font_id = 3 + 2 * count

    objects: dict[int, bytes] = {
        1: b"<< /Type /Catalog /Pages 2 0 R >>",
        2: (
            "<< /Type /Pages /Kids ["
            + " ".join(f"{pid} 0 R" for pid in page_ids)
            + f"] /Count {count} >>"
        ).encode("ascii"),
        font_id: b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    }

    for index, body in enumerate(pages):
        stream = body.encode("ascii", errors="replace")
        objects[page_ids[index]] = (
            f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 {PAGE_WIDTH} {PAGE_HEIGHT}] "
            f"/Resources << /Font << /F1 {font_id} 0 R >> >> "
            f"/Contents {content_ids[index]} 0 R >>"
        ).encode("ascii")
        objects[content_ids[index]] = (
            f"<< /Length {len(stream)} >>\nstream\n".encode("ascii")
            + stream
            + b"\nendstream"
        )

    out = bytearray(b"%PDF-1.4\n")
    offsets: dict[int, int] = {}
    for number in sorted(objects):
        offsets[number] = len(out)
        out += f"{number} 0 obj\n".encode("ascii") + objects[number] + b"\nendobj\n"

    xref_at = len(out)
    highest = max(objects)
    out += f"xref\n0 {highest + 1}\n".encode("ascii")
    out += b"0000000000 65535 f \n"
    for number in range(1, highest + 1):
        out += f"{offsets.get(number, 0):010d} 00000 n \n".encode("ascii")
    out += (
        f"trailer\n<< /Size {highest + 1} /Root 1 0 R >>\nstartxref\n{xref_at}\n%%EOF\n"
    ).encode("ascii")

    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(bytes(out))
    return path


def two_page_english(path: Path) -> Path:
    """SYNTHETIC — not market data; mirrors the EGX Daily Report layout."""
    return build_pdf(
        path,
        [
            text_content(["EGX Daily Report", "Trading Date: 24/08/2026", "Page one body."]),
            text_content(["Page two heading", "Total value traded 1,234,567,890 EGP."]),
        ],
    )


def single_table(path: Path) -> Path:
    """SYNTHETIC prices and volumes — not market data."""
    return build_pdf(
        path,
        [
            table_content(
                [
                    ["Ticker", "Close", "Volume"],
                    ["COMI", "100.25", "1000000"],
                    ["ETEL", "50.50", "250000"],
                    ["ABUK", "75.75", "500000"],
                ]
            )
        ],
    )


def scanned_page(path: Path) -> Path:
    """One page with real text, one with none."""
    return build_pdf(path, [text_content(["Readable cover page."]), graphics_only_content()])


def corrupt(path: Path) -> Path:
    """Header only, then rubbish. Opens as a file, fails as a PDF."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"%PDF-1.4\nnot really a pdf at all\n" + b"\x00\xff" * 64)
    return path
