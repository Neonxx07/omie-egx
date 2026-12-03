"""The unattended daily capture: every failure recorded, no credential read.

All offline — the fetcher is injected, so a dead network, a WAF block page and
a half-failed run are all exercised deterministically.
"""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path

import pytest

from warehouse.daily import (
    ANNOUNCEMENTS,
    PERISHABLE,
    POST_BODIES,
    REFERENCE,
    capture_all,
    egx_sources,
    missing_days,
    reconcile,
    session_of,
)
from warehouse.layout import Warehouse

GOOD = json.dumps({"data": {"data": [{"isin": "EGS60121C018"}]}, "success": True})
OBJ = json.dumps({"data": {"status": "Closed"}, "success": True})
BLOCK = "<html><head><title>Request Rejected</title></head><body>…</body></html>"


def wh(tmp_path: Path) -> Warehouse:
    w = Warehouse(root=tmp_path)
    w.ensure()
    return w


def fetcher(mapping):
    def _f(url: str, **_: object):
        for key, value in mapping.items():
            if key in url:
                return value
        return (200, OBJ, "")
    return _f


ALL_GOOD = fetcher({"market-watch": (200, GOOD, "")})


# ------------------------------------------------------------- happy path


def test_a_clean_run_captures_every_source(tmp_path: Path) -> None:
    run = capture_all(wh(tmp_path), ALL_GOOD, capture_date=date(2026, 10, 8))
    assert run.captured == len(egx_sources())
    assert run.failed == []
    assert run.exit_code == 0


def test_files_are_keyed_by_date_and_source(tmp_path: Path) -> None:
    w = wh(tmp_path)
    capture_all(w, ALL_GOOD, capture_date=date(2026, 10, 8))
    day = w.raw / "daily" / "2026-10-08"
    assert (day / "market-watch.json").exists()
    assert (day / "investor-statistics.json").exists()


def test_a_rerun_overwrites_rather_than_duplicating(tmp_path: Path) -> None:
    """A retry after a partial failure must always be safe."""
    w = wh(tmp_path)
    capture_all(w, ALL_GOOD, capture_date=date(2026, 10, 8))
    before = sorted(p.name for p in (w.raw / "daily" / "2026-10-08").iterdir())
    capture_all(w, ALL_GOOD, capture_date=date(2026, 10, 8))
    after = sorted(p.name for p in (w.raw / "daily" / "2026-10-08").iterdir())
    assert before == after


def test_the_run_is_always_logged(tmp_path: Path) -> None:
    w = wh(tmp_path)
    capture_all(w, ALL_GOOD, capture_date=date(2026, 10, 8))
    assert (w.manifests / "daily_2026-10-08.json").exists()
    index = json.loads((w.manifests / "daily_index.json").read_text())
    assert "2026-10-08" in index


def test_market_status_is_recorded(tmp_path: Path) -> None:
    run = capture_all(wh(tmp_path), ALL_GOOD, capture_date=date(2026, 10, 8))
    assert run.market_status == "Closed"


def test_raw_metadata_records_that_no_login_was_used(tmp_path: Path) -> None:
    w = wh(tmp_path)
    capture_all(w, ALL_GOOD, capture_date=date(2026, 10, 8))
    meta = json.loads((w.raw / "daily" / "2026-10-08" / "market-watch.meta.json").read_text())
    assert meta["authenticated"] is False
    assert "sha256" in meta


# ------------------------------------------------------------- failures


def counting(response):
    calls: list[str] = []

    def _f(url: str, **_: object):
        calls.append(url)
        return response
    _f.calls = calls  # type: ignore[attr-defined]
    return _f


def test_a_block_page_at_http_200_is_not_success(tmp_path: Path) -> None:
    """The dangerous case: the appliance answers 200 with HTML. Recording it
    as success would turn a block into an empty market."""
    run = capture_all(wh(tmp_path), fetcher({"": (200, BLOCK, "")}),
                      capture_date=date(2026, 10, 8))
    assert run.captured == 0
    assert run.outcomes[0].status == "blocked"
    assert run.exit_code == 2


