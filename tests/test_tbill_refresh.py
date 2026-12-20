"""T-bill refresh appends only missing 91-day auctions and never changes a held row -- SYNTHETIC CSV."""

from __future__ import annotations

import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))

from omie_tbill_refresh import held, merge, parse, refresh  # noqa: E402

SOURCE = ("# Egypt Treasury bill auctions.\n# truncated: true\n"
          '"value_date","tenor_days","rate_pct","offered_egp_m","received_egp_m","accepted_egp_m","source"\n'
          '2026-12-15,91,25.123,60000,1,1,"x"\n2026-12-15,364,24.9,1,1,1,"x"\n'
          '2026-11-10,91,24.855,1,1,1,"x"\n2026-11-03,91,25.5,1,1,1,"x"\n')


def test_parse_keeps_91_day_rows_only() -> None:
    assert parse(SOURCE) == {date(2026, 12, 15): 25.123, date(2026, 11, 10): 24.855, date(2026, 11, 3): 25.5}


def test_held_rows_win_and_disagreements_are_reported() -> None:
    new, clash = merge({date(2026, 11, 3): 25.0}, parse(SOURCE))
    assert new == {date(2026, 12, 15): 25.123, date(2026, 11, 10): 24.855}
    assert clash == ["2026-11-03: held 25.000%, source 25.500%"]


def test_refresh_appends_and_waits_a_week(tmp_path: Path, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    import omie_tbill_monthly

    monkeypatch.setattr(omie_tbill_monthly, "main", lambda: None)
    f = tmp_path / "tbill_91d.csv"
    f.write_text("auction_date,yield_pct,source\n2026-11-03,25.000,hand\n")
    line = refresh(f, fetch=lambda url: SOURCE, today=date(2026, 12, 20))
    assert "2 new" in line and "SOURCE DISAGREES" in line
    assert held(f) == {date(2026, 11, 3): 25.0, date(2026, 11, 10): 24.855, date(2026, 12, 15): 25.123}
    assert refresh(f, fetch=lambda url: 1 / 0, today=date(2026, 12, 21)) == ""   # newest is 6 days old: no request
