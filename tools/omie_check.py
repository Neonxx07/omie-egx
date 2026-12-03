"""Check a trade before placing it at the broker — OMIE never places it.

    .venv/bin/python tools/omie_check.py buy RAYA                 # OMIE sizes it and sets the stop
    .venv/bin/python tools/omie_check.py buy KRDI --shares 1500 --stop 0.30
    .venv/bin/python tools/omie_check.py sell BTFH                # the whole holding

Reads only data already on this laptop (no EGX request): the latest close,
the private holdings file, the regime and today's scan. Prints PASS or BLOCK
with each check (``trader.check``) and exits 0 on PASS, 1 on BLOCK or when the
trade cannot be checked.
"""

from __future__ import annotations

import argparse
from pathlib import Path

from trader.check import check_trade
from trader.data import _market_watch, _tiers, load_market
from trader.eye import build_brief
from trader.holdings import _resolve
from trader.signals import Direction

ROOT = Path("egx_data")
MARK = {"ok": "  ok ", "warn": " warn", "block": "BLOCK"}


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("side", choices=["buy", "sell"])
    parser.add_argument("ticker")
    parser.add_argument("--shares", type=int)
    parser.add_argument("--price", type=float, help="default: the latest EGX close held")
    parser.add_argument("--stop", type=float)
    parser.add_argument("--target", type=float)
    parser.add_argument("--same-day", action="store_true", help="a same-day round trip (T+0)")
    args = parser.parse_args()
    ticker = args.ticker.upper().removesuffix(".CA")

    brief = build_brief(ROOT)
    if brief.portfolio is None:
        raise SystemExit("no holdings file: egx_data/reference/holdings.json")
    isin = _resolve(ROOT).get(ticker)
    series = next((s for s in load_market(ROOT) if s.isin == isin), None)
    price = args.price
    if price is None and isin:
        live = _market_watch(ROOT).get(isin, {})
        price = live[max(live)][0] if live else None
    if price is None:
        raise SystemExit(f"no EGX close held for {ticker}; give --price")

    result = check_trade(ticker, Direction.BUY if args.side == "buy" else Direction.SELL, price, brief.portfolio,
                         shares=args.shares, stop=args.stop, target=args.target, series=series,
                         regime=brief.regime, signals=brief.signals, tier=_tiers(ROOT)[0].get(ticker),
                         yardstick_annual=brief.settings.risk_free_annual, same_day=args.same_day)
    print(f"{result.verdict}: {args.side.upper()} {result.shares:,} {ticker} at {price:,.3f}")
    for c in result.checks:
        print(f"  [{MARK[c.level]}] {c.name}: {c.detail}")
    print("OMIE places no orders. Facts and your rules, not a recommendation.")
    raise SystemExit(0 if result.verdict == "PASS" else 1)


if __name__ == "__main__":
    main()
