"""Measure how well OMIE reads the pilot's statement PDFs, using the accounts' own arithmetic.

    .venv/bin/python tools/extraction_pilot.py

For every complete document in the private store
(``egx_data/raw/documents``) it measures:

* text layer: pages with real characters vs image-only pages (a scan);
* the balance sheet: the first page stating total assets;
* the two totals on it, current and comparative columns, read with
  ``filings.numerals`` (which refuses ambiguous figures rather than guess);
* the identity **total assets = total liabilities and equity** (or total
  liabilities + total equity), which needs no hand-made answer key: a figure
  misread, missed or mis-scaled breaks it;
* seconds taken.

No figure is stored as a fact here; this is the accuracy measurement the
owner asked for before the extraction pipeline is built
(``docs/research/financial-data/README.md``, implementation step 3).
Writes ``egx_data/research/extraction_pilot.json`` (private).
"""

from __future__ import annotations

import argparse
import json
import re
import time
from pathlib import Path
from typing import Any

import pdfplumber

from filings.numerals import parse_number
from warehouse.documents import load_registry
from warehouse.layout import Warehouse

ROOT = Path("egx_data")
OUT = ROOT / "research" / "extraction_pilot.json"            # --ocr writes extraction_pilot_ocr.json
MIN_CHARS = 200                     # a page with fewer real characters is treated as an image
MAX_FIGURE = 1e15                   # EGP; the largest balance sheets are ~1e13
TOLERANCE = 1.0                     # units: statements are rounded, a difference of 1 is rounding

ASSETS = re.compile(r"^\s*total\s+assets\b", re.I)
LIAB_EQUITY = re.compile(r"^\s*total\s+(liabilities\s+and\s+(shareholders'?|stockholders'?|owners'?)?\s*equity"
                         r"|equity\s+and\s+liabilities|shareholders'?\s+equity\s+and\s+liabilities)", re.I)
LIABILITIES = re.compile(r"^\s*total\s+liabilities\s*$|^\s*total\s+liabilities\s+[\d(]", re.I)
EQUITY = re.compile(r"^\s*total\s+(shareholders'?\s+|owners'?\s+)?equity\b(?!\s+and)", re.I)
#: The net-assets layout common in Egyptian statements: no "total assets" line;
#: non-current assets + (current assets - current liabilities) = equity + non-current liabilities.
NON_CURRENT_ASSETS = re.compile(r"^\s*total\s+non[-\s]?current\s+assets\b", re.I)
CURRENT_ASSETS = re.compile(r"^\s*total\s+current\s+assets\b", re.I)
CURRENT_LIABILITIES = re.compile(r"^\s*total\s+current\s+liabilities\b", re.I)
NON_CURRENT_LIABILITIES = re.compile(r"^\s*total\s+non[-\s]?current\s+liabilities\b", re.I)
EQUITY_AND_NCL = re.compile(r"^\s*total\s+(shareholders'?\s+)?equity\s+and\s+non[-\s]?current\s+liabilities", re.I)
AR_ASSETS = ("إجمالي الأصول", "اجمالي الاصول", "مجموع الأصول", "إجمالى الأصول", "اجمالى الاصول")
AR_LE = ("إجمالي الالتزامات وحقوق الملكية", "اجمالي الالتزامات وحقوق الملكية", "إجمالى الالتزامات وحقوق الملكية",
         "مجموع الالتزامات وحقوق الملكية", "إجمالي حقوق الملكية والالتزامات")


_SPACE_GROUPED = re.compile(r"\(\s?\d{1,3}(?: \d{3})+\)|(?<![\d,.])\d{1,3}(?: \d{3})+(?![\d,.])")
_KERNED = re.compile(r"(?<![\d,.])(\d{1,2}) (\d{1,2}(?:,\d{3})+)\b")


