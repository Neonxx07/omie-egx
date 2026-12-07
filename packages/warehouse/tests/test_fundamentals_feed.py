"""EGX's own dated fundamentals: statement announcements and the stock-info history.

Every figure here is SYNTHETIC; the layouts mirror the EGX responses recorded
in docs/FINANCIAL_STATEMENTS_DISCOVERY.md.
"""

from __future__ import annotations

import json
from pathlib import Path

import polars as pl

from warehouse.fundamentals_feed import (
    build_statement_announcements, build_stock_info_history, parse_announcement,
)
from warehouse.layout import Warehouse

RESULTS = {
    "code": 294887, "dateStamp": "2026-09-20T12:18:12",
    "heading": "Atlas for Investment (AIFI.CA) Reports 6 Months Standalone Results",
    "content": ("Company Name : Atlas for Investment<br />ISIN Code : EGS071L1C018<br />Currency : EGP<br />"
                "F/S Standalone Period : From 01/01/2026 To 30/06/2026<br />Net Profit : 134,555<br />"
                "F/S Standalone Period : From 01/01/2025 To 30/06/2025<br />Net Comparative Loss : 2,417,093<br />"
                "Audit Status : Reviewed<br />"
                '<a href="/downloads/Bulletins/344385_1.pdf">The Financial Statements (2,167 KB)</a>'),
}
LOSS = {**RESULTS, "code": 294900,
        "content": RESULTS["content"].replace("Net Profit : 134,555", "Net Loss : 9,000")}
ATTACHMENT = {
    "code": 294876, "dateStamp": "2026-09-20T10:00:00",
    "heading": "Misr Fertilizers (MFPC.CA) Financial Statements",
    "content": ("Company: Misr Fertilizers<br>Symbols: EGS39061C014<br>Reuters: MFPC.CA<br>Content : <br>"
                "Attached are the financial statements for the fiscal period ending on 30/06/2026 in English.<br>"
                '<a href="/downloads/Bulletins/344376_1.pdf">The Financial Statements in English (2,341 KB)</a>'),
}


def test_a_results_announcement_is_read_with_signs_from_the_labels() -> None:
    a = parse_announcement(RESULTS)
    assert (a.isin, a.reuters, a.shape, a.scope) == ("EGS071L1C018", "AIFI.CA", "results", "standalone")
    assert (a.period_start, a.period_end) == ("2026-01-01", "2026-06-30")
    assert a.net_profit == 134555.0
    assert a.comparative_net_profit == -2417093.0, "the sign is in the label, not the number"
    assert (a.currency, a.audit_status, a.pdf_path) == ("EGP", "Reviewed", "/downloads/Bulletins/344385_1.pdf")


def test_a_net_loss_is_negative() -> None:
    assert parse_announcement(LOSS).net_profit == -9000.0


def test_an_attachment_has_no_figures_and_invents_none() -> None:
    a = parse_announcement(ATTACHMENT)
    assert (a.isin, a.reuters, a.shape) == ("EGS39061C014", "MFPC.CA", "attachment")
    assert a.net_profit is None and a.period_start is None and a.scope is None


def _capture(w: Warehouse, day: str, source: str, payload: object) -> None:
    folder = w.raw / "daily" / day
    folder.mkdir(parents=True, exist_ok=True)
    (folder / f"{source}.json").write_text(json.dumps(payload), encoding="utf-8")


def test_announcements_are_kept_once_with_the_day_omie_first_saw_them(tmp_path: Path) -> None:
    w = Warehouse(root=tmp_path)
    w.ensure()
    _capture(w, "2026-10-30", "financial-statements", {"data": [RESULTS, ATTACHMENT], "success": True})
    _capture(w, "2026-10-31", "financial-statements", {"data": [RESULTS, LOSS], "success": True})
    out = build_statement_announcements(w)
    frame = pl.read_parquet(out["path"])
    assert out["announcements"] == 3
    assert frame.filter(pl.col("code") == 294887)["first_captured"].to_list() == ["2026-10-30"]


def test_stock_info_history_keeps_one_row_per_trade_date(tmp_path: Path) -> None:
    w = Warehouse(root=tmp_path)
    w.ensure()
    row = {"isin": "EGS21171C011", "reuters": "ZMID.CA", "listeD_SHARES": 1_000_000_000, "lasT_CP": 6.31,
           "markeT_CAP": 6_310_000_000, "pe": 8.86, "yield": 3.96, "coupoN_VALUE": 0.25,
           "paY_DATE": "2026-04-30T00:00:00", "lasT_TRADE_DATE": "2026-10-28T00:00:00",
           "listinG_DATE": "1996-07-03T00:00:00"}
    _capture(w, "2026-10-29", "stock-info", {"data": [row]})
    _capture(w, "2026-10-30", "stock-info", {"data": [{**row, "pe": 8.9}]})       # same trade date, later capture
    _capture(w, "2026-10-31", "stock-info", {"data": [{**row, "lasT_TRADE_DATE": "2026-10-30T00:00:00"}]})
    out = build_stock_info_history(w)
    frame = pl.read_parquet(out["path"])
    assert (out["rows"], out["trade_dates"]) == (2, 2)
    first = frame.filter(pl.col("trade_date") == pl.date(2026, 10, 28))
    assert first["pe"].to_list() == [8.9] and first["captured"].to_list() == ["2026-10-30"]
    assert first["listed_shares"].to_list() == [1e9]


def test_a_stated_unit_on_the_form_is_applied() -> None:
    """EFG Holding's forms say "Value In Thousand"; a bare figure stands as printed."""
    from warehouse.fundamentals_feed import parse_announcement

    row = {"code": 293826, "dateStamp": "2026-08-24T14:18:41", "heading": "EFG Holding Group (HRHO.CA)",
           "content": "Company Name : EFG Holding Group<br>ISIN Code : EGS69101C011<br>Currency : EGP<br>"
                      "F/S Consolidated Period : From 01/01/2026 To 30/06/2026<br>Net Profit : 2,898,967 Value In Thousand<br>"
                      "F/S Consolidated Period : From 01/01/2025 To 30/06/2025<br>Net Comparative Profit : 2,860,149 Value In Thousand<br>"
                      "Audit Status : Reviewed"}
    a = parse_announcement(row)
    assert a.net_profit == 2_898_967_000.0 and a.comparative_net_profit == 2_860_149_000.0 and a.scope == "consolidated"


def test_an_impossible_period_date_is_dropped_not_guessed() -> None:
    bad = {**RESULTS, "content": str(RESULTS["content"]).replace("30/06/2025", "31/13/2025")}
    a = parse_announcement(bad)
    assert (a.period_start, a.period_end) == ("2026-01-01", "2026-06-30"), "the good period still reads"
    assert a.comparative_start is None and a.comparative_end is None
