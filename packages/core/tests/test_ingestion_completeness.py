"""The ingestion completeness invariant (ADR 0034).

The bug this generalises was not a parser bug in kind. A silently dropped row
is indistinguishable from a row that never existed: reconciliation cannot see
it, because reconciliation compares what two sources were *asked for*; the
calendar check cannot, because a missing session looks like a holiday. The
only place the information still exists is inside the adapter at parse time,
so that is where the invariant lives, and it raises rather than warning.
"""

import pytest

from core.credentials import Secret
from core.ingestion import (
    MAX_RETAINED_SAMPLES,
    CompletenessLedger,
    IngestionIncomplete,
)


def test_a_fully_accounted_run_verifies() -> None:
    ledger = CompletenessLedger(source="TEST")
    ledger.receive(3)
    ledger.accept()
    ledger.accept()
    ledger.reject("bad_row", "row 3 was malformed", {"x": 1})

    ledger.verify()

    assert ledger.unaccounted == 0
    assert ledger.summary()["complete"] is True


def test_a_silently_dropped_row_raises_rather_than_shrinking_the_result() -> None:
    """The core assertion. Three rows received, two accounted for: the run
    must fail, not return two rows and report success."""
    ledger = CompletenessLedger(source="TEST")
    ledger.receive(3)
    ledger.accept()
    ledger.accept()

    with pytest.raises(IngestionIncomplete, match="never accounted for"):
        ledger.verify()


def test_the_failure_names_the_counts_and_the_rules() -> None:
    """A failure that says only "mismatch" reproduces the problem it exists
    to solve. It has to be diagnosable from the message alone."""
    ledger = CompletenessLedger(source="COMI.EGX")
    ledger.receive(10)
    ledger.accept()
    ledger.reject("unparseable_date", "row 2", {"date": "nope"})

    with pytest.raises(IngestionIncomplete) as excinfo:
        ledger.verify()

    message = str(excinfo.value)
    assert "COMI.EGX" in message
    assert "received=10" in message
    assert "accepted=1" in message
    assert "rejected=1" in message
    assert "unparseable_date" in message


def test_over_accounting_also_fails() -> None:
    """More records than rows means a row was counted twice or a record was
    fabricated. As much a defect as losing one, and easy to omit."""
    ledger = CompletenessLedger(source="TEST")
    ledger.receive(1)
    ledger.accept()
    ledger.accept()

    with pytest.raises(IngestionIncomplete, match="more record"):
        ledger.verify()


# ---- rejections carry the rule and the content ------------------------


def test_every_rejection_records_the_rule_and_the_row_content() -> None:
    """"3 rows dropped" is not a diagnosis. It is the shape of the thing that
    hid the original bug."""
    ledger = CompletenessLedger(source="TEST")
    ledger.receive(1)
    ledger.reject("missing_required_field", "no close", {"date": "2026-01-01", "volume": 5})

    ledger.verify()
    rejection = ledger.rejections[0]

    assert rejection.rule == "missing_required_field"
    assert rejection.detail == "no close"
    assert "2026-01-01" in rejection.content
    assert "volume" in rejection.content


def test_rejection_content_is_redacted() -> None:
    """Row content reaches the immutable experiment log, so a credential that
    appeared in a payload would be permanent and unremovable."""
    secret = Secret("super-secret-token")
    ledger = CompletenessLedger(source="TEST", secret=secret)
    ledger.receive(1)
    ledger.reject("bad", "boom", {"url": "https://x/api?api_token=super-secret-token"})

    assert "super-secret-token" not in ledger.rejections[0].content
    assert "super-secret-token" not in str(ledger.summary())


def test_rules_are_counted_even_when_content_retention_is_capped() -> None:
    """The cap that caused the second half of the original bug: EODHD's
    dropped-row list was capped at 10 and the *count* was the length of that
    list, so an eleventh malformed row vanished from the accounting too.

    Content retention may be capped; counting must not be.
    """
    ledger = CompletenessLedger(source="TEST")
    total = MAX_RETAINED_SAMPLES + 25
    ledger.receive(total)
    for i in range(total):
        ledger.reject("bad_row", f"row {i}", {"i": i})

    ledger.verify()

    assert ledger.rejected == total
    assert ledger.counts_by_rule() == {"bad_row": total}
    retained = [r for r in ledger.rejections if "not retained" not in r.content]
    assert len(retained) == MAX_RETAINED_SAMPLES


def test_notes_are_not_rejections() -> None:
    """A vendor message on a row whose data was still used must not be
    counted as a drop -- that conflation is exactly the EODHD bug."""
    ledger = CompletenessLedger(source="TEST")
    ledger.receive(1)
    ledger.note("free-tier warning (row carried prices and was used)")
    ledger.accept()

    ledger.verify()

    assert ledger.rejected == 0
    assert ledger.summary()["notes"] == [
        "free-tier warning (row carried prices and was used)"
    ]


def test_receive_is_taken_from_the_payload_not_accumulated() -> None:
    """Documenting the design in a test: `receive` takes a count, so it
    cannot be placed inside the loop that skips rows. A per-iteration counter
    would skip incrementing on exactly the rows that go missing, and the
    tally would agree with itself while being wrong."""
    ledger = CompletenessLedger(source="TEST")
    ledger.receive(5)

    assert ledger.received == 5
    assert ledger.unaccounted == 5, "nothing parsed yet, so everything is outstanding"
