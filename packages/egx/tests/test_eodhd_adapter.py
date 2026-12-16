"""EODHD adapter tests.

**No live credentials and no network.** The HTTP layer is injected, so the
suite runs for anyone who checks out the repository without a subscription —
which is also what keeps CI honest about the fact that this project ships
code, not data.

Every price and volume in this file is SYNTHETIC — not market data. The
payloads mirror the EODHD /api/eod JSON schema (field names, row shape, and
the free-tier ``warning`` key) as served in 2026, not its values.
"""

from datetime import date, datetime
from typing import Any

import pytest

from core.credentials import Secret
from core.store import BitemporalStore
from core.types import Currency, EntityRef
from egxdata.adapters.eodhd import EodhdAdapter, EodhdError

KEY = "sk-live-abcdef1234567890"
COMI = EntityRef(ticker="COMI", venue="EGX")

# SYNTHETIC — not market data; mirrors the EODHD /api/eod row schema.
# Sunday-Thursday: 2025-01-05 is a Sunday, 2025-01-09 a Thursday.
PAYLOAD: list[dict[str, Any]] = [
    {"date": "2025-01-05", "open": 100.0, "high": 100.9, "low": 99.8, "close": 100.6,
     "adjusted_close": 99.1, "volume": 320000},
    {"date": "2025-01-06", "open": 100.6, "high": 101.2, "low": 100.4, "close": 101.0,
     "adjusted_close": 99.5, "volume": 280000},
    # Nothing traded: the observable signature of a halt in EOD data.
    {"date": "2025-01-07", "open": 101.0, "high": 101.0, "low": 101.0, "close": 101.0,
     "adjusted_close": 99.5, "volume": 0},
]


class FakeResponse:
    def __init__(self, payload: Any, error: Exception | None = None) -> None:
        self._payload = payload
        self._error = error
        self.status_code = 200

    def raise_for_status(self) -> None:
        if self._error:
            raise self._error

    def json(self) -> Any:
        return self._payload


class FakeSession:
    def __init__(self, payload: Any = None, error: Exception | None = None) -> None:
        self.payload = PAYLOAD if payload is None else payload
        self.error = error
        self.last_url: str | None = None
        self.last_params: dict[str, str] | None = None

    def get(
        self,
        url: str,
        params: dict[str, str] | None = None,
        *,
        timeout: float | tuple[float | None, float | None] | None = None,
    ) -> FakeResponse:
        self.last_url = url
        self.last_params = params
        return FakeResponse(self.payload, self.error)


def make_adapter(session: FakeSession) -> EodhdAdapter:
    return EodhdAdapter(api_key=Secret(KEY), session=session)


# ---- fetching and parsing ---------------------------------------------


def test_fetch_builds_bars_for_the_egx_venue() -> None:
    session = FakeSession()

    report = make_adapter(session).fetch("COMI", date(2025, 1, 1), date(2025, 1, 31))

    assert [b.effective_date for b in report.bars] == [
        date(2025, 1, 5), date(2025, 1, 6), date(2025, 1, 7)
    ]
    assert all(b.entity == COMI for b in report.bars)
    assert all(b.currency is Currency.EGP for b in report.bars)


def test_request_targets_the_egx_suffixed_symbol_and_date_range() -> None:
    session = FakeSession()

    make_adapter(session).fetch("COMI", date(2025, 1, 1), date(2025, 1, 31))

    assert session.last_url is not None and session.last_url.endswith("/COMI.EGX")
    assert session.last_params is not None
    assert session.last_params["from"] == "2025-01-01"
    assert session.last_params["to"] == "2025-01-31"
    assert session.last_params["period"] == "d"


def test_raw_close_is_stored_not_the_vendor_adjusted_close() -> None:
    """docs/BRIEF.md §3 requires corporate actions from MCDR for a correct
    adjusted series. Adopting EODHD's undisclosed adjustment methodology
    instead would silently invalidate any event study built on it."""
    session = FakeSession()

    report = make_adapter(session).fetch("COMI", date(2025, 1, 1), date(2025, 1, 31))

    assert report.bars[0].close == 100.6
    assert report.bars[0].close != 99.1


def test_zero_volume_day_is_flagged_as_halted() -> None:
    session = FakeSession()

    report = make_adapter(session).fetch("COMI", date(2025, 1, 1), date(2025, 1, 31))

    halted = [b for b in report.bars if b.halt_flag]
    assert [b.effective_date for b in halted] == [date(2025, 1, 7)]


