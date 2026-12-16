"""Independent audit of the D8 currency correction in the paper ledgers (read-only).

    .venv/bin/python tools/omie_paper_currency_audit.py   # prints; run from the repository root

Rebuilds every position from the raw trade events and EGX stock-info closes without ``trader.paper``'s
replay: dollar buys before the fix re-counted as EGP spent / (USD price x EGX rate on the session),
every mark revalued, cash rebuilt. Also shows the share count under the rate implied by EGX's own
market caps (a second EGX-derived rate) to size the rate uncertainty. Writes nothing.
"""
import json
from datetime import date

import polars as pl

from warehouse.currency import egp_per_usd, rate_on

ROOT = "egx_data"
fx = egp_per_usd(pl.read_parquet(f"{ROOT}/silver/index_daily/index_daily.parquet"))
si = pl.read_parquet(f"{ROOT}/silver/stock_info_history/stock_info_history.parquet")
close = {(r[0], r[1]): (r[2], r[3]) for r in si.select("isin", "trade_date", "close", "currency").iter_rows()}
mcap_fx = {(r[0], r[1]): r[2] / (r[3] * r[4]) for r in si.filter(pl.col("currency") == "US$")
           .select("isin", "trade_date", "market_cap", "listed_shares", "close").iter_rows() if r[2] and r[3] and r[4]}
out: list[str] = []


def p(*a: object) -> None:
    out.append(" ".join(str(x) for x in a))


def egp_close(isin: str, d: date) -> float | None:
    c = close.get((isin, d))
    if c is None:
        return None
    r = rate_on(fx, d)
    if c[1] == "US$":
        return None if r is None else float(c[0]) * r
    return float(c[0])


def rate(d: date) -> float:
    r = rate_on(fx, d)
    if r is None:
        raise SystemExit(f"no EGX rate on or before {d}: nothing is guessed")
    return r


for name in ("value_top10_v1", "value_top10_v1_10k", "value_filed_top10_v2"):
    L = [json.loads(x) for x in open(f"{ROOT}/paper/{name}.jsonl")]
    p(f"\n## {name}")
    cash = float(L[0]["capital"])
    raw_shares: dict[str, float] = {}       # as booked
    true_shares: dict[str, float] = {}      # recomputed: EGP spent / (USD price x rate on the trade session)
    fixed = False
    for e in L:
        ev = e["event"]
        if ev == "trade":
            d = date.fromisoformat(e["session"])
            sign = 1 if e["side"] == "buy" else -1
            cash -= sign * float(e["value"]) + float(e["cost"])
            usd = close.get((e["isin"], d), (None, ""))[1] == "US$"
            raw_shares[e["isin"]] = raw_shares.get(e["isin"], 0) + sign * float(e["shares"])
            if usd and not fixed:
                n = float(e["value"]) / (float(e["price"]) * rate(d))
                alt = float(e["value"]) / (float(e["price"]) * mcap_fx.get((e["isin"], d), float("nan")))
                p(f"* {e['ticker']} {e['side']} {d}: booked {e['shares']:.0f} at {e['price']} (USD) for EGP {e['value']:.2f}; "
                  f"rate {rate(d):.3f} -> {n:.4f} shares (market-cap rate {mcap_fx.get((e['isin'], d), float('nan')):.3f} -> {alt:.4f}, "
                  f"diff {alt / n - 1:+.2%})")
            else:
                n = float(e["shares"])
            true_shares[e["isin"]] = true_shares.get(e["isin"], 0) + sign * n
        elif ev == "dividend":
            cash += float(e["net"])
        elif ev == "currency_correction":
            ok = abs(true_shares[e["isin"]] - float(e["shares_after"])) < 1e-6
            p(f"* correction {e['ticker']}: ledger {e['shares_before']:.0f} -> {e['shares_after']:.6f}; audit {true_shares[e['isin']]:.6f} "
              f"-> {'MATCH' if ok else 'MISMATCH'}")
        elif ev == "currency_fix":
            fixed = True
        elif ev == "mark":
            d = date.fromisoformat(e["session"])
            held = {i: s for i, s in true_shares.items() if abs(s) > 1e-9}
            prices = {i: egp_close(i, d) for i in held}
            true_value = cash + sum(s * (prices[i] or float(e["positions"][i][1])) for i, s in held.items())
            missing = [i for i, v in prices.items() if v is None]
            p(f"  mark {d}: recorded {e['value']:,.2f} | audit {true_value:,.2f} | diff {e['value'] - true_value:+,.2f} "
              f"({e['value'] / true_value - 1:+.3%}) | cash recorded {e['cash']:.2f} audit {cash:.2f}"
              + (f" | no stock-info close for {missing}" if missing else ""))
    first, last = next(x for x in L if x["event"] == "mark"), [x for x in L if x["event"] == "mark"][-1]
    p(f"* capital {L[0]['capital']:,.0f}; last mark {last['session']} {last['value']:,.2f} = {last['value'] / L[0]['capital'] - 1:+.3%} since start")

print("\n".join(out))
