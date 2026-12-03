"""Monthly T-bill returns for backtests, from the same source the paper portfolio uses.

    .venv/bin/python tools/omie_tbill_monthly.py          # writes egx_data/reference/tbill_monthly.csv

The annual yield for a month is ``trader.eye._risk_free`` on that month's last day (IMF monthly
T-bill yield to August 2025, then the hand-recorded 91-day auctions); the month's return is
yield / 12. Gross of the 20% withholding tax on T-bill interest; ``return_net`` applies it
(stocks pay no capital gains tax since Law 153/2026, so net is the fair opponent).
No network.
"""

from __future__ import annotations

import calendar
import csv
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from trader.eye import _risk_free, load_owner_settings  # noqa: E402

ROOT = Path("egx_data")
OUT = ROOT / "reference" / "tbill_monthly.csv"
TAX = 0.20


def rows(first: date, last: date) -> list[tuple[str, float, float, float]]:
    rate = _risk_free(ROOT, load_owner_settings(ROOT))
    out = []
    y, m = first.year, first.month
    while (y, m) <= (last.year, last.month):
        end = date(y, m, calendar.monthrange(y, m)[1])
        annual = rate(end)
        out.append((f"{y:04d}-{m:02d}", annual, annual / 12, annual / 12 * (1 - TAX)))
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    return out


def main() -> None:
    today = date.today()
    data = rows(date(2016, 1, 1), today)
    OUT.parent.mkdir(parents=True, exist_ok=True)
    with OUT.open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["month", "annual_yield", "return", "return_net"])
        w.writerows(data)
    print(f"wrote {OUT}: {len(data)} months, {data[0][0]} to {data[-1][0]}")


if __name__ == "__main__":
    main()