def test_limit_hit_is_never_asserted_from_eod_data() -> None:
    """EOD data cannot determine a limit hit -- there is no price band in
    the payload. False here means UNKNOWN, and this test exists to pin that
    the adapter does not pretend otherwise by inferring one."""
    session = FakeSession()

    report = make_adapter(session).fetch("COMI", date(2025, 1, 1), date(2025, 1, 31))

    assert all(b.limit_hit is False for b in report.bars)


def test_malformed_rows_are_dropped_and_counted_never_coerced_to_zero() -> None:
    """A fabricated 0.0 close would enter the store as a real price."""
    session = FakeSession(
        payload=[
            {"date": "2025-01-05", "close": 100.6, "volume": 100},
            {"date": "2025-01-06", "close": None, "volume": 100},
            {"date": "not-a-date", "close": 1.0, "volume": 1},
            {"volume": 5},
        ]
    )

    report = make_adapter(session).fetch("COMI", date(2025, 1, 1), date(2025, 1, 31))

    assert len(report.bars) == 1
    assert report.rows_missing_fields == 3
    assert all(b.close > 0 for b in report.bars)


def test_non_list_payload_raises() -> None:
    session = FakeSession(payload={"error": "invalid symbol"})

    with pytest.raises(EodhdError):
        make_adapter(session).fetch("COMI", date(2025, 1, 1), date(2025, 1, 31))


# ---- calendar validation ----------------------------------------------


def test_bars_on_non_trading_days_are_reported_not_silently_ingested() -> None:
    """EGX trades Sunday-Thursday. A Friday or Saturday bar means the
    vendor's calendar or our symbol is wrong. With only one licensed source,
    this is one of the few automated correctness checks available."""
    session = FakeSession(
        payload=[
            {"date": "2025-01-05", "close": 100.6, "volume": 100},  # Sunday
            {"date": "2025-01-10", "close": 100.9, "volume": 100},  # Friday
            {"date": "2025-01-11", "close": 101.1, "volume": 100},  # Saturday
        ]
    )

    report = make_adapter(session).fetch("COMI", date(2025, 1, 1), date(2025, 1, 31))

    assert report.non_trading_day_dates == [date(2025, 1, 10), date(2025, 1, 11)]


# ---- credential handling ----------------------------------------------


def test_api_key_is_sent_but_never_appears_in_repr() -> None:
    session = FakeSession()
    adapter = make_adapter(session)

    adapter.fetch("COMI", date(2025, 1, 1), date(2025, 1, 31))

    assert session.last_params is not None
    assert session.last_params["api_token"] == KEY, "the key must actually reach the vendor"
    assert KEY not in repr(adapter)
    assert "REDACTED" in repr(adapter)


def test_api_key_never_appears_in_an_exception_message() -> None:
    """EODHD takes the token as a query parameter, so it lands in
    response.url and therefore in raise_for_status text. Every error raised
    from the adapter is scrubbed."""
    leaky = RuntimeError(
        f"404 Client Error for url: https://eodhd.com/api/eod/COMI.EGX?api_token={KEY}&fmt=json"
    )
    session = FakeSession(error=leaky)

    with pytest.raises(EodhdError) as excinfo:
        make_adapter(session).fetch("COMI", date(2025, 1, 1), date(2025, 1, 31))

    assert KEY not in str(excinfo.value)
    assert "REDACTED" in str(excinfo.value)


def test_api_key_never_appears_in_the_chained_traceback() -> None:
    """`raise ... from None` suppresses the original exception, which would
    otherwise carry the unredacted URL into the traceback a user pastes into
    an issue."""
    leaky = RuntimeError(f"boom api_token={KEY}")
    session = FakeSession(error=leaky)

    with pytest.raises(EodhdError) as excinfo:
        make_adapter(session).fetch("COMI", date(2025, 1, 1), date(2025, 1, 31))

    assert excinfo.value.__cause__ is None
    assert excinfo.value.__context__ is None or KEY not in str(excinfo.value.__context__)


def test_api_key_is_never_written_to_the_experiment_log() -> None:
    store = BitemporalStore()
    session = FakeSession()

    make_adapter(session).run(store, "COMI", date(2025, 1, 1), date(2025, 1, 31))

    logged = store.experiment_runs()
    assert len(logged) == 1
    serialised = f"{logged[0].parameters} {logged[0].result} {logged[0].model_id}"
    assert KEY not in serialised
    assert "api_token" not in serialised


# ---- the run chokepoint -----------------------------------------------