def test_a_block_is_recorded_and_the_other_sources_are_asked(tmp_path: Path) -> None:
    f = counting((200, BLOCK, ""))
    run = capture_all(wh(tmp_path), f, capture_date=date(2026, 10, 8))
    assert len(f.calls) == len(egx_sources())
    assert run.outcomes[0].status == "blocked"
    assert "not_attempted" not in [o.status for o in run.outcomes]


@pytest.mark.parametrize("response", [
    (403, "", "HTTP 403"), (429, "", "HTTP 429"),
    (None, "", "ConnectionResetError: [Errno 54] Connection reset by peer"),
])
def test_every_block_signature_is_skipped_not_stopped(tmp_path: Path, response) -> None:
    f = counting(response)
    capture_all(wh(tmp_path), f, capture_date=date(2026, 10, 8))
    assert len(f.calls) == len(egx_sources())


def test_a_timeout_is_recorded_and_is_not_a_block(tmp_path: Path) -> None:
    f = counting((None, "", "TimeoutError: The read operation timed out"))
    run = capture_all(wh(tmp_path), f, capture_date=date(2026, 10, 8))
    assert all(o.status == "unreachable" for o in run.outcomes)
    assert len(f.calls) == len(egx_sources())


def test_a_raising_fetcher_does_not_end_the_run(tmp_path: Path) -> None:
    calls = {"n": 0}

    def explode(url: str, **_: object):
        calls["n"] += 1
        raise RuntimeError("boom")

    run = capture_all(wh(tmp_path), explode, capture_date=date(2026, 10, 8))
    assert calls["n"] == len(egx_sources()), "every source must still be attempted"
    assert all(o.status == "error" for o in run.outcomes)


def test_one_dead_source_does_not_stop_the_others(tmp_path: Path) -> None:
    run = capture_all(
        wh(tmp_path),
        fetcher({"investor-statistics": (503, "", "HTTP 503")}),
        capture_date=date(2026, 10, 8),
    )
    assert run.captured == len(egx_sources()) - 1
    assert [o.source for o in run.failed] == ["investor-statistics"]


def test_a_failed_source_never_vanishes_from_the_report(tmp_path: Path) -> None:
    """A shorter list of successes must not be mistakable for a quiet market."""
    run = capture_all(
        wh(tmp_path), fetcher({"market-summaries": (500, "", "HTTP 500")}),
        capture_date=date(2026, 10, 8))
    assert len(run.outcomes) == len(egx_sources())
    assert "market-summaries" in [o.source for o in run.outcomes]


# ------------------------------------------------- perishable vs replayable


def test_perishable_loss_is_distinguished_from_an_ordinary_failure(tmp_path: Path) -> None:
    perished = capture_all(
        wh(tmp_path), fetcher({"investor-statistics": (500, "", "HTTP 500")}),
        capture_date=date(2026, 10, 8))
    replayable = capture_all(
        wh(tmp_path), fetcher({"egx30-weights": (500, "", "HTTP 500")}),
        capture_date=date(2026, 10, 9))

    assert perished.perishable_lost and perished.exit_code == 2
    assert not replayable.perishable_lost and replayable.exit_code == 1


def test_the_perishable_set_is_the_endpoints_with_no_date_parameter() -> None:
    assert set(PERISHABLE) == {
        "market-watch", "investor-statistics", "market-summaries", "index-data", "index-data-egx70",
    }


def test_perishable_sources_are_fetched_first(tmp_path: Path) -> None:
    """A run that dies half way must have saved what cannot be recovered."""
    order = [name for name, _ in egx_sources()]
    perishable_positions = [order.index(n) for n in PERISHABLE]
    assert max(perishable_positions) < len(PERISHABLE), "perishable sources must lead"


# ------------------------------------------------------------- gap reporting


def test_missing_days_reports_uncaptured_dates(tmp_path: Path) -> None:
    w = wh(tmp_path)
    capture_all(w, ALL_GOOD, capture_date=date(2026, 10, 6))
    capture_all(w, ALL_GOOD, capture_date=date(2026, 10, 8))
    gaps = missing_days(w, date(2026, 10, 5), date(2026, 10, 8))
    assert gaps == ["2026-10-05", "2026-10-07"]


