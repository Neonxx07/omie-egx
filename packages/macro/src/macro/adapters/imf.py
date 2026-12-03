"""IMF SDMX adapter: Egypt's official monthly macro series.

Verified 2026-10-09 (``docs/relationship-map/02_DATA_SOURCE_CATALOGUE.md``):
``api.imf.org/external/sdmx/2.1/`` answers without a key and covers Egypt for
CPI (all items and the twelve COICOP groups), exchange rates, reserves and
interest rates. It is the route to **official** CBE-sourced figures: the CBE's
own site rejects automated requests ("Request Rejected"), and under ADR 0046's
principle a block is not worked around.

**``knowledge_date`` is imputed, and says so.** The store's rule is that
``knowledge_date`` is the publication date, never the fetch date (ADR 0018).
The IMF's current dataflows do not stamp each value with its publication, so
each series carries a ``publication_lag_days`` and the knowledge date is
``period end + lag``. The lags are measured, not guessed: on 2026-10-09 the
latest CPI was August 2026 (~40 days), reserves July 2026 (~70), interest
rates **August 2025** (~400). A test that reads this series "as of" a past
date therefore sees roughly what was public then. Two limits remain, stated
rather than hidden: a revised value is seen as if first published that way,
and the lag is a typical one, not the actual date of each release. The IMF's
dated *vintage* dataflows (``CPI_2026_MAY_VINTAGE`` …) can close both later.

Standard library only for the fetch and the XML; no SDMX client dependency
(doc 03: three query shapes do not justify one).
"""

from __future__ import annotations

import calendar
import ssl
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from typing import Callable

from core.domain import MacroObservation
from core.ingestion import CompletenessLedger
from core.runlog import run_macro_ingestion
from core.store import BitemporalStore

__all__ = [
    "EGYPT_SERIES",
    "IMF_DATA_URL",
    "ImfSeries",
    "fetch_series",
    "ingest",
    "parse_period",
    "parse_sdmx",
]

IMF_DATA_URL = "https://api.imf.org/external/sdmx/2.1/data"
SOURCE = "IMF"
MODEL_ID = "macro.imf"
USER_AGENT = "OMIE-research/0.1 (Egyptian market research)"

Fetch = Callable[[str], str]


@dataclass(frozen=True)
class ImfSeries:
    """One IMF series, mapped to an OMIE series id."""

    series_id: str
    dataflow: str
    key: str
    unit: str
    publication_lag_days: int
    description: str


#: Keys verified against live responses on 2026-10-09. Dimension orders:
#: CPI = COUNTRY.INDEX_TYPE.COICOP.TRANSFORMATION.FREQ;
#: ER = COUNTRY.INDICATOR.TRANSFORMATION.FREQ; IL = COUNTRY.INDICATOR.UNIT.FREQ;
#: MFS_IR = COUNTRY.INDICATOR.FREQ.
EGYPT_SERIES: tuple[ImfSeries, ...] = (
    ImfSeries("EGY_CPI_ALL_IX", "CPI", "EGY.CPI._T.IX.M", "index",
              45, "Egypt CPI, all items, index"),
    ImfSeries("EGY_CPI_FOOD_IX", "CPI", "EGY.CPI.CP01.IX.M", "index",
              45, "Egypt CPI, food and non-alcoholic beverages (COICOP 01), index"),
    ImfSeries("EGY_FX_EOP", "ER", "EGY.XDC_USD.EOP_RT.M", "egp_per_usd",
              30, "EGP per USD, end of period (official)"),
    ImfSeries("EGY_FX_AVG", "ER", "EGY.XDC_USD.PA_RT.M", "egp_per_usd",
              30, "EGP per USD, period average (official)"),
    ImfSeries("EGY_RESERVES_TOTAL_USD", "IL", "EGY.TRGNV_REVS.USD.M", "usd",
              75, "Egypt total reserves incl. gold at national valuation, USD"),
    ImfSeries("EGY_RESERVES_FX_USD", "IL", "EGY.RXF11FX_REVS.USD.M", "usd",
              75, "Egypt foreign-currency reserves, USD"),
    ImfSeries("EGY_RESERVES_GOLD_USD", "IL", "EGY.RGOLDNV_REVS.USD.M", "usd",
              75, "Egypt gold reserves, national valuation, USD"),
    ImfSeries("EGY_TBILL_YIELD", "MFS_IR", "EGY.GSTBILY_RT_PT_A_PT.M", "percent",
              400, "Egypt treasury-bill yield"),
    ImfSeries("EGY_DISCOUNT_RATE", "MFS_IR", "EGY.DISR_RT_PT_A_PT.M", "percent",
              400, "CBE discount rate"),
    ImfSeries("EGY_DEPOSIT_RATE", "MFS_IR", "EGY.MFS135_RT_PT_A_PT.M", "percent",
              400, "Egypt deposit rate"),
    ImfSeries("EGY_LENDING_RATE", "MFS_IR", "EGY.MFS162_RT_PT_A_PT.M", "percent",
              400, "Egypt lending rate"),
)