def test_run_seeds_the_store_and_logs_the_run() -> None:
    store = BitemporalStore()
    session = FakeSession()

    run = make_adapter(session).run(store, "COMI", date(2025, 1, 1), date(2025, 1, 31))

    stored = store.bars_asof(COMI, asof=date(2025, 12, 31))
    assert len(stored) == 3

    logged = store.experiment_runs()
    assert len(logged) == 1
    assert logged[0].run_id == run.run_id
    assert logged[0].result["bars_written"] == 3


def test_free_tier_window_warning_is_surfaced_not_counted_as_corrupt_data() -> None:
    """The real EODHD free-tier response for a request outside the entitled
    one-year window. It is a well-formed answer carrying no prices, and
    previously appeared only as `rows_missing_fields: 1` with the
    explanation discarded -- which made the cause invisible."""
    session = FakeSession(
        payload=[{"warning": "Data is limited by one year as you have free subscription"}]
    )

    report = make_adapter(session).fetch("COMI", date(2020, 1, 1), date(2020, 3, 31))

    assert report.bars == []
    assert report.dropped_rows == [], "a vendor message is not a malformed row"
    assert len(report.vendor_messages) == 1
    assert "limited by one year" in report.vendor_messages[0]


def test_dropped_rows_retain_their_content_and_reason() -> None:
    """Counting a drop without keeping what it contained makes the cause
    undiagnosable -- the flaw that hid the free-tier warning."""
    session = FakeSession(
        payload=[
            {"date": "2025-01-05", "close": 100.6, "volume": 100},
            {"date": "2025-01-06", "volume": 100},
            {"date": "not-a-date", "close": 1.0, "volume": 1},
        ]
    )

    report = make_adapter(session).fetch("COMI", date(2025, 1, 1), date(2025, 1, 31))

    reasons = [r.reason for r in report.dropped_rows]
    assert any("missing required field" in r and "close" in r for r in reasons)
    assert any("unparseable date" in r for r in reasons)
    assert any("2025-01-06" in r.content for r in report.dropped_rows)


def test_dropped_row_content_is_redacted_of_credentials() -> None:
    session = FakeSession(payload=[{"date": "x", "close": 1.0, "volume": 1, "echo": f"token={KEY}"}])

    report = make_adapter(session).fetch("COMI", date(2025, 1, 1), date(2025, 1, 31))

    assert len(report.dropped_rows) == 1
    assert KEY not in report.dropped_rows[0].content
    assert "REDACTED" in report.dropped_rows[0].content


def test_dropped_row_samples_are_capped() -> None:
    """A wholly unexpected payload must not put an unbounded blob into the
    immutable experiment log."""
    session = FakeSession(payload=[{"bad": i} for i in range(50)])

    report = make_adapter(session).fetch("COMI", date(2025, 1, 1), date(2025, 1, 31))

    assert len(report.dropped_rows) == 10


def test_vendor_message_and_samples_reach_the_experiment_log() -> None:
    store = BitemporalStore()
    session = FakeSession(
        payload=[{"warning": "Data is limited by one year as you have free subscription"}]
    )

    make_adapter(session).run(store, "COMI", date(2020, 1, 1), date(2020, 3, 31))

    result = store.experiment_runs()[0].result
    assert result["bars_written"] == 0
    assert any("limited by one year" in m for m in result["vendor_messages"])
    assert result["rows_dropped"] == 0


def test_run_records_data_quality_findings_after_the_fetch() -> None:
    """Findings are computed after the fetch, not before -- passing a plain
    dict at the call site would always have been empty."""
    store = BitemporalStore()
    session = FakeSession(
        payload=[
            {"date": "2025-01-05", "close": 100.6, "volume": 100},
            {"date": "2025-01-10", "close": 100.9, "volume": 100},  # Friday
        ]
    )

    make_adapter(session).run(store, "COMI", date(2025, 1, 1), date(2025, 1, 31))

    result = store.experiment_runs()[0].result
    assert result["non_trading_day_rows"] == 1
    assert result["non_trading_day_dates"] == ["2025-01-10"]
    assert "single-source" in result["reconciliation"]


def test_run_records_that_reconciliation_did_not_happen() -> None:
    """docs/BRIEF.md §4 wants two independent sources reconciled. Only one is
    subscribed, so every run states that the check was not performed rather
    than leaving its absence implicit."""
    store = BitemporalStore()

    make_adapter(FakeSession()).run(store, "COMI", date(2025, 1, 1), date(2025, 1, 31))

    assert "no cross-vendor check" in store.experiment_runs()[0].result["reconciliation"]


