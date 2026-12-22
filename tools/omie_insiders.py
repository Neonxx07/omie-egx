"""C9 Whale data: build the insider-trades table from the section-7 archive already on disk (no requests).

    .venv/bin/python tools/omie_insiders.py     # writes egx_data/silver/insider_trades/insider_trades.parquet

A company is matched to its ISIN only by an exact folded name that EGX itself printed beside one
ISIN in some disclosure ("Company Name : X ... ISIN Code : Y"). A name EGX printed beside two
ISINs (dual listings such as Faisal EGP/USD) or never beside one stays unmatched: isin is null.
`session` is the trading session the bulletin reports; `published` is when the market could know it.

From 2020 the trades are in an English PDF per bulletin. `fetch_pdfs` reads them newest first inside
the nightly EGX share, in memory only (no PDF on disk), and appends each bulletin's parsed rows to
`pdf_bulletins.jsonl`; `build` merges them.
"""

from __future__ import annotations

import json
import re
import sys
from collections import defaultdict
from datetime import date
from pathlib import Path

from collections.abc import Callable
from typing import Any

import polars as pl

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "packages" / "egx" / "src"))
sys.path.insert(0, str(ROOT / "packages" / "trader" / "src"))

from egxdata.universe import normalize_name  # noqa: E402
from trader.insiders import inline_trades, pdf_trades  # noqa: E402

RAW = Path("egx_data/raw/bff/egx")
OUT = Path("egx_data/silver/insider_trades/insider_trades.parquet")
_PAIR = re.compile(r"Company(?: Name)?\s*:\s*(.*?)\s*<br\s*/?>\s*(?:Symbols|ISIN Code)\s*:\s*(EG[A-Z0-9]{10})", re.I)
_PDF = re.compile(r'href="(/downloads/Bulletins/\d+_101\.pdf)"')
SITE = "https://www.egx.com.eg"
_SESSION = re.compile(r"Trading Session\s*(\d{1,2})[\s.]*/\s*(\d{1,2})\s*/\s*(\d{4})")


def _rows(folder: Path) -> list[dict]:  # type: ignore[type-arg]
    out: list[dict] = []  # type: ignore[type-arg]
    for path in sorted(folder.glob("**/*_p*.json")):
        out += json.loads(path.read_text(encoding="utf-8")).get("data") or []
    return out


def name_map(rows: list[dict]) -> dict[str, str]:  # type: ignore[type-arg]
    """Folded company name -> ISIN, kept only when EGX printed that name beside exactly one ISIN."""
    seen: dict[str, set[str]] = defaultdict(set)
    for r in rows:
        for name, isin in _PAIR.findall(r.get("content") or ""):
            seen[normalize_name(re.sub(r"<[^>]+>", "", name).replace("&amp;", "&"))].add(isin)
    return {k: next(iter(v)) for k, v in seen.items() if len(v) == 1}


def _bulletins(rows: list[dict]) -> list[dict]:  # type: ignore[type-arg]
    """Section-7 daily bulletins (not company notices), with their session date and English PDF link."""
    out = []
    for r in rows:
        heading = str(r.get("heading") or "")
        if r.get("isin") or not re.search(r"insider|trading executions", heading, re.I):
            continue
        m, pdf = _SESSION.search(heading), _PDF.search(r.get("content") or "")
        out.append({"code": int(r["code"]), "published": str(r.get("dateStamp") or ""),
                    "session": date(int(m[3]), int(m[2]), int(m[1])) if m else None,
                    "content": r.get("content") or "", "pdf": SITE + pdf[1] if pdf else None})
    return out


def _done(path: Path) -> dict[int, dict]:  # type: ignore[type-arg]
    if not path.exists():
        return {}
    out: dict[int, dict] = {}  # type: ignore[type-arg]
    for d in map(json.loads, path.read_text(encoding="utf-8").splitlines()):
        if not d:
            continue
        before = out.get(d["code"])
        # A failed re-read (404) never replaces rows already read; it only ends the re-read.
        if before is not None and before["status"] in ("read", "no_rows") and d["status"] in ("missing", "gone"):
            out[d["code"]] = {**before, "reread_failed": True}
        else:
            out[d["code"]] = d
    return out


def pdf_fetcher(ledger: Any) -> Callable[[str], tuple[int | None, bytes, str]]:
    """``url -> (status, bytes, detail)`` through Scrapling, as the D4 bulletin reader does (EGX's download
    host drops the BFF client), each request counted in the shared EGX ledger and paced 5 s apart."""
    import time

    from scrapling.fetchers import Fetcher

    def get(url: str) -> tuple[int | None, bytes, str]:
        ledger.add(1)
        time.sleep(5)
        try:
            r = Fetcher.get(url, timeout=45, retries=1, stealthy_headers=True)
        except Exception as exc:  # noqa: BLE001 - a transport failure is a status
            return None, b"", f"{type(exc).__name__}: {str(exc)[:120]}"
        return r.status, bytes(r.body) if r.body else b"", ""
    return get


