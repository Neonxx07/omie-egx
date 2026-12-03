from datetime import date, datetime
from pathlib import Path

from core.store import BitemporalStore
from gold.adapters.wgc import WgcAdapter

CSV_CONTENT = """month,tonnes,report_published
2022-08,58.2,2022-10-27
2022-09,-4.1,2022-11-24
2022-10,62.0,2022-12-22
"""


def write_csv(tmp_path: Path) -> str:
    path = tmp_path / "wgc_purchases.csv"
    path.write_text(CSV_CONTENT)
    return str(path)


def test_fetch_from_csv_uses_report_published_as_knowledge_date_not_the_month(tmp_path: Path) -> None:
    """The reporting lag is the whole point: WGC publishes August's figures
    in late October, not on 2022-08-01 -- a naive knowledge_date of
    effective_date would leak the figure to any asof query in August."""
    adapter = WgcAdapter()

    observations = adapter.fetch_from_csv(write_csv(tmp_path))

    assert [o.effective_date for o in observations] == [date(2022, 8, 1), date(2022, 9, 1), date(2022, 10, 1)]
    assert [o.knowledge_date for o in observations] == [
        datetime(2022, 10, 27),
        datetime(2022, 11, 24),
        datetime(2022, 12, 22),
    ]
    assert all(o.knowledge_date.date() > o.effective_date for o in observations)


def test_fetch_from_csv_preserves_negative_values_for_net_sales(tmp_path: Path) -> None:
    adapter = WgcAdapter()

    observations = adapter.fetch_from_csv(write_csv(tmp_path))

    values = {o.effective_date: o.value for o in observations}
    assert values[date(2022, 9, 1)] == -4.1


def test_run_seeds_the_store_and_always_logs_a_run(tmp_path: Path) -> None:
    store = BitemporalStore()
    adapter = WgcAdapter()
    path = write_csv(tmp_path)

    run = adapter.run(store, path)

    written = store.macro_observations_asof(
        "WGC_CENTRAL_BANK_NET_PURCHASES_TONNES", asof=datetime(2023, 1, 1)
    )
    assert len(written) == 3

    logged = store.experiment_runs()
    assert len(logged) == 1
    assert logged[0].run_id == run.run_id
    assert logged[0].model_id == "gold.wgc_adapter"
    assert logged[0].result == {"observations_written": 3}
    assert logged[0].parameters == {"source_path": path}