def _constant(observations: list[MacroObservation]) -> Callable[[], list[MacroObservation]]:
    """A fetch that returns already-parsed observations to the logged chokepoint."""
    return lambda: observations


def _ssl_context() -> ssl.SSLContext:
    """Certificate verification **on**, against Mozilla's root bundle.

    Measured 2026-10-09: the interpreter's default store
    (``/etc/ssl/cert.pem`` on macOS) lacks the root that ``api.imf.org``
    chains to, so every request failed ``CERTIFICATE_VERIFY_FAILED`` while
    ``curl`` succeeded. The remedy is a complete bundle, never disabling
    verification.
    """
    import certifi

    return ssl.create_default_context(cafile=certifi.where())


def _http_fetch(url: str) -> str:  # pragma: no cover - network
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(request, timeout=90, context=_ssl_context()) as response:
        body: bytes = response.read()
        return body.decode("utf-8")


def parse_period(text: str) -> date:
    """``2026-M05`` → 2026-05-31; ``2026-Q1`` → 2026-03-31; ``2026`` → 2026-12-31."""
    if "-M" in text:
        year, month = int(text[:4]), int(text.split("-M")[1])
    elif "-Q" in text:
        year, month = int(text[:4]), int(text.split("-Q")[1]) * 3
    elif len(text) == 4 and text.isdigit():
        year, month = int(text), 12
    else:
        raise ValueError(f"unrecognised IMF period {text!r}")
    return date(year, month, calendar.monthrange(year, month)[1])


def parse_sdmx(body: str) -> list[tuple[str, str]]:
    """``[(TIME_PERIOD, OBS_VALUE)]`` from a structure-specific SDMX message.

    Exactly one series is expected for a fully specified key; more than one
    means the key matched several series and their observations would be
    silently interleaved, so that raises.
    """
    root = ET.fromstring(body)
    series = [el for el in root.iter() if el.tag.endswith("Series")]
    if len(series) > 1:
        raise ValueError(f"key matched {len(series)} series; expected exactly one")
    if not series:
        return []
    return [
        (obs.attrib.get("TIME_PERIOD", ""), obs.attrib.get("OBS_VALUE", ""))
        for obs in series[0]
        if obs.tag.endswith("Obs")
    ]


def fetch_series(spec: ImfSeries, *, start: str = "1990-01",
                 fetch: Fetch = _http_fetch) -> tuple[list[MacroObservation], dict[str, object]]:
    """One series → observations with imputed knowledge dates, plus completeness."""
    url = f"{IMF_DATA_URL}/{spec.dataflow}/{spec.key}?startPeriod={start}"
    rows = parse_sdmx(fetch(url))
    ledger = CompletenessLedger(source=f"IMF:{spec.dataflow}:{spec.key}")
    ledger.receive(len(rows))
    out: list[MacroObservation] = []
    for period, raw in rows:
        try:
            effective = parse_period(period)
            value = float(raw)
        except ValueError:
            ledger.reject("unparseable", f"{period}={raw!r}", {"period": period, "value": raw})
            continue
        if value != value:  # NaN
            ledger.reject("missing_value", f"{period} is NaN", {"period": period})
            continue
        out.append(MacroObservation(
            series_id=spec.series_id,
            source=SOURCE,
            effective_date=effective,
            knowledge_date=datetime.combine(
                effective + timedelta(days=spec.publication_lag_days), time(23, 59)),
            value=value,
            unit=spec.unit,
        ))
        ledger.accept()
    ledger.verify()
    out.sort(key=lambda o: o.effective_date)
    return out, ledger.summary()


def ingest(store: BitemporalStore, specs: tuple[ImfSeries, ...] = EGYPT_SERIES, *,
           fetch: Fetch = _http_fetch, pause: float = 2.0) -> list[dict[str, object]]:
    """Fetch and store each series through the logged macro chokepoint."""
    import time as _time

    reports: list[dict[str, object]] = []
    for i, spec in enumerate(specs):
        if i:
            _time.sleep(pause)
        try:
            observations, completeness = fetch_series(spec, fetch=fetch)
        except (urllib.error.URLError, TimeoutError, ValueError, ET.ParseError) as error:
            reports.append({"series_id": spec.series_id, "status": "failed",
                            "detail": f"{type(error).__name__}: {str(error)[:160]}"})
            continue
        run = run_macro_ingestion(
            store, model_id=MODEL_ID,
            parameters={"series_id": spec.series_id, "dataflow": spec.dataflow, "key": spec.key,
                        "publication_lag_days": spec.publication_lag_days,
                        "knowledge_date": "imputed: period end + publication lag"},
            fetch=_constant(observations),
        )
        reports.append({
            "series_id": spec.series_id, "status": "ok", "observations": len(observations),
            "first": str(observations[0].effective_date) if observations else None,
            "last": str(observations[-1].effective_date) if observations else None,
            "run_id": run.run_id, "completeness": completeness,
        })
    return reports
