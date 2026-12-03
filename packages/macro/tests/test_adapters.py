"""IMF and World Bank adapters, offline. Inputs are built in the test."""

from __future__ import annotations

import io
import zipfile
from datetime import date, datetime

import pytest

from core.numeraire import EGP_PER_USD  # noqa: F401  (core importable alongside)
from core.store import BitemporalStore
from macro.adapters import imf, worldbank

# ---------------------------------------------------------------- IMF

SDMX = """<?xml version='1.0' encoding='UTF-8'?>
<message:StructureSpecificData xmlns:message="http://www.sdmx.org/resources/sdmxml/schemas/v2_1/message">
 <message:DataSet>
  <Series COUNTRY="EGY" INDEX_TYPE="CPI" COICOP_1999="_T" TYPE_OF_TRANSFORMATION="IX" FREQUENCY="M">
   <Obs TIME_PERIOD="2026-M06" OBS_VALUE="310.5"/>
   <Obs TIME_PERIOD="2026-M07" OBS_VALUE="NaN"/>
   <Obs TIME_PERIOD="2026-M08" OBS_VALUE="315.2"/>
  </Series>
 </message:DataSet>
</message:StructureSpecificData>"""

SPEC = imf.ImfSeries("EGY_CPI_ALL_IX", "CPI", "EGY.CPI._T.IX.M", "index", 45, "test")


@pytest.mark.parametrize("text,expected", [
    ("2026-M02", date(2026, 2, 28)), ("2024-M02", date(2024, 2, 29)),
    ("2026-Q1", date(2026, 3, 31)), ("2025", date(2025, 12, 31)),
])
def test_periods_map_to_their_last_day(text: str, expected: date) -> None:
    assert imf.parse_period(text) == expected


def test_an_unknown_period_format_is_refused() -> None:
    with pytest.raises(ValueError):
        imf.parse_period("2026-W12")


def test_observations_carry_an_imputed_publication_date_not_the_fetch_date() -> None:
    """ADR 0018: knowledge_date is publication. Imputed as period end + lag."""
    obs, completeness = imf.fetch_series(SPEC, fetch=lambda url: SDMX)
    assert [o.effective_date for o in obs] == [date(2026, 6, 30), date(2026, 8, 31)]
    assert obs[0].knowledge_date == datetime(2026, 8, 14, 23, 59)   # 30 Jun + 45 days
    assert completeness["rejections_by_rule"] == {"missing_value": 1}
    assert completeness["complete"] is True


def test_a_key_matching_several_series_is_refused() -> None:
    """Otherwise two series' observations would be interleaved silently."""
    doubled = SDMX.replace("</message:DataSet>", SDMX.split("<message:DataSet>")[1].split("</message:DataSet>")[0] + "</message:DataSet>")
    with pytest.raises(ValueError, match="exactly one"):
        imf.parse_sdmx(doubled)


def test_the_request_uses_the_dataflow_key_and_start() -> None:
    seen: list[str] = []
    imf.fetch_series(SPEC, start="2020-01", fetch=lambda url: (seen.append(url), SDMX)[1])
    assert seen == [f"{imf.IMF_DATA_URL}/CPI/EGY.CPI._T.IX.M?startPeriod=2020-01"]


def test_ingest_writes_the_store_and_logs_one_run_per_series() -> None:
    store = BitemporalStore()
    reports = imf.ingest(store, (SPEC,), fetch=lambda url: SDMX, pause=0)
    assert reports[0]["status"] == "ok" and reports[0]["observations"] == 2
    assert len(store.experiment_runs()) == 1


def test_a_value_is_invisible_before_its_imputed_publication() -> None:
    store = BitemporalStore()
    imf.ingest(store, (SPEC,), fetch=lambda url: SDMX, pause=0)
    early = store.macro_observations_asof("EGY_CPI_ALL_IX", asof=datetime(2026, 8, 1))
    late = store.macro_observations_asof("EGY_CPI_ALL_IX", asof=datetime(2026, 8, 15))
    assert early == [] and len(late) == 1


def test_a_failing_series_is_reported_not_raised() -> None:
    def broken(url: str) -> str:
        raise TimeoutError("slow")
    reports = imf.ingest(BitemporalStore(), (SPEC,), fetch=broken, pause=0)
    assert reports[0]["status"] == "failed" and "TimeoutError" in str(reports[0]["detail"])