def test_missing_days_on_an_empty_warehouse_reports_everything(tmp_path: Path) -> None:
    gaps = missing_days(wh(tmp_path), date(2026, 10, 6), date(2026, 10, 8))
    assert len(gaps) == 3


# --------------------------------------------------- the no-credential rule


def test_the_daily_path_reads_no_credential() -> None:
    """A background job that touches the OS keyring can raise an unlock
    prompt and hang forever. Unattended operation depends on this staying
    true, so it is asserted rather than remembered."""
    import ast

    import warehouse.daily as daily_module
    import warehouse.egx_browser as browser_module

    forbidden_modules = {"keyring", "getpass", "core.credentials"}
    forbidden_names = {"resolve_secret", "load_key", "reveal"}

    for module in (daily_module, browser_module):
        tree = ast.parse(Path(module.__file__).read_text())
        imported: set[str] = set()
        called: set[str] = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                imported.update(a.name for a in node.names)
            elif isinstance(node, ast.ImportFrom):
                if node.module:
                    imported.add(node.module)
                imported.update(f"{node.module}.{a.name}" for a in node.names if node.module)
            elif isinstance(node, ast.Attribute):
                called.add(node.attr)
            elif isinstance(node, ast.Name):
                called.add(node.id)

        leaked = {m for m in imported if any(m.startswith(f) for f in forbidden_modules)}
        assert not leaked, f"{module.__name__} imports {leaked}; the unattended path reads no credential"
        assert not (called & forbidden_names), (
            f"{module.__name__} calls {called & forbidden_names}; "
            "the unattended path reads no credential"
        )


def test_no_credential_appears_in_a_written_manifest(tmp_path: Path) -> None:
    w = wh(tmp_path)
    capture_all(w, ALL_GOOD, capture_date=date(2026, 10, 8))
    blob = (w.manifests / "daily_2026-10-08.json").read_text().lower()
    for forbidden in ("authorization", "cookie", "password", "api_key", "bearer"):
        assert forbidden not in blob


def test_the_manifest_states_it_was_unauthenticated(tmp_path: Path) -> None:
    w = wh(tmp_path)
    run = capture_all(w, ALL_GOOD, capture_date=date(2026, 10, 8))
    assert any("without authentication" in n for n in run.summary()["notes"])


# ------------------------------------------------------------- exit codes


@pytest.mark.parametrize(
    "broken,expected",
    [(None, 0), ("egx30-weights", 1), ("market-watch", 2)],
)
def test_exit_code_reflects_severity(tmp_path: Path, broken, expected) -> None:
    f = ALL_GOOD if broken is None else fetcher({broken: (500, "", "HTTP 500")})
    run = capture_all(wh(tmp_path), f, capture_date=date(2026, 10, 8))
    assert run.exit_code == expected


# ------------------------------------------------------- the lightness rule


HEAVY = ("polars", "duckdb", "pandera", "pyarrow", "pandas", "playwright")


