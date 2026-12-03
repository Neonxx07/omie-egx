"""World Bank Commodity Price Data ("Pink Sheet"), monthly, 1960 to date.

Verified 2026-10-09: one Excel file, ``Monthly Prices`` sheet, commodity names
in row 5, units in row 6, then one row per month (``1960M01`` …) with ``…``
where nothing was published. Updated early each month — the 2026-10-02
release ended at 2026M09.

It is the free, official route to **monthly** gold, silver, platinum, Brent,
WTI, natural gas (US, Europe), LNG (Japan), wheat, maize, sugar, urea and
copper (``docs/relationship-map/02_DATA_SOURCE_CATALOGUE.md``). Daily series
for the same goods come from EIA or Yahoo, under their own conditions.

**No spreadsheet library.** An ``.xlsx`` file is a zip of XML; reading one
sheet's values needs ``zipfile`` and ``xml.etree`` and nothing else, so this
adds no dependency to the licence gate or the install.

**``knowledge_date`` is imputed** as month end + ``PUBLICATION_LAG_DAYS``
(the file appears in the first days of the following month). The World Bank
does not publish vintages, so revisions are invisible; the Pink Sheet's
monthly averages are rarely revised.
"""

from __future__ import annotations

import io
import re
import urllib.request
import xml.etree.ElementTree as ET
import zipfile
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from typing import Callable

from core.domain import MacroObservation
from core.ingestion import CompletenessLedger
from core.runlog import run_macro_ingestion
from core.store import BitemporalStore
from macro.adapters.imf import parse_period

__all__ = [
    "PINK_SHEET_URL",
    "PUBLICATION_LAG_DAYS",
    "SERIES",
    "WbSeries",
    "fetch",
    "ingest",
    "read_sheet",
]

#: The address changes with each release; this is the 2026-10-02 one. Found on
#: https://www.worldbank.org/en/research/commodity-markets
PINK_SHEET_URL = (
    "https://thedocs.worldbank.org/en/doc/74e8be41ceb20fa0da750cda2f6b9e4e-0050012026/"
    "related/CMO-Historical-Data-Monthly.xlsx"
)
SOURCE = "WORLD_BANK_PINK_SHEET"
MODEL_ID = "macro.worldbank"
SHEET = "Monthly Prices"
PUBLICATION_LAG_DAYS = 10
USER_AGENT = "OMIE-research/0.1 (Egyptian market research)"

_M = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
_R = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"


@dataclass(frozen=True)
class WbSeries:
    series_id: str
    column_name: str   # the header text in row 5, exactly as published
    description: str


SERIES: tuple[WbSeries, ...] = (
    WbSeries("WB_BRENT_USD_BBL", "Crude oil, Brent", "Brent crude, USD/bbl"),
    WbSeries("WB_WTI_USD_BBL", "Crude oil, WTI", "WTI crude, USD/bbl"),
    WbSeries("WB_NATGAS_US_USD_MMBTU", "Natural gas, US", "Natural gas, US, USD/mmbtu"),
    WbSeries("WB_NATGAS_EUROPE_USD_MMBTU", "Natural gas, Europe", "Natural gas, Europe, USD/mmbtu"),
    WbSeries("WB_LNG_JAPAN_USD_MMBTU", "Liquefied natural gas, Japan", "LNG, Japan, USD/mmbtu"),
    WbSeries("WB_WHEAT_US_HRW_USD_MT", "Wheat, US HRW", "Wheat, US hard red winter, USD/mt"),
    WbSeries("WB_WHEAT_US_SRW_USD_MT", "Wheat, US SRW", "Wheat, US soft red winter, USD/mt"),
    WbSeries("WB_MAIZE_USD_MT", "Maize", "Maize, USD/mt"),
    WbSeries("WB_SUGAR_WORLD_USD_KG", "Sugar, world", "Sugar, world, USD/kg"),
    WbSeries("WB_UREA_USD_MT", "Urea", "Urea, USD/mt"),
    WbSeries("WB_COPPER_USD_MT", "Copper", "Copper, USD/mt"),
    WbSeries("WB_GOLD_USD_TOZ", "Gold", "Gold, USD/troy oz"),
    WbSeries("WB_SILVER_USD_TOZ", "Silver", "Silver, USD/troy oz"),
    WbSeries("WB_PLATINUM_USD_TOZ", "Platinum", "Platinum, USD/troy oz"),
)


def _constant(observations: list[MacroObservation]) -> Callable[[], list[MacroObservation]]:
    """A fetch that returns already-parsed observations to the logged chokepoint."""
    return lambda: observations


def _http_fetch(url: str) -> bytes:  # pragma: no cover - network
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(request, timeout=120) as response:
        body: bytes = response.read()
        return body


def _column(ref: str) -> str:
    match = re.match(r"[A-Z]+", ref)
    if not match:
        raise ValueError(f"bad cell reference {ref!r}")
    return match.group()


