"""The results-archive backfill: newest settled quarters first, resumable, stops at a refusal."""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path

from warehouse.layout import Warehouse
from warehouse.results_history import archive_dir, backfill_results, quarters

BLOCK = "<html><title>Request Rejected</title></html>"


def page(total_pages: int) -> str:
    return json.dumps({"success": True, "totalPages": total_pages, "totalCount": 3, "data": [{"code": 1}]})


def test_only_settled_quarters_newest_first() -> None:
    q = quarters(date(2026, 11, 1), first=(2026, 1))
    assert [label for label, _, _ in q] == ["2026Q3", "2026Q2", "2026Q1"]
    assert q[0][1:] == (date(2026, 7, 1), date(2026, 9, 30))
    assert quarters(date(2026, 10, 5), first=(2026, 2))[0][0] == "2026Q2", "Q3 not settled 5 days after"


def test_all_pages_of_a_quarter_then_marked_done_and_never_asked_again(tmp_path: Path) -> None:
    w = Warehouse(root=tmp_path)
    w.ensure()
    calls: list[dict[str, object]] = []

    def fetch(url: str, *, json_body: dict[str, object]):
        calls.append(json_body)
        return 200, page(2), ""

    run = backfill_results(w, fetch, max_requests=3, today=date(2026, 11, 1))
    assert run.requests == 3 and run.quarters_completed == ["2026Q3"]
    assert calls[0]["secIds"] == [6] and calls[0]["pageSize"] == 200 and calls[0]["dateFrom"] == "2026-07-01"
    assert (archive_dir(w) / "2026Q3.done").exists()
    again = backfill_results(w, fetch, max_requests=1, today=date(2026, 11, 1))
    assert calls[-1]["dateFrom"] == "2026-04-01" and again.requests == 1


def test_a_refusal_is_skipped_and_saves_nothing(tmp_path: Path) -> None:
    w = Warehouse(root=tmp_path)
    w.ensure()
    run = backfill_results(w, lambda url, **_: (200, BLOCK, ""), max_requests=10, today=date(2026, 11, 1))
    assert run.requests == 10 and run.skipped and "refused" in run.skipped[0]
    assert not list(archive_dir(w).glob("*.json"))
    assert not list(archive_dir(w).glob("*.done")), "a refused quarter is asked again next run"


def test_it_stops_when_the_shared_budget_has_no_room(tmp_path: Path) -> None:
    w = Warehouse(root=tmp_path)
    w.ensure()
    run = backfill_results(w, lambda url, **_: (200, page(1), ""), max_requests=10, room=lambda: False,
                           today=date(2026, 11, 1))
    assert run.requests == 0 and run.stopped_reason


# --- The disclosure archive (sections other than results) ---------------------------------------------------

from warehouse.results_history import backfill_disclosures, disclosure_dir, disclosure_rows  # noqa: E402

NAMES = {3: "General", 4: "Corporate Actions", 5: "General Assemblies", 7: "Insider Trading Executions/Treasury Stocks",
         8: "Shareholding Structure", 16: "Trading Notices"}


def section_page(section: int, code: int) -> str:
    return json.dumps({"success": True, "totalPages": 1, "totalCount": 1,
                       "data": [{"code": code, "dateStamp": "2026-08-01T10:00:00", "isin": "EGS1", "heading": "h",
                                 "section": f" {NAMES[section]} "}]})


def test_sections_are_named_from_egx_rows_then_the_most_useful_goes_first(tmp_path: Path) -> None:
    w = Warehouse(root=tmp_path)
    w.ensure()
    calls: list[int] = []

    def fetch(url: str, *, json_body: dict[str, object]):
        section = json_body["secIds"][0]  # type: ignore[index]
        calls.append(section)
        return 200, section_page(section, 100 * section + len(calls)), ""

    backfill_disclosures(w, fetch, max_requests=6, today=date(2026, 11, 1))
    assert sorted(calls) == [3, 4, 5, 7, 8, 16], "the newest quarter of each section first, to name it"
    assert (disclosure_dir(w, 4) / "section.name").read_text() == "Corporate Actions"
    calls.clear()
    backfill_disclosures(w, fetch, max_requests=2, today=date(2026, 11, 1))
    assert calls == [7, 7], "then insider and treasury trades (the whale agent), quarter after quarter"


def test_a_refusal_is_skipped_in_the_disclosure_night(tmp_path: Path) -> None:
    w = Warehouse(root=tmp_path)
    w.ensure()
    run = backfill_disclosures(w, lambda url, **_: (200, BLOCK, ""), max_requests=10, today=date(2026, 11, 1))
    assert run.requests == 10 and run.skipped and "refused" in run.skipped[0]


def test_each_disclosure_is_kept_once(tmp_path: Path) -> None:
    w = Warehouse(root=tmp_path)
    w.ensure()
    for section, label in ((4, "2026Q3_p1"), (4, "2026Q2_p1")):
        d = disclosure_dir(w, section)
        d.mkdir(parents=True, exist_ok=True)
        (d / f"{label}.json").write_text(section_page(section, 7))
    rows = disclosure_rows(w)
    assert len(rows) == 1 and rows[0]["section"] == "Corporate Actions" and rows[0]["isin"] == "EGS1"