def _module_level_imports(module) -> set[str]:
    """Top-level imports only — those inside a function are paid lazily."""
    import ast

    tree = ast.parse(Path(module.__file__).read_text())
    names: set[str] = set()
    for node in tree.body:  # body, not walk: function-local imports are fine
        if isinstance(node, ast.Import):
            names.update(a.name.split(".")[0] for a in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            names.add(node.module.split(".")[0])
        elif isinstance(node, (ast.If, ast.Try)):
            for inner in ast.walk(node):
                if isinstance(inner, ast.Import):
                    names.update(a.name.split(".")[0] for a in inner.names)
                elif isinstance(inner, ast.ImportFrom) and inner.module:
                    names.add(inner.module.split(".")[0])
    return names


def test_the_daily_path_imports_no_analytical_stack() -> None:
    """The scheduled job fetches eight JSON documents. It has no business
    importing a dataframe library, a database engine or a browser.

    Measured 2026-10-08: importing them at module level cost 156 MB resident
    and 0.74 s of start-up; deferring them to the commands that use them made
    the same import 21 MB and 0.03 s. This is asserted rather than remembered
    because a single convenience import at the top of a file silently undoes
    it, and nothing would fail -- the job would just get six times heavier.
    """
    import warehouse.cli as cli_module
    import warehouse.daily as daily_module
    import warehouse.egx_http as http_module

    for module in (cli_module, daily_module, http_module):
        found = _module_level_imports(module) & set(HEAVY)
        assert not found, (
            f"{module.__name__} imports {sorted(found)} at module level; "
            "move it inside the command that needs it (docs/RESOURCE_BUDGET.md)"
        )


def test_the_default_fetcher_is_not_a_browser() -> None:
    """Chromium costs hundreds of megabytes to render nothing."""
    from warehouse.egx_http import HttpFetcher, make_fetcher

    assert isinstance(make_fetcher(), HttpFetcher)


def test_a_response_is_not_buffered_without_limit() -> None:
    """An endpoint that starts streaming is how a 30 MB job becomes an
    out-of-memory one on an unattended machine."""
    from warehouse.egx_http import MAX_BYTES

    assert 0 < MAX_BYTES <= 64 * 1024 * 1024


# ------------------------------------------------- sessions, not capture dates
# Synthetic payloads (test-only), shaped like the real EGX envelopes.


def mw(write_time: str) -> str:
    return json.dumps({"data": {"data": [{"isin": "EGS60121C018", "writeTime": write_time}]},
                       "success": True})


def idx(day: str) -> str:
    return json.dumps({"data": {"liveIndex": {"indexDay": f"{day}T00:00:00"}}, "success": True})


def inv(day: str | None) -> str:
    stats = {"tradeDate": f"{day}T14:29:58"} if day else None
    return json.dumps({"data": {"invsetorsStatistics": stats, "investorsType": []},
                       "success": True})


def session_fetcher(day: str, **overrides):
    mapping = {"market-watch": (200, mw(day.replace("-", "") + "1535"), ""),
               "index-data": (200, idx(day), ""),
               "investor-statistics": (200, inv(day), "")}
    mapping.update(overrides)
    return fetcher(mapping)


TIMEOUT = (None, "", "TimeoutError: The read operation timed out")


def test_each_dated_source_names_its_own_session() -> None:
    assert session_of("market-watch", json.loads(mw("202610151535"))) == "2026-10-15"
    assert session_of("index-data", json.loads(idx("2026-10-15"))) == "2026-10-15"
    assert session_of("investor-statistics", json.loads(inv("2026-10-15"))) == "2026-10-15"
    rows = [{"lasT_TRADE_DATE": "2026-10-14T00:00:00"}] * 3 + [{"lasT_TRADE_DATE": "2026-04-08T00:00:00"}]
    assert session_of("stock-info", {"data": rows}) == "2026-10-14"


def test_an_undated_or_empty_payload_names_no_session() -> None:
    """Never fall back to the capture date."""
    assert session_of("market-summaries", {"data": {"records": []}}) is None
    assert session_of("investor-statistics", json.loads(inv(None))) is None
    assert session_of("market-watch", {"data": {"data": [{"writeTime": "garbage"}]}}) is None


def test_a_weekend_capture_is_thursdays_session(tmp_path: Path) -> None:
    run = capture_all(wh(tmp_path), session_fetcher("2026-10-15"),
                      capture_date=date(2026, 10, 17))
    assert run.capture_date == "2026-10-17" and run.session == "2026-10-15"
    assert run.sessions["market-summaries"] == "2026-10-15", "undated, takes the run's session"


def test_a_later_capture_of_the_same_session_closes_the_loss(tmp_path: Path) -> None:
    """The 2026-10-15 case: market-watch timed out on Thursday, Saturday's
    capture holds Thursday's session. It was never lost."""
    w = wh(tmp_path)
    thursday = capture_all(w, session_fetcher("2026-10-15", **{"market-watch": TIMEOUT}),
                           capture_date=date(2026, 10, 15))
    assert [o.source for o in thursday.perishable_lost] == ["market-watch"]

    capture_all(w, session_fetcher("2026-10-15"), capture_date=date(2026, 10, 17))

    index = json.loads((w.manifests / "daily_index.json").read_text())
    assert index["2026-10-15"]["perishable_lost"] == []
    assert index["2026-10-15"]["perishable_recovered"] == {"market-watch": "2026-10-17"}
    manifest = json.loads((w.manifests / "daily_2026-10-15.json").read_text())
    assert manifest["perishable_recovered"] == {"market-watch": "2026-10-17"}
    assert manifest["exit_code"] == 2, "the original run record is kept as evidence"


def test_a_capture_of_a_different_session_does_not_close_the_loss(tmp_path: Path) -> None:
    w = wh(tmp_path)
    capture_all(w, session_fetcher("2026-10-15", **{"market-watch": TIMEOUT}),
                capture_date=date(2026, 10, 15))
    capture_all(w, session_fetcher("2026-10-18"), capture_date=date(2026, 10, 18))
    index = json.loads((w.manifests / "daily_index.json").read_text())
    assert index["2026-10-15"]["perishable_lost"] == ["market-watch"]


def test_a_loss_whose_session_cannot_be_named_stays_lost(tmp_path: Path) -> None:
    """A run where every dated source failed: nothing is assumed."""
    w = wh(tmp_path)
    dead = {s: TIMEOUT for s in ("market-watch", "index-data", "investor-statistics")}
    capture_all(w, session_fetcher("2026-10-15", **dead), capture_date=date(2026, 10, 15))
    capture_all(w, session_fetcher("2026-10-15"), capture_date=date(2026, 10, 17))
    index = json.loads((w.manifests / "daily_index.json").read_text())
    assert set(index["2026-10-15"]["perishable_lost"]) >= {"market-watch", "index-data"}


def test_index_entries_from_before_sessions_are_reconciled_once(tmp_path: Path) -> None:
    w = wh(tmp_path)
    capture_all(w, session_fetcher("2026-10-15", **{"market-watch": TIMEOUT}),
                capture_date=date(2026, 10, 15))
    capture_all(w, session_fetcher("2026-10-15"), capture_date=date(2026, 10, 17))
    path = w.manifests / "daily_index.json"
    legacy = json.loads(path.read_text())
    for entry in legacy.values():   # as the 2026-10-08..17 runs wrote them
        for key in ("session", "sessions", "perishable_recovered"):
            entry.pop(key)
    legacy["2026-10-15"]["perishable_lost"] = ["market-watch"]
    path.write_text(json.dumps(legacy))

    assert reconcile(w) == [("2026-10-15", "market-watch", "2026-10-17")]
    stored = json.loads(path.read_text())
    assert stored["2026-10-17"]["sessions"]["market-watch"] == "2026-10-15"
    assert reconcile(w) == [], "nothing left to recover"


def test_reference_snapshots_are_captured_but_not_perishable(tmp_path: Path) -> None:
    names = [name for name, _ in egx_sources()]
    assert set(REFERENCE) <= set(names) and not set(REFERENCE) & set(PERISHABLE)
    run = capture_all(wh(tmp_path), fetcher({"stock-info": (500, "", "HTTP 500")}),
                      capture_date=date(2026, 10, 8))
    assert run.exit_code == 1 and not run.perishable_lost


# ----------------------------------------------- financial-statement announcements


def test_statement_announcements_are_asked_by_post_with_a_30_day_window(tmp_path: Path) -> None:
    """EGX keeps ~4 months of them; a daily overlapping window loses nothing."""
    seen: dict[str, object] = {}

    def f(url: str, **kwargs: object):
        if "financial-statements-filter" in url:
            seen.update(kwargs)
        return (200, OBJ, "")

    run = capture_all(wh(tmp_path), f, capture_date=date(2026, 11, 1))
    body = seen["json_body"]
    assert body == {"interval": 50, "pageNumber": 1, "pageSize": 100,
                    "dateFrom": "2026-10-02", "dateTo": "2026-11-01"}
    assert set(POST_BODIES) == set(ANNOUNCEMENTS)
    assert any(o.source == "financial-statements" and o.ok for o in run.outcomes)


def test_a_failed_statement_capture_is_not_a_perishable_loss(tmp_path: Path) -> None:
    run = capture_all(wh(tmp_path), fetcher({"financial-statements-filter": (500, "", "HTTP 500")}),
                      capture_date=date(2026, 11, 1))
    assert not run.perishable_lost
    assert not set(ANNOUNCEMENTS) & set(PERISHABLE)
