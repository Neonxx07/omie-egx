"""``python -m pdf_reader <input.pdf> [--out DIR] [--ocr auto|on|off]``."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from pdf_reader.manifest import PageStatus
from pdf_reader.pipeline import ReadResult, default_output_dir, read_pdf


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m pdf_reader",
        description=(
            "Deterministic PDF extraction with provenance. No AI, no network, and "
            "the input file is never modified."
        ),
    )
    parser.add_argument("pdf", metavar="INPUT.PDF")
    parser.add_argument(
        "--out", metavar="DIR", default=None,
        help="output directory (default: ./output/<pdf stem>/)",
    )
    parser.add_argument(
        "--ocr", choices=("auto", "on", "off"), default="auto",
        help=(
            "auto/on: OCR pages that have no text layer; off: record them as "
            "OCR_NEEDED without attempting"
        ),
    )
    return parser


def summarise(result: ReadResult) -> str:
    """The one-line-per-fact summary, with a tick or a warning per line."""
    counts = result.summary.counts()
    pages = len(result.summary.pages)
    with_text = sum(1 for p in result.summary.pages if p.has_text_layer)
    ocr_ran = sum(1 for p in result.summary.pages if p.ocr_used and p.status is PageStatus.OK)
    needing = counts[PageStatus.OCR_NEEDED.value] + counts[PageStatus.MISSING.value]
    errors = counts[PageStatus.ERROR.value]

    def mark(bad: bool) -> str:
        return "⚠" if bad else "✓"

    parts = [
        f"✓ {pages} pages",
        f"✓ text on {with_text} pages",
        f"{mark(needing > 0)} OCR needed on {needing}",
    ]
    if ocr_ran:
        parts.append(f"✓ OCR recovered {ocr_ran}")
    parts.extend([
        f"✓ {result.summary.tables_total} tables",
        f"{mark(errors > 0)} {errors} errors",
    ])
    return " | ".join(parts)


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    source = Path(args.pdf)
    out = Path(args.out) if args.out else default_output_dir(source)

    if not source.is_file():
        print(f"error: {source} is not a file", file=sys.stderr)
        return 2

    result = read_pdf(source, output_dir=out, ocr=args.ocr)

    if result.summary.fatal_error:
        # The manifest is still written -- a file that failed is a fact about
        # the corpus, and losing it would leave a silent hole.
        print(f"✗ {source.name}: {result.summary.fatal_error}", file=sys.stderr)
        print(f"  manifest written anyway: {result.output_dir / 'manifest.json'}", file=sys.stderr)
        return 1

    print(summarise(result))
    print(f"\noutput: {result.output_dir}")
    for page in result.summary.pages:
        if page.error:
            print(f"  page {page.page:>4}  {page.status.value}: {page.error}")

    suspect = result.summary.suspect_ocr_pages
    if suspect:
        # Not an error and not a failure: low-confidence OCR is a fact about
        # the read, and whether it is usable depends on the consumer.
        print(f"\n⚠ low-confidence OCR on {len(suspect)} page(s): {suspect[:12]}")
        for page in result.summary.pages:
            conf = page.ocr_confidence
            if conf and conf.get("suspect"):
                print(
                    f"  page {page.page:>4}  mean {conf['mean_confidence']:.1f}% "
                    f"({conf['low_confidence_words']}/{conf['word_count']} words low)"
                )
    return result.exit_code


if __name__ == "__main__":
    raise SystemExit(main())