def test_every_egypt_series_has_a_fully_specified_key() -> None:
    dims = {"CPI": 5, "ER": 4, "IL": 4, "MFS_IR": 3}
    for spec in imf.EGYPT_SERIES:
        assert len(spec.key.split(".")) == dims[spec.dataflow], spec.series_id
        assert "" not in spec.key.split("."), f"{spec.series_id} has a wildcard"


# ---------------------------------------------------------------- World Bank

def _xlsx(rows: list[list[str | None]]) -> bytes:
    """A minimal workbook with one 'Monthly Prices' sheet, inline strings."""
    def col(i: int) -> str:
        return "ABCDEFGHIJ"[i]
    cells = []
    for r, row in enumerate(rows, start=1):
        cs = "".join(
            f'<c r="{col(i)}{r}" t="inlineStr"><is><t>{v}</t></is></c>'
            for i, v in enumerate(row) if v is not None)
        cells.append(f'<row r="{r}">{cs}</row>')
    sheet = ('<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
             f'<sheetData>{"".join(cells)}</sheetData></worksheet>')
    workbook = ('<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
                'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
                '<sheets><sheet name="Monthly Prices" sheetId="1" r:id="rId1"/></sheets></workbook>')
    rels = ('<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Target="worksheets/sheet1.xml" '
            'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet"/>'
            '</Relationships>')
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as z:
        z.writestr("xl/workbook.xml", workbook)
        z.writestr("xl/_rels/workbook.xml.rels", rels)
        z.writestr("xl/worksheets/sheet1.xml", sheet)
    return buffer.getvalue()


PINK = _xlsx([
    ["World Bank Commodity Price Data (The Pink Sheet)"],
    [None, "Crude oil, Brent", "Gold"],
    [None, "($/bbl)", "($/troy oz)"],
    ["2026M08", "90.9", "…"],
    ["2026M09", "116.8", "4319.0"],
])
SPECS = (worldbank.WbSeries("WB_BRENT_USD_BBL", "Crude oil, Brent", "Brent"),
         worldbank.WbSeries("WB_GOLD_USD_TOZ", "Gold", "Gold"))


def test_the_header_is_located_not_assumed_and_units_are_read() -> None:
    parsed = worldbank.fetch(PINK, SPECS)
    brent, _ = parsed["WB_BRENT_USD_BBL"]
    assert [(o.effective_date, o.value) for o in brent] == [
        (date(2026, 8, 31), 90.9), (date(2026, 9, 30), 116.8)]
    assert brent[0].unit == "$/bbl"


def test_an_unpublished_month_is_counted_not_zero() -> None:
    gold, completeness = worldbank.fetch(PINK, SPECS)["WB_GOLD_USD_TOZ"]
    assert [o.value for o in gold] == [4319.0]
    assert completeness["rejections_by_rule"] == {"not_published": 1}


def test_knowledge_date_is_month_end_plus_publication_lag() -> None:
    brent, _ = worldbank.fetch(PINK, SPECS)["WB_BRENT_USD_BBL"]
    assert brent[-1].knowledge_date == datetime(2026, 10, 10, 23, 59)


def test_a_renamed_column_fails_loudly() -> None:
    with pytest.raises(ValueError, match="not in the published header"):
        worldbank.fetch(PINK, (worldbank.WbSeries("X", "Crude oil, Dubai", "x"),))


def test_a_workbook_without_the_sheet_is_refused() -> None:
    with pytest.raises(ValueError, match="not found"):
        worldbank.read_sheet(PINK, "Annual Prices")


def test_ingest_logs_one_run_per_series() -> None:
    store = BitemporalStore()
    reports = worldbank.ingest(store, specs=SPECS, download=lambda url: PINK)
    assert [r["series_id"] for r in reports] == ["WB_BRENT_USD_BBL", "WB_GOLD_USD_TOZ"]
    assert len(store.experiment_runs()) == 2


def test_a_changed_layout_stores_nothing() -> None:
    """The full series list asks for columns this workbook lacks: it must
    raise before writing, not store the subset it could find."""
    store = BitemporalStore()
    with pytest.raises(ValueError, match="not in the published header"):
        worldbank.ingest(store, download=lambda url: PINK)
    assert store.experiment_runs() == []