def _queue(root: Path) -> list[dict]:  # type: ignore[type-arg]
    """Bulletins to read next, newest first. A record without its text (read before 2026-12-20, when the parser
    missed wordings) is read again; a 404 is retried once, after every untried bulletin, and is final only then."""
    records = _done(root / "silver" / "insider_trades" / "pdf_bulletins.jsonl")
    with_pdf = [b for b in _bulletins(_rows(root / "raw" / "bff" / "egx")) if b["pdf"]]
    untried = [b for b in with_pdf if b["code"] not in records
               or (records[b["code"]]["status"] in ("read", "no_rows") and "text" not in records[b["code"]]
                   and not records[b["code"]].get("reread_failed"))]
    retry = [b for b in with_pdf if b["code"] in records and records[b["code"]]["status"] == "missing"]
    newest = sorted(untried, key=lambda b: b["published"], reverse=True)
    return newest + sorted(retry, key=lambda b: b["published"], reverse=True)


def fetch_pdfs(root: Path, fetch_bytes, *, max_requests: int, room=lambda: True) -> tuple[int, int, str]:  # type: ignore[no-untyped-def]
    """Read up to ``max_requests`` bulletin PDFs from the queue. Returns (read, left, stop reason).
    The PDF stays in memory; its extracted text is kept so a better parser can re-read it without a request.
    A server or network failure stops the night."""
    import pypdfium2  # type: ignore[import-untyped]

    log = root / "silver" / "insider_trades" / "pdf_bulletins.jsonl"
    log.parent.mkdir(parents=True, exist_ok=True)
    records = _done(log)
    todo = _queue(root)
    read, reason = 0, ""
    for b in todo:
        if read >= max_requests or not room():
            break
        status, body, detail = fetch_bytes(b["pdf"])
        read += 1
        if status == 404:
            again = b["code"] in records and records[b["code"]]["status"] == "missing"
            rec = {"code": b["code"], "status": "gone" if again else "missing", "rows": []}
        elif status != 200 or not body.startswith(b"%PDF"):
            reason = f"bulletin {b['code']}: {detail or f'HTTP {status}, not a PDF'}; stopped"
            break
        else:
            doc = pypdfium2.PdfDocument(body)
            try:
                text = "\n".join(doc[i].get_textpage().get_text_range() for i in range(len(doc)))
            finally:
                doc.close()
            rows = pdf_trades(text)
            rec = {"code": b["code"], "status": "read" if rows else "no_rows", "rows": rows, "text": text}
        with log.open("a", encoding="utf-8") as f:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
    return read, len(todo) - read, reason


def pending_pdfs(root: Path) -> int:
    """Bulletin PDFs still to read, including 404s not yet retried (the S25 trigger)."""
    return len(_queue(root))


def build(raw: Path = RAW) -> pl.DataFrame:
    rows = _rows(raw)
    names = name_map(rows)
    pdf = _done(raw.parents[2] / "silver" / "insider_trades" / "pdf_bulletins.jsonl")
    trades = []
    for b in _bulletins(rows):
        parsed = [(t, "inline") for t in inline_trades(b["content"])]
        if b["code"] in pdf:  # the kept text is re-parsed, so a parser fix reaches every bulletin already read
            rec = pdf[b["code"]]
            parsed += [(t, "pdf") for t in (pdf_trades(rec["text"]) if "text" in rec else rec["rows"])]
        for n, (t, source) in enumerate(parsed):
            trades.append({"code": b["code"], "line": n, "session": b["session"], "published": b["published"],
                           "isin": names.get(normalize_name(t["company"])), **t, "source": source})
    schema = {"code": pl.Int64, "line": pl.Int64, "session": pl.Date, "published": pl.String, "isin": pl.String,
              "company": pl.String, "position": pl.String, "role": pl.String, "side": pl.String,
              "shares": pl.Int64, "source": pl.String}
    return pl.DataFrame(trades, schema=schema).unique(["code", "line"]).sort("published", "code", "line")


def save(root: Path = Path("egx_data")) -> str:
    t = build(root / "raw" / "bff" / "egx")
    out = root / "silver" / "insider_trades" / "insider_trades.parquet"
    out.parent.mkdir(parents=True, exist_ok=True)
    t.write_parquet(out)
    matched = t["isin"].is_not_null().sum()
    span = f"{t['session'].min()!s} to {t['session'].max()!s}" if t.height else "none"
    return (f"insider trades: {t.height} rows ({span}), {matched} matched to a company, "
            f"{t.height - matched} unmatched")


if __name__ == "__main__":
    print(save())
