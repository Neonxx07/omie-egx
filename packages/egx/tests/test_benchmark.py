"""Benchmark ingestion and its external validation anchors.

The benchmark is the series every abnormal return is measured against, so an
error in it biases every result in the same direction at once. These tests
exist to make sure the validation cannot report a reassuring answer it did
not earn.

The anchor levels used here are SYNTHETIC — not market data. They mirror the
shape of the operator's private anchor file (published EGX 30 year-end closes
for two years where the level roughly doubles, as read for ADR 0033 on
2026-08-27), with round numbers in place of the real levels, which the
repository does not carry.
"""

import json
from datetime import date, timedelta
from pathlib import Path

import pytest

from core.domain import Bar
from core.types import Currency, EntityRef
from egxdata.adapters.eodhd import (
    BENCHMARK_FREE_TIER_SESSIONS,
    BENCHMARK_TICKER,
    EGX_SUFFIX,
    INDX_SUFFIX,
)
from egxdata.benchmark import (
    ANCHORS_ENV_VAR,
    AnchorConfigError,
    AnchorSet,
    ValidationStatus,
    load_anchors,
    validate_benchmark,
)

EGX30 = EntityRef(ticker=BENCHMARK_TICKER, venue="EGX")
EGX_WEEKDAYS = frozenset({6, 0, 1, 2, 3})

#: SYNTHETIC — not market data; mirrors the private anchor file's schema
#: (two year-end levels, the later roughly double the earlier).
SYNTHETIC_ANCHORS: dict[int, float] = {2016: 12_000.00, 2023: 24_000.00}


def write_anchor_file(path: Path, closes: dict[int, float]) -> Path:
    path.write_text(
        json.dumps(
            {
                "source": "SYNTHETIC test fixture - not market data",
                "year_end_closes": {str(year): level for year, level in closes.items()},
            }
        ),
        encoding="utf-8",
    )
    return path


def sessions(start: date, end: date) -> list[date]:
    days: list[date] = []
    day = start
    while day <= end:
        if day.weekday() in EGX_WEEKDAYS:
            days.append(day)
        day += timedelta(days=1)
    return days


def level_bars(days: list[date], levels: list[float]) -> list[Bar]:
    return [
        Bar(
            entity=EGX30, effective_date=day, knowledge_date=day,
            open=level, high=level, low=level, close=level,
            volume=1_000_000, currency=Currency.EGP,
            halt_flag=False, limit_hit=False, source="EODHD",
        )
        for day, level in zip(days, levels)
    ]


# ---- the anchors themselves -------------------------------------------


