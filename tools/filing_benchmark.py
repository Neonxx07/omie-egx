"""Benchmark filing extraction against known figures.

    .venv/bin/python tools/filing_benchmark.py PDF EXPECTED.json [--ocr off|auto]

EXPECTED.json (keep it under egx_data/expected/ — real figures are private):

    {"source": "...", "figures": [{"label": "Revenue", "period_end": "2025-12-31",
                                   "scaled_value": 1234567000}]}

Prints counts only — matched, mismatched, unresolved (found but not
established), missing — plus page and table totals. Never prints values, so
the output can be shared.
"""

from __future__ import annotations

import argparse
import json
import tempfile
from datetime import date
from pathlib import Path

from filings.statements import (
    ExpectedFigure, benchmark, extract_statement_facts, load_reader_output, validate,
)
from pdf_reader.pipeline import read_pdf


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("pdf", type=Path)
    parser.add_argument("expected", type=Path)
    parser.add_argument("--ocr", default="off", choices=["off", "auto"])
    args = parser.parse_args()

    spec = json.loads(args.expected.read_text(encoding="utf-8"))
    expected = [ExpectedFigure(f["label"], date.fromisoformat(f["period_end"]), float(f["scaled_value"]))
                for f in spec["figures"]]
    with tempfile.TemporaryDirectory() as tmp:
        result = read_pdf(args.pdf, Path(tmp) / "out", ocr=args.ocr)
        doc = load_reader_output(Path(tmp) / "out")
        facts, checks = validate(extract_statement_facts(doc))
    report = benchmark(facts, expected)
    statuses: dict[str, int] = {}
    for f in facts:
        statuses[f.status] = statuses.get(f.status, 0) + 1
    print(json.dumps({
        "pdf_sha256": doc.sha256[:16], "reader_ok": result.ok, "ocr": args.ocr,
        "pages": len(doc.page_text), "tables": len(doc.tables), "facts": len(facts),
        "fact_status": statuses, "identities_checked": len(checks),
        "identities_ok": sum(1 for c in checks if c["ok"]), "benchmark": report.summary(),
    }, indent=1))


if __name__ == "__main__":
    main()
