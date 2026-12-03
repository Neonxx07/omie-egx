"""Fill the price history of held stocks EGX's archive has not supplied, from the
owner's own EODHD subscription — not from EGX, whose collection rules (ADR 0046)
are untouched.

    .venv/bin/python tools/omie_history.py        # fetch what is missing (one EODHD call per stock)

The free tier serves about one year of raw daily closes, enough for the
200-session trend test; `trader.data` splices them to the daily EGX captures
and cuts after any move beyond EGX's price limits. Stored privately under
``egx_data/external/eodhd_bars/<ISIN>.parquet`` (gitignored): EODHD's terms
allow private storage and analysis, never redistribution
(``docs/data-sources/eodhd.md``). The Eye runs this first, every evening, so a
newly bought stock is covered without anyone asking.
"""

from __future__ import annotations

import json
from datetime import date, timedelta
from pathlib import Path

ROOT = Path("egx_data")
LOOKBACK_DAYS = 400


def missing(root: Path = ROOT) -> dict[str, str]:
    """Held stocks (ticker → ISIN) with neither EGX history nor a vendor history file."""
    import polars as pl

    from trader.data import VENDOR_DIR
    from trader.holdings import HOLDINGS_FILE, _resolve

    path = root / HOLDINGS_FILE
    if not path.exists():
        return {}
    isins = _resolve(root)
    have = set(pl.read_parquet(root / "gold" / "adjusted_prices" / "adjusted_prices.parquet")
               .filter(pl.col("actions_checked"))["isin"].unique().to_list())
    held = [str(p["ticker"]) for p in json.loads(path.read_text(encoding="utf-8"))["positions"]
            if p["kind"] == "stock"]
    return {t: isins[t] for t in held
            if t in isins and isins[t] not in have and not (root / VENDOR_DIR / f"{isins[t]}.parquet").exists()}


def fill(root: Path = ROOT, *, allow_prompt: bool = True) -> str:
    """Fetch every missing history; returns one line for the brief's notes."""
    import polars as pl

    from core.credentials import CredentialNotFound
    from egxdata.adapters.eodhd import EodhdAdapter, EodhdError
    from trader.data import VENDOR_DIR

    todo = missing(root)
    if not todo:
        return ""
    try:
        adapter = EodhdAdapter(allow_prompt=allow_prompt)
    except CredentialNotFound:
        return (f"history still missing for {', '.join(todo)}: no EODHD key available to this run "
                "(store it in the Keychain once; see tools/omie_history.py)")
    out = root / VENDOR_DIR
    out.mkdir(parents=True, exist_ok=True)
    done, failed = [], []
    for ticker, isin in todo.items():
        try:
            report = adapter.fetch(ticker, date.today() - timedelta(days=LOOKBACK_DAYS), date.today())
        except EodhdError as exc:
            failed.append(f"{ticker} ({exc})")
            continue
        if not report.bars:
            failed.append(f"{ticker} (no bars)")
            continue
        pl.DataFrame({"trade_date": [b.effective_date for b in report.bars],
                      "close": [b.close for b in report.bars],
                      "volume": [float(b.volume) for b in report.bars]}).write_parquet(out / f"{isin}.parquet")
        (out / f"{isin}.parquet").chmod(0o600)
        done.append(f"{ticker} {len(report.bars)}")
    return ("history added from EODHD (sessions): " + ", ".join(done) if done else "") + (
        ("; " if done else "") + "history fetch failed: " + ", ".join(failed) if failed else "")


if __name__ == "__main__":
    print(fill() or "nothing missing")
