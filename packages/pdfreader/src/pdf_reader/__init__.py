"""pdf_reader -- deterministic, provenance-tracked PDF extraction.

No AI. No network. The input file is opened read-only and never written to.

    from pdf_reader import read_pdf
    summary = read_pdf("report.pdf", output_dir="output/report")
"""

from __future__ import annotations

from pdf_reader.pipeline import ReadResult, read_pdf
from pdf_reader.manifest import DocumentSummary, PageRecord, PageStatus

__all__ = ["read_pdf", "ReadResult", "DocumentSummary", "PageRecord", "PageStatus"]
__version__ = "0.1.0"