def test_the_anchors_are_local_data_not_fetched(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """An anchor fetched from the vendor being audited is not an anchor. The
    levels are read from the operator's private local file, as data."""
    monkeypatch.setenv(ANCHORS_ENV_VAR, str(write_anchor_file(tmp_path / "a.json", SYNTHETIC_ANCHORS)))

    anchors = load_anchors()

    assert dict(anchors.closes) == SYNTHETIC_ANCHORS
    assert anchors.configured is True
    assert "SYNTHETIC" in anchors.origin


def test_the_two_anchors_are_far_enough_apart_to_catch_a_scale_error() -> None:
    """A single anchor can be matched by coincidence or by a series that is
    right in one year and wrong everywhere else. These roughly double, so a
    series that matches the first cannot also match the second."""
    ratio = SYNTHETIC_ANCHORS[2023] / SYNTHETIC_ANCHORS[2016]
    assert ratio > 1.9

    days = sessions(date(2016, 1, 1), date(2024, 1, 31))
    # Right in 2016, then flat: matches the early anchor, misses the later.
    result = validate_benchmark(
        "EGX30.INDX", level_bars(days, [SYNTHETIC_ANCHORS[2016]] * len(days)),
        anchors=SYNTHETIC_ANCHORS,
    )
    statuses = {c.year: c.status for c in result.checks}
    assert statuses == {2016: ValidationStatus.PASSED, 2023: ValidationStatus.FAILED}
    assert result.is_validated is False


# ---- anchors not configured: explicit, never a pass --------------------


def test_with_no_anchor_file_the_anchors_are_not_configured(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The repository ships no index levels. Without the private file the
    state is "not configured" -- named, not an empty pass."""
    monkeypatch.delenv(ANCHORS_ENV_VAR, raising=False)
    monkeypatch.chdir(tmp_path)

    anchors = load_anchors()

    assert anchors.configured is False
    assert anchors.status == "not_configured"
    assert ANCHORS_ENV_VAR in anchors.origin


def test_an_unconfigured_validation_is_not_validated(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The default call path (the one the EODHD adapter uses) with no anchors
    configured must say so and must not read as validated, whatever the data."""
    monkeypatch.delenv(ANCHORS_ENV_VAR, raising=False)
    monkeypatch.chdir(tmp_path)
    days = sessions(date(2016, 1, 1), date(2017, 6, 30))

    result = validate_benchmark("EGX30.INDX", level_bars(days, [10_000.0] * len(days)))

    assert result.checks == []
    assert result.anchor_status == "not_configured"
    assert result.is_validated is False
    assert result.summary()["anchor_status"] == "not_configured"
    assert result.summary()["is_validated"] is False


def test_the_default_call_uses_the_configured_anchor_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """``validate_benchmark(symbol, bars)`` with no anchors argument picks up
    the operator's file, so callers need no change to be validated."""
    monkeypatch.setenv(ANCHORS_ENV_VAR, str(write_anchor_file(tmp_path / "a.json", SYNTHETIC_ANCHORS)))
    days = sessions(date(2016, 1, 1), date(2017, 6, 30))
    year_end = max(day for day in days if day.year == 2016)
    levels = [SYNTHETIC_ANCHORS[2016] if day == year_end else 10_000.0 for day in days]

    result = validate_benchmark("EGX30.INDX", level_bars(days, levels))

    assert result.anchor_status == "configured"
    assert next(c for c in result.checks if c.year == 2016).status is ValidationStatus.PASSED


def test_an_explicitly_configured_but_missing_file_is_an_error(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Pointing at a file means the check was meant to run. A typo must fail
    loudly, not quietly fall back to "not configured"."""
    monkeypatch.setenv(ANCHORS_ENV_VAR, str(tmp_path / "missing.json"))

    with pytest.raises(AnchorConfigError, match="does not exist"):
        load_anchors()


@pytest.mark.parametrize(
    "content",
    [
        "not json",
        json.dumps({"year_end_closes": {}}),
        json.dumps({"year_end_closes": {"2016": "abc"}}),
        json.dumps({"year_end_closes": {"2016": -1.0}}),
        json.dumps([1, 2, 3]),
    ],
)
def test_a_malformed_anchor_file_is_an_error(tmp_path: Path, content: str) -> None:
    path = tmp_path / "anchors.json"
    path.write_text(content, encoding="utf-8")

    with pytest.raises(AnchorConfigError):
        load_anchors(environ={ANCHORS_ENV_VAR: str(path)})


def test_the_default_path_is_read_when_present(tmp_path: Path) -> None:
    path = write_anchor_file(tmp_path / "egx30_year_end_anchors.json", SYNTHETIC_ANCHORS)

    anchors = load_anchors(environ={}, default_path=path)

    assert anchors.configured is True
    assert dict(anchors.closes) == SYNTHETIC_ANCHORS


# ---- the free-tier window: pending, not passed ------------------------


def test_our_actual_window_leaves_both_anchors_pending() -> None:
    """The measured free-tier window is 2025-08-24 to 2026-08-20, which
    contains neither anchor year. The check must say so."""
    days = sessions(date(2025, 8, 24), date(2026, 8, 20))
    bars = level_bars(days, [35_000.0 + i for i in range(len(days))])

    result = validate_benchmark("EGX30.INDX", bars, anchors=SYNTHETIC_ANCHORS)

    assert [c.status for c in result.checks] == [ValidationStatus.PENDING] * 2
    assert len(result.pending) == 2
    assert result.failed == []


def test_an_all_pending_validation_is_not_reported_as_validated() -> None:
    """The distinction the whole module exists for. "Nothing was checked and
    nothing failed" must not read as "validated"."""
    days = sessions(date(2025, 8, 24), date(2026, 8, 20))
    result = validate_benchmark(
        "EGX30.INDX", level_bars(days, [35_000.0] * len(days)), anchors=SYNTHETIC_ANCHORS
    )

    assert result.pending
    assert result.is_validated is False, (
        "an unrun check reported as a pass launders an assumption into an assurance"
    )


def test_the_ingested_window_is_short_of_the_estimation_minimum() -> None:
    """The symbol is resolved; the history is not. 243 < 250."""
    assert BENCHMARK_FREE_TIER_SESSIONS == 243
    assert BENCHMARK_FREE_TIER_SESSIONS < 250


# ---- the check starts running by itself if history extends ------------


def test_a_matching_anchor_passes_once_the_history_reaches_it() -> None:
    """The requirement that this needs no code change later: extend the data
    over an anchor year and the comparison runs on its own."""
    days = sessions(date(2016, 1, 1), date(2017, 6, 30))
    levels = [10_000.0] * len(days)
    year_end = max(day for day in days if day.year == 2016)
    levels = [
        SYNTHETIC_ANCHORS[2016] if day == year_end else level
        for day, level in zip(days, levels)
    ]

    result = validate_benchmark("EGX30.INDX", level_bars(days, levels), anchors=SYNTHETIC_ANCHORS)
    check_2016 = next(c for c in result.checks if c.year == 2016)

    assert check_2016.status is ValidationStatus.PASSED
    assert check_2016.observed_date == year_end
    assert result.is_validated is True


def test_a_mismatching_anchor_fails_rather_than_being_tolerated() -> None:
    """The check has to be capable of failing, or it is decoration. A series
    off by 10% at the anchor is not the EGX 30."""
    days = sessions(date(2016, 1, 1), date(2017, 6, 30))
    year_end = max(day for day in days if day.year == 2016)
    levels = [
        SYNTHETIC_ANCHORS[2016] * 1.10 if day == year_end else 10_000.0
        for day in days
    ]

    result = validate_benchmark("EGX30.INDX", level_bars(days, levels), anchors=SYNTHETIC_ANCHORS)
    check_2016 = next(c for c in result.checks if c.year == 2016)

    assert check_2016.status is ValidationStatus.FAILED
    assert check_2016.relative_error is not None
    assert check_2016.relative_error == pytest.approx(0.10, abs=0.001)
    assert result.is_validated is False


def test_the_wrong_egx_index_would_be_caught() -> None:
    """The failure mode that motivates an external anchor: ingesting EGX 70
    or EGX 100 under the belief that it is EGX 30. Their levels differ far
    more than the tolerance."""
    days = sessions(date(2016, 1, 1), date(2017, 6, 30))
    year_end = max(day for day in days if day.year == 2016)
    # A plausible but different index level for the same date.
    levels = [1_150.0 if day == year_end else 1_100.0 for day in days]

    result = validate_benchmark("EGX30.INDX", level_bars(days, levels), anchors=SYNTHETIC_ANCHORS)

    assert next(c for c in result.checks if c.year == 2016).status is ValidationStatus.FAILED


def test_a_year_present_but_incomplete_is_pending_not_failed() -> None:
    """Data stopping mid-year is the data being short, not the index being
    wrong. Reporting FAILED here would cry wolf on every partial pull."""
    days = sessions(date(2016, 1, 1), date(2016, 6, 30))
    result = validate_benchmark(
        "EGX30.INDX", level_bars(days, [10_000.0] * len(days)), anchors=SYNTHETIC_ANCHORS
    )

    check_2016 = next(c for c in result.checks if c.year == 2016)
    assert check_2016.status is ValidationStatus.PENDING
    assert "inside 2016" in check_2016.note


def test_an_empty_series_is_pending_on_every_anchor() -> None:
    result = validate_benchmark("EGX30.INDX", [], anchors=AnchorSet(closes=SYNTHETIC_ANCHORS))

    assert result.anchor_status == "configured"
    assert len(result.pending) == len(SYNTHETIC_ANCHORS)
    assert result.is_validated is False
    assert result.sessions_ingested == 0


# ---- the symbol itself -------------------------------------------------


def test_the_index_lives_on_a_different_exchange_suffix_than_the_equities() -> None:
    """The finding that unblocked the benchmark: EODHD files indices under a
    virtual exchange. Pinned so nobody 'tidies' the suffix back to EGX."""
    assert INDX_SUFFIX == "INDX"
    assert INDX_SUFFIX != EGX_SUFFIX
    assert f"{BENCHMARK_TICKER}.{INDX_SUFFIX}" == "EGX30.INDX"