def test_ingested_bars_respect_the_asof_filter() -> None:
    """Adapter-produced bars enter the same bitemporal discipline as
    everything else: knowledge_date is the bar's own date, so a bar is
    invisible before it existed."""
    store = BitemporalStore()

    make_adapter(FakeSession()).run(store, "COMI", date(2025, 1, 1), date(2025, 1, 31))

    assert store.bars_asof(COMI, asof=date(2025, 1, 4)) == []
    assert len(store.bars_asof(COMI, asof=date(2025, 1, 5))) == 1
    assert len(store.bars_asof(COMI, asof=date(2025, 1, 6))) == 2


def test_a_warning_attached_to_a_price_row_does_not_discard_the_price() -> None:
    """The real defect found in ADR 0033. EODHD does not send its free-tier
    warning as a standalone object — it attaches it to the **last price
    row**, OHLCV and all:

        {"date": "2026-08-20", "open": ..., "close": ...,
         "volume": ..., "warning": "Data is limited by one year ..."}

    Treating any message-bearing row as prose silently dropped that session
    from every pull this adapter ever made. It is why the project recorded
    242 available trading days when the vendor served 243, and it cost a real
    session off the end of every series — the most recent one, which is the
    one an event study is most likely to need.
    """
    session = FakeSession(
        payload=[
            {"date": "2025-01-05", "close": 100.6, "volume": 100},
            {
                "date": "2025-01-06",
                "open": 100.6,
                "high": 101.0,
                "low": 100.0,
                "close": 100.9,
                "volume": 200,
                "warning": "Data is limited by one year as you have free subscription",
            },
        ]
    )

    report = make_adapter(session).fetch("COMI", date(2025, 1, 1), date(2025, 1, 31))

    assert [b.effective_date for b in report.bars] == [date(2025, 1, 5), date(2025, 1, 6)]
    assert report.bars[-1].close == 100.9, "the price on the warning-bearing row must survive"
    # The warning is still surfaced -- recovering the bar must not lose it.
    assert len(report.vendor_messages) == 1
    assert "limited by one year" in report.vendor_messages[0]
    assert report.dropped_rows == []


def test_a_message_only_row_is_still_skipped() -> None:
    """The fix must not swing the other way and start fabricating bars from
    rows that have no prices in them."""
    session = FakeSession(
        payload=[
            {"date": "2025-01-05", "close": 100.6, "volume": 100},
            {"warning": "Data is limited by one year as you have free subscription"},
        ]
    )

    report = make_adapter(session).fetch("COMI", date(2025, 1, 1), date(2025, 1, 31))

    assert len(report.bars) == 1
    assert report.dropped_rows == []
    assert len(report.vendor_messages) == 1


# ---- ingestion completeness (ADR 0034) --------------------------------


class TruncatedPayload(list):  # type: ignore[type-arg]
    """A payload that reports more rows than it yields.

    This is the shape of the real hazard, not a contrivance: a paginated or
    truncated vendor response whose declared length exceeds what actually
    arrives. The parser cannot see the difference, which is precisely why the
    count has to come from the payload rather than from the loop.
    """

    def __init__(self, rows: list[Any], declared: int) -> None:
        super().__init__(rows)
        self._declared = declared

    def __len__(self) -> int:
        return self._declared


def test_a_payload_larger_than_what_the_parser_accepts_fails_the_run() -> None:
    """The invariant through the adapter: five rows declared, three delivered.

    The old behaviour would have returned three bars and reported success --
    exactly the 242/243 failure, where a shorter series was indistinguishable
    from a shorter market.
    """
    from core.ingestion import IngestionIncomplete

    rows = [
        {"date": "2025-01-05", "close": 100.6, "volume": 100},
        {"date": "2025-01-06", "close": 100.9, "volume": 120},
        {"date": "2025-01-07", "close": 101.1, "volume": 130},
    ]
    session = FakeSession(payload=TruncatedPayload(rows, declared=5))

    with pytest.raises(IngestionIncomplete, match="never accounted for"):
        make_adapter(session).fetch("COMI", date(2025, 1, 1), date(2025, 1, 31))


def test_the_failing_run_writes_nothing_to_the_store() -> None:
    """Failing loudly is only half of it. A partial series must not be seeded
    and then reported as failed -- the store would hold data no log explains.
    """
    from core.ingestion import IngestionIncomplete
    from core.store import BitemporalStore

    rows = [{"date": "2025-01-05", "close": 100.6, "volume": 100}]
    session = FakeSession(payload=TruncatedPayload(rows, declared=4))
    store = BitemporalStore()

    with pytest.raises(IngestionIncomplete):
        make_adapter(session).run(store, "COMI", date(2025, 1, 1), date(2025, 1, 31))

    assert store.bars_asof(EntityRef(ticker="COMI", venue="EGX"), asof=date(2025, 12, 31)) == []
    assert store.experiment_runs() == []