def read_sheet(xlsx: bytes, sheet_name: str) -> list[dict[str, str | None]]:
    """Every row of one sheet as ``{column_letter: text}``. Values only."""
    archive = zipfile.ZipFile(io.BytesIO(xlsx))
    workbook = ET.fromstring(archive.read("xl/workbook.xml"))
    rels = ET.fromstring(archive.read("xl/_rels/workbook.xml.rels"))
    targets = {r.get("Id"): r.get("Target") for r in rels}
    rel_id = next((s.get(f"{_R}id") for s in workbook.iter(f"{_M}sheet")
                   if s.get("name") == sheet_name), None)
    if rel_id is None:
        raise ValueError(f"sheet {sheet_name!r} not found")
    target = str(targets[rel_id]).lstrip("/")
    path = target if target.startswith("xl/") else f"xl/{target}"

    shared: list[str] = []
    if "xl/sharedStrings.xml" in archive.namelist():
        for item in ET.fromstring(archive.read("xl/sharedStrings.xml")):
            shared.append("".join(t.text or "" for t in item.iter(f"{_M}t")))

    rows: list[dict[str, str | None]] = []
    sheet = ET.fromstring(archive.read(path))
    for row in sheet.iter(f"{_M}row"):
        cells: dict[str, str | None] = {}
        for cell in row.iter(f"{_M}c"):
            kind = cell.get("t")
            v = cell.find(f"{_M}v")
            if kind == "s" and v is not None and v.text is not None:
                text: str | None = shared[int(v.text)]
            elif kind == "inlineStr":
                text = "".join(t.text or "" for t in cell.iter(f"{_M}t"))
            else:
                text = v.text if v is not None else None
            cells[_column(cell.get("r", ""))] = text
        rows.append(cells)
    return rows


def _locate(rows: list[dict[str, str | None]]) -> tuple[int, dict[str, str]]:
    """The header row index and ``{name: column}``. Located, not assumed."""
    for i, row in enumerate(rows[:20]):
        if any((v or "").strip() == "Crude oil, Brent" for v in row.values()):
            return i, {(v or "").strip(): col for col, v in row.items() if v}
    raise ValueError("header row with 'Crude oil, Brent' not found in the first 20 rows")


def fetch(xlsx: bytes, specs: tuple[WbSeries, ...] = SERIES
          ) -> dict[str, tuple[list[MacroObservation], dict[str, object]]]:
    """Parse the workbook into observations per series. Pure; no network."""
    rows = read_sheet(xlsx, SHEET)
    header_index, columns = _locate(rows)
    units_row = rows[header_index + 1]
    data_rows = [r for r in rows[header_index + 2:] if re.fullmatch(r"\d{4}M\d{2}", (r.get("A") or ""))]

    out: dict[str, tuple[list[MacroObservation], dict[str, object]]] = {}
    for spec in specs:
        column = columns.get(spec.column_name)
        if column is None:
            raise ValueError(f"column {spec.column_name!r} not in the published header")
        unit = (units_row.get(column) or "").strip("() ")
        ledger = CompletenessLedger(source=f"WB:{spec.column_name}")
        ledger.receive(len(data_rows))
        observations: list[MacroObservation] = []
        for row in data_rows:
            period = str(row["A"])
            raw = row.get(column)
            if raw is None or raw.strip() in ("…", "...", ""):
                ledger.reject("not_published", f"{period} has no value", {"period": period})
                continue
            try:
                value = float(raw)
            except ValueError:
                ledger.reject("unparseable", f"{period}={raw!r}", {"period": period})
                continue
            effective = parse_period(period.replace("M", "-M"))
            observations.append(MacroObservation(
                series_id=spec.series_id, source=SOURCE, effective_date=effective,
                knowledge_date=datetime.combine(
                    effective + timedelta(days=PUBLICATION_LAG_DAYS), time(23, 59)),
                value=value, unit=unit,
            ))
            ledger.accept()
        ledger.verify()
        out[spec.series_id] = (observations, ledger.summary())
    return out


def ingest(store: BitemporalStore, *, url: str = PINK_SHEET_URL,
           specs: tuple[WbSeries, ...] = SERIES,
           download: Callable[[str], bytes] = _http_fetch) -> list[dict[str, object]]:
    """Download once, store every series through the logged chokepoint.

    A published column that has disappeared or been renamed raises before
    anything is written, so a layout change cannot store a partial set.
    """
    parsed = fetch(download(url), specs)
    reports: list[dict[str, object]] = []
    for series_id, (observations, completeness) in parsed.items():
        run = run_macro_ingestion(
            store, model_id=MODEL_ID,
            parameters={"series_id": series_id, "url": url,
                        "knowledge_date": f"imputed: month end + {PUBLICATION_LAG_DAYS} days"},
            fetch=_constant(observations),
        )
        reports.append({
            "series_id": series_id, "observations": len(observations),
            "first": str(observations[0].effective_date) if observations else None,
            "last": str(observations[-1].effective_date) if observations else None,
            "unit": observations[0].unit if observations else None,
            "run_id": run.run_id, "completeness": completeness,
        })
    return reports
