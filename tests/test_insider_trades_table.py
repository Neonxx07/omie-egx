"""The insider table: inline bulletins, PDF bulletins fetched newest first, names matched only when EGX
printed one ISIN beside them -- SYNTHETIC archive."""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))

from omie_insiders import build, fetch_pdfs  # noqa: E402
from omie_s25_insiders import due  # noqa: E402


def _archive(root: Path) -> Path:
    folder = root / "raw" / "bff" / "egx" / "news-search-history" / "sec7"
    folder.mkdir(parents=True)
    data = [
        {"code": 1, "dateStamp": "2018-06-28T09:00:00", "isin": None,
         "heading": "Insider Trading Executions: Trading Session 27 /06/2018",
         "content": "Company Name : Example Mills<br />Position : Board Member<br />Type of Transaction : Buy<br />"
                    "Volume : 30,000<br /><br />Company Name : Twin Bank<br />Position : Related Parties<br />"
                    "Type of Transaction : Sell<br />Volume : 10"},
        {"code": 2, "dateStamp": "2026-07-01T11:00:00", "isin": None,
         "heading": "Trading of Insiders, Major Shareholders & Their Related Parties on Listed Companies: "
                    "Trading Session 30/06/2026", "content": '<a href="/downloads/Bulletins/900_101.pdf">English</a>'},
        {"code": 3, "dateStamp": "2026-07-05T11:00:00", "isin": None,
         "heading": "Trading of Insiders, Major Shareholders & Their Related Parties on Listed Companies: "
                    "Trading Session 01/07/2026", "content": '<a href="/downloads/Bulletins/901_101.pdf">English</a>'},
        {"code": 4, "dateStamp": "2026-07-05T09:00:00", "isin": "EGS00000001A", "heading": "Release from Example Mills",
         "content": "Company Name : Example Mills<br />ISIN Code : EGS00000001A<br />Content : treasury"},
        {"code": 5, "dateStamp": "2026-07-05T09:00:00", "isin": "EGS00000002A", "heading": "Twin Bank EGP",
         "content": "Company Name : Twin Bank<br />ISIN Code : EGS00000002A"},
        {"code": 6, "dateStamp": "2026-07-05T09:00:00", "isin": "EGS00000003A", "heading": "Twin Bank USD",
         "content": "Company Name : Twin Bank<br />ISIN Code : EGS00000003A"},
    ]
    (folder / "2026Q3_p1.json").write_text(json.dumps({"data": data}))
    return root


def test_a_404_is_retried_once_last_and_a_server_failure_stops_the_night(tmp_path: Path) -> None:
    root = _archive(tmp_path)
    asked: list[str] = []
    log = root / "silver" / "insider_trades" / "pdf_bulletins.jsonl"

    def fetch(url: str) -> tuple[int | None, bytes, str]:
        asked.append(url[-11:])
        return (404, b"", "HTTP 404") if url.endswith("901_101.pdf") else (503, b"", "HTTP 503")

    read, left, reason = fetch_pdfs(root, fetch, max_requests=5)
    assert asked == ["901_101.pdf", "900_101.pdf"] and "503" in reason       # newest first; the 503 stops
    assert [json.loads(x)["status"] for x in log.read_text().splitlines()] == ["missing"]   # the 503 is not recorded
    asked.clear()
    fetch_pdfs(root, fetch, max_requests=5)
    assert asked == ["900_101.pdf"]                                            # untried first; it fails again
    asked.clear()
    fetch_pdfs(root, lambda url: (asked.append(url[-11:]) or (404, b"", "HTTP 404")), max_requests=5)  # type: ignore[func-returns-value]
    assert asked == ["900_101.pdf", "901_101.pdf"]                             # the 404 is retried last
    assert [json.loads(x)["status"] for x in log.read_text().splitlines()][-2:] == ["missing", "gone"]  # 900 first 404, 901 second
    asked.clear()
    fetch_pdfs(root, lambda url: (asked.append(url[-11:]) or (404, b"", "HTTP 404")), max_requests=5)  # type: ignore[func-returns-value]
    assert asked == ["900_101.pdf"]                                            # 901 is final; 900 gets its retry
    assert fetch_pdfs(root, fetch, max_requests=5)[:2] == (0, 0)               # both final now: nothing left


def test_a_bulletin_read_without_its_text_is_read_again(tmp_path: Path) -> None:
    root = _archive(tmp_path)
    log = root / "silver" / "insider_trades" / "pdf_bulletins.jsonl"
    log.parent.mkdir(parents=True)
    log.write_text(json.dumps({"code": 3, "status": "read", "rows": []}) + "\n"
                   + json.dumps({"code": 2, "status": "read", "rows": [], "text": "x"}) + "\n")
    asked: list[str] = []
    fetch_pdfs(root, lambda url: (asked.append(url[-11:]) or (503, b"", "HTTP 503")), max_requests=5)  # type: ignore[func-returns-value]
    assert asked == ["901_101.pdf"]


def test_a_failed_re_read_keeps_the_rows_already_read_and_is_not_asked_again(tmp_path: Path) -> None:
    root = _archive(tmp_path)
    log = root / "silver" / "insider_trades" / "pdf_bulletins.jsonl"
    log.parent.mkdir(parents=True)
    row = {"company": "EXAMPLE MILLS", "position": "insider", "role": "insider", "side": "buy", "shares": 7}
    log.write_text(json.dumps({"code": 2, "status": "read", "rows": [row]}) + "\n"
                   + json.dumps({"code": 3, "status": "read", "rows": [], "text": "x"}) + "\n")
    asked: list[str] = []
    fetch_pdfs(root, lambda url: (asked.append(url[-11:]) or (404, b"", "HTTP 404")), max_requests=5)  # type: ignore[func-returns-value]
    assert asked == ["900_101.pdf"]                                            # the re-read is tried once
    assert [r["shares"] for r in build(root / "raw" / "bff" / "egx").filter(source="pdf").iter_rows(named=True)] == [7]
    asked.clear()
    fetch_pdfs(root, lambda url: (asked.append(url[-11:]) or (404, b"", "HTTP 404")), max_requests=5)  # type: ignore[func-returns-value]
    assert asked == []                                                         # and never again


def test_the_table_merges_inline_and_pdf_rows_and_leaves_dual_listings_unmatched(tmp_path: Path) -> None:
    root = _archive(tmp_path)
    log = root / "silver" / "insider_trades" / "pdf_bulletins.jsonl"
    log.parent.mkdir(parents=True)
    row = {"company": "EXAMPLE MILLS", "position": "insider", "role": "insider", "side": "sell", "shares": 5}
    log.write_text(json.dumps({"code": 2, "status": "read", "rows": [row]}) + "\n")
    t = build(root / "raw" / "bff" / "egx")
    got = [(r["code"], str(r["session"]), r["company"], r["isin"], r["source"]) for r in t.iter_rows(named=True)]
    assert got == [(1, "2018-06-27", "Example Mills", "EGS00000001A", "inline"),
                   (1, "2018-06-27", "Twin Bank", None, "inline"),
                   (2, "2026-06-30", "EXAMPLE MILLS", "EGS00000001A", "pdf")]


def test_s25_runs_only_at_its_trigger() -> None:
    from datetime import date

    assert not due(5, date(2027, 9, 29))
    assert due(5, date(2027, 9, 30)) and due(0, date(2027, 1, 1))