def test_the_completeness_accounting_balances_on_a_normal_pull() -> None:
    session = FakeSession(
        payload=[
            {"date": "2025-01-05", "close": 100.6, "volume": 100},
            {"date": "2025-01-06", "volume": 120},  # rejected: no close
        ]
    )

    report = make_adapter(session).fetch("COMI", date(2025, 1, 1), date(2025, 1, 31))

    assert report.completeness["rows_received"] == 2
    assert report.completeness["rows_accepted"] == 1
    assert report.completeness["rows_rejected"] == 1
    assert report.completeness["complete"] is True
    assert report.completeness["rejections_by_rule"] == {"missing_required_field": 1}


def test_the_warning_bearing_row_is_a_note_not_a_rejection() -> None:
    """The original bug, expressed in the accounting: the row is accepted and
    the warning is a note. If it were ever counted as a rejection again, the
    numbers would balance while the session was still lost."""
    session = FakeSession(
        payload=[
            {"date": "2025-01-05", "close": 100.6, "volume": 100},
            {
                "date": "2025-01-06",
                "close": 100.9,
                "volume": 120,
                "warning": "Data is limited by one year as you have free subscription",
            },
        ]
    )

    report = make_adapter(session).fetch("COMI", date(2025, 1, 1), date(2025, 1, 31))

    assert report.completeness["rows_accepted"] == 2
    assert report.completeness["rows_rejected"] == 0
    notes = report.completeness["notes"]
    assert isinstance(notes, list) and len(notes) == 1
    assert "was used" in notes[0]


def test_completeness_counts_are_not_capped_by_the_sample_limit() -> None:
    """The second half of the original defect: `rows_missing_fields` was the
    length of a list capped at 10, so an eleventh bad row went missing from
    the accounting as well as from the store."""
    bad = [{"date": f"2025-02-{i:02d}", "volume": 1} for i in range(1, 26)]
    session = FakeSession(payload=bad)

    report = make_adapter(session).fetch("COMI", date(2025, 2, 1), date(2025, 2, 28))

    assert report.completeness["rows_received"] == 25
    assert report.completeness["rows_rejected"] == 25
    assert report.rows_missing_fields == 25, (
        "the COUNT is every malformed row; only the retained sample is capped"
    )
    assert len(report.dropped_rows) == 10, "the retained sample is still capped"
    assert report.completeness["complete"] is True


def test_rejection_content_in_the_report_is_redacted() -> None:
    """Row content reaches the immutable experiment log."""
    session = FakeSession(payload=[{"date": "2025-01-05", "note_url": f"?api_token={KEY}"}])

    report = make_adapter(session).fetch("COMI", date(2025, 1, 1), date(2025, 1, 31))

    assert KEY not in str(report.completeness)


# ---- split calendar ---------------------------------------------------


def test_the_split_calendar_parses_ratios_and_targets_the_splits_endpoint() -> None:
    session = FakeSession([{"date": "2021-05-25", "split": "10.000000/1.000000"},
                           {"date": "2019-03-01", "split": "5.000000/4.000000"},
                           {"date": "2020-01-01", "split": "garbage"}])

    splits = make_adapter(session).fetch_splits("COMI")

    assert splits == [(date(2019, 3, 1), 1.25), (date(2021, 5, 25), 10.0)]
    assert session.last_url == "https://eodhd.com/api/splits/COMI.EGX"


def test_a_split_calendar_failure_never_carries_the_key() -> None:
    session = FakeSession(error=RuntimeError(f"boom https://x?api_token={KEY}"))

    with pytest.raises(EodhdError) as caught:
        make_adapter(session).fetch_splits("COMI")

    assert KEY not in str(caught.value) and caught.value.__context__ is None


def test_a_404_is_marked_not_found_and_other_failures_are_not() -> None:
    class Missing(FakeSession):
        def get(self, url: str, params: dict[str, str] | None = None, *,
                timeout: float | tuple[float | None, float | None] | None = None) -> FakeResponse:
            r = FakeResponse([], RuntimeError(f"404 Client Error api_token={KEY}"))
            r.status_code = 404
            return r

    with pytest.raises(EodhdError) as excinfo:
        make_adapter(Missing()).fetch_splits("AIHC")
    assert excinfo.value.not_found and KEY not in str(excinfo.value)
    with pytest.raises(EodhdError) as other:
        make_adapter(FakeSession(error=RuntimeError("timeout"))).fetch_splits("COMI")
    assert not other.value.not_found