def _amounts(line: str, *, kerning: bool = False) -> list[float]:
    """Figures on a line, left to right; note numbers (small, ungrouped) are dropped.

    Space-grouped thousands (``17 072 053 094``, used by several issuers) are
    joined first. With ``kerning``, a 1-2 digit token directly before a number
    whose first group is short (``4 98,235,838``) is read as one figure: the
    text layer split it. That reading is ambiguous with a note number, so it is
    only ever accepted when the statement's own identity holds with it.
    """
    line = _SPACE_GROUPED.sub(lambda m: m.group(0).replace(" ", ","), line)
    if kerning:
        line = _KERNED.sub(lambda m: m.group(1) + m.group(2), line)
    out = []
    for token in re.findall(r"\(?[\d٠-٩][\d٠-٩,.٬٫]*\)?", line):
        result = parse_number(token)
        # Below 1,000 is a note number; above MAX_FIGURE is two columns glued together
        # (no Egyptian statement figure has more than 15 digits), never a value.
        if result.ok and result.value is not None and 1000 <= abs(result.value) <= MAX_FIGURE:
            out.append(result.value)
    return out


def _arabic(line: str, labels: tuple[str, ...]) -> bool:
    flipped = line[::-1]
    return any(lab in line or lab in flipped for lab in labels)


def _scan_page(lines: list[str], *, kerning: bool = False) -> dict[str, list[float]]:
    found: dict[str, list[float]] = {}
    for line in lines:
        key = None
        if ASSETS.search(line) or _arabic(line, AR_ASSETS):
            key = "assets"
        elif EQUITY_AND_NCL.search(line):
            key = "equity_and_ncl"
        elif NON_CURRENT_ASSETS.search(line):
            key = "nca"
        elif CURRENT_ASSETS.search(line):
            key = "ca"
        elif NON_CURRENT_LIABILITIES.search(line):
            key = "ncl"
        elif CURRENT_LIABILITIES.search(line):
            key = "cl"
        elif LIAB_EQUITY.search(line) or _arabic(line, AR_LE):
            key = "liabilities_and_equity"
        elif LIABILITIES.search(line):
            key = "liabilities"
        elif EQUITY.search(line):
            key = "equity"
        if key and key not in found:
            nums = _amounts(line, kerning=kerning)
            if nums:
                found[key] = nums
    return found


def _cols(*series: list[float], signs: tuple[int, ...]) -> list[float]:
    n = min(len(x) for x in series)
    return [sum(sg * x[k] for sg, x in zip(signs, series, strict=True)) for k in range(min(n, 2))]


def _identities(t: dict[str, list[float]]) -> list[tuple[str, list[float], list[float]]]:
    """Every balance identity the page's totals allow, strongest statement first."""
    out = []
    if "assets" in t and "liabilities_and_equity" in t:
        out.append(("assets = liabilities and equity", t["assets"], t["liabilities_and_equity"]))
    if "assets" in t and "liabilities" in t and "equity" in t:
        out.append(("assets = liabilities + equity", t["assets"], _cols(t["liabilities"], t["equity"], signs=(1, 1))))
    if {"nca", "ca", "cl", "equity_and_ncl"} <= set(t):
        out.append(("NCA + CA - CL = equity and NCL", _cols(t["nca"], t["ca"], t["cl"], signs=(1, 1, -1)),
                    t["equity_and_ncl"]))
    if {"nca", "ca", "cl", "ncl", "equity"} <= set(t):
        out.append(("NCA + CA = CL + NCL + equity", _cols(t["nca"], t["ca"], signs=(1, 1)),
                    _cols(t["cl"], t["ncl"], t["equity"], signs=(1, 1, 1))))
    return out


def _holds(identity: tuple[str, list[float], list[float]]) -> bool:
    _, left, right = identity
    pairs = list(zip(left[:2], right[:2], strict=False))
    return bool(pairs) and all(abs(a - b) <= TOLERANCE for a, b in pairs)


def _found_on(lines: list[str]) -> bool:
    return bool(_identities(_scan_page(lines)))


def ocr_lines(page: Any, engine: Any) -> list[str]:
    """Text lines of an image-only page: RapidOCR boxes grouped by height, ordered left to right."""
    image = page.to_image(resolution=200).original.convert("L")
    import numpy as np
    result = engine(np.asarray(image))
    if result.boxes is None:
        return []
    items = []
    for box, text in zip(result.boxes.tolist(), result.txts, strict=True):
        ys = [pt[1] for pt in box]
        items.append(((min(ys) + max(ys)) / 2, max(ys) - min(ys), min(pt[0] for pt in box), text))
    items.sort()
    rows: list[list[Any]] = []
    for y, h, x, text in items:
        if rows and abs(rows[-1][0] - y) <= 0.5 * max(h, rows[-1][1]):
            rows[-1][2].append((x, text))
        else:
            rows.append([y, h, [(x, text)]])
    return [" ".join(t for _, t in sorted(r[2])) for r in rows]


