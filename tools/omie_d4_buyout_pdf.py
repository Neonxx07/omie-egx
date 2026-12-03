"""D4: read buyout prices from EGX bulletin PDFs, in memory only (owner 2026-11-29: no PDFs on disk).

    .venv/bin/python tools/omie_d4_buyout_pdf.py https://www.egx.com.eg/downloads/Bulletins/258867_1.pdf ...

Each PDF is fetched into memory (Scrapling, EGX lock, shared request ledger, at most 8 a run),
OCR'd page by page (Arabic + English; EGX bulletins are scans) and only the lines that mention a
price are printed. Nothing is written; the owner copies the price into the private labels CSV.
"""

from __future__ import annotations

import io
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "packages" / "warehouse" / "src"))

MAX_PDFS, EGX_TOLERATED, MAX_PAGES = 8, 22, 6
PRICE = re.compile(r"(سعر|جنيه|ج\.م|price|EGP|L\.E)", re.I)


def price_lines(text: str) -> list[str]:
    """Lines that name a price and carry a number, each with the line before it (OCR splits sentences)."""
    lines = [s.strip() for s in text.splitlines() if s.strip()]
    return [(f"{lines[i - 1]} / " if i else "") + s for i, s in enumerate(lines)
            if PRICE.search(s) and re.search(r"\d", s)]


def ocr(pdf: bytes) -> str:
    import pypdfium2  # type: ignore[import-untyped]
    import pytesseract

    doc = pypdfium2.PdfDocument(pdf)
    try:
        return "\n".join(pytesseract.image_to_string(doc[i].render(scale=2.5).to_pil(), lang="ara+eng")
                         for i in range(min(len(doc), MAX_PAGES)))
    finally:
        doc.close()


def main(urls: list[str]) -> int:
    import os

    from scrapling.fetchers import Fetcher
    from warehouse.egx_http import CollectionLock, RequestLedger

    try:
        os.nice(10)
    except OSError:
        pass
    lock, ledger = CollectionLock(), RequestLedger()
    if not lock.acquire(wait_seconds=0):
        print("another EGX job holds the collection lock; try later")
        return 0
    try:
        for url in urls[:MAX_PDFS]:
            if ledger.today() + 1 > EGX_TOLERATED:
                print("EGX budget for today used; stopped")
                break
            ledger.add(1)
            r = Fetcher.get(url, timeout=45, retries=1, stealthy_headers=True)
            body = bytes(r.body) if r.body else b""
            if r.status != 200 or not body.startswith(b"%PDF"):
                print(f"{url}: HTTP {r.status}, not a PDF")
                continue
            print(f"== {url} ({len(body) // 1024} KB, memory only)")
            print("\n".join(price_lines(ocr(body))) or "  no price line found")
    finally:
        lock.release()
    return 0


if __name__ == "__main__":
    assert price_lines("بسعر 50 جنيه للسهم\nلا شيء\nat a price of EGP 6.32\nprice only") == [
        "بسعر 50 جنيه للسهم", "لا شيء / at a price of EGP 6.32"]
    sys.exit(main(sys.argv[1:]))