def measure(path: Path, engine: Any = None, ocr_pages: int = 12) -> dict[str, Any]:
    t0 = time.monotonic()
    out: dict[str, Any] = {"pages": 0, "text_pages": 0, "balance_sheet_page": None}
    with pdfplumber.open(path) as pdf:
        out["pages"] = len(pdf.pages)
        for i, page in enumerate(pdf.pages, start=1):
            text = page.extract_text() or ""
            is_text = len(re.sub(r"\s", "", text)) >= MIN_CHARS
            out["text_pages"] += is_text
            if out["balance_sheet_page"] is not None:
                continue
            lines, how = text.splitlines(), "text layer"
            if engine is not None and i <= ocr_pages and not _found_on(lines):
                lines, how = ocr_lines(page, engine), "OCR"
            for kerning in (False, True):
                totals = _scan_page(lines, kerning=kerning)
                ids = _identities(totals)
                if ids and (not kerning or _holds(ids[0])):
                    out.update(balance_sheet_page=i, totals=totals, source=how,
                               reading="kerning-joined" if kerning else "as printed")
                    if _holds(ids[0]) or kerning:
                        break
    out["seconds"] = round(time.monotonic() - t0, 2)
    out["kind"] = ("text" if out["text_pages"] >= 0.8 * out["pages"] else
                   "scanned" if out["text_pages"] <= 0.2 * out["pages"] else "partly text")
    totals = out.get("totals")
    if totals:
        name, left, right = _identities(totals)[0]
        checks = [abs(a - b) <= TOLERANCE for a, b in zip(left[:2], right[:2], strict=False)]
        out["identity"] = name
        out["identity_columns"] = len(checks)
        out["identity_pass"] = sum(checks)
    return out


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--ocr", action="store_true",
                        help="OCR image-only pages with RapidOCR (needs: uv sync --all-packages --extra ocr-rapid)")
    args = parser.parse_args()
    engine = None
    if args.ocr:
        from rapidocr import RapidOCR
        engine = RapidOCR()
    warehouse = Warehouse(root=ROOT)
    records = [r for r in load_registry(warehouse) if r.complete and r.path.endswith(".pdf")]
    results = []
    for r in records:
        try:
            m = measure(warehouse.root / r.path, engine)
        except Exception as exc:  # noqa: BLE001 - one unreadable file must not end the measurement
            m = {"error": f"{type(exc).__name__}: {str(exc)[:100]}"}
        m.update({"issuer": r.issuer, "period": r.period, "sha256": r.sha256[:12], "producer": r.producer})
        results.append(m)
        status = ("ERROR " + m["error"] if "error" in m else
                  f"{m['kind']:11s} {m['text_pages']:3d}/{m['pages']:3d} text pages | balance sheet "
                  + (f"p{m['balance_sheet_page']} ({m['source']}) identity {m['identity_pass']}/{m['identity_columns']}"
                     if m.get("balance_sheet_page") else "not found") + f" | {m['seconds']}s")
        print(f"  {r.issuer:5s} {str(r.period):14s} {status}")
    text = [m for m in results if m.get("kind") == "text"]
    found = [m for m in results if m.get("balance_sheet_page")]
    full = [m for m in found if m.get("identity_pass") == m.get("identity_columns") and m.get("identity_columns")]
    summary = {
        "documents": len(results), "skipped_incomplete": len(load_registry(warehouse)) - len(records),
        "text": len(text), "partly_text": sum(m.get("kind") == "partly text" for m in results),
        "scanned": sum(m.get("kind") == "scanned" for m in results), "errors": sum("error" in m for m in results),
        "ocr": engine is not None, "balance_sheet_found": len(found), "identity_holding": len(full),
        "identity_holding_via_ocr": sum(m.get("source") == "OCR" for m in full),
        "seconds_total": round(sum(m.get("seconds", 0) for m in results), 1),
    }
    print("\nSUMMARY", json.dumps(summary))
    out_path = OUT.with_name("extraction_pilot_ocr.json") if engine is not None else OUT
    OUT.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps({"summary": summary, "documents": results}, indent=1, default=str), encoding="utf-8")
    print(f"written: {out_path} (private)")


if __name__ == "__main__":
    main()
