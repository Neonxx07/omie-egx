"""The EGX intelligence agent's tools (``trader.intel`` over OMIE's data). Read-only; no request.

    .venv/bin/python tools/omie_intel.py movers [--day D] [--n 10]   # the day's biggest moves, each explained
    .venv/bin/python tools/omie_intel.py explain TICKER [--day D]    # why one stock moved
    .venv/bin/python tools/omie_intel.py precursors                  # what came before large moves (exploratory)
    .venv/bin/python tools/omie_intel.py opportunities [--n 10]      # the value screen's best, with risks and catalysts
    .venv/bin/python tools/omie_intel.py eval                        # how well the explanations hold up

Every figure printed is computed here from OMIE's own data, with its source.
Disclosures are evidence that something happened, not proof of why a price
moved. No ESTHMR input.
"""

from __future__ import annotations

import argparse
import csv
import sys
import time
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import polars as pl

sys.path.insert(0, str(Path(__file__).resolve().parent))

from omie_paper import _disclosures  # noqa: E402
from omie_value import quarantine_dates  # noqa: E402

from trader.data import _market_watch, load_market  # noqa: E402
from trader.eye import _index_series  # noqa: E402
from trader.filed_earnings import filed_earnings, pe_check  # noqa: E402
from trader.intel import Explanation, explain, movers, precursors, themes  # noqa: E402
from trader.value import value_screen  # noqa: E402

ROOT = Path("egx_data")
MIN_VALUE = 1_000_000.0          # EGP traded on the day: smaller moves are noise, not news


def vendor_actions(root: Path) -> dict[str, dict[date, str]]:
    """Splits and bonus issues from OMIE's vendor action tables (Yahoo, EODHD): independent of EGX's filings."""
    out: dict[str, dict[date, str]] = {}
    for name in ("corporate_actions", "eodhd_actions"):
        path = root / "silver" / "corporate_actions" / f"{name}.parquet"
        if not path.exists():
            continue
        frame = pl.read_parquet(path).filter((pl.col("kind") == "split_or_bonus") & pl.col("ex_date").is_not_null())
        for r in frame.iter_rows(named=True):
            out.setdefault(r["isin"], {})[r["ex_date"]] = f"split or bonus x{r['factor']} ({r['source'][:20]})"
    return out


class Data:
    """Everything the explanations read, loaded once."""

    def __init__(self, root: Path = ROOT) -> None:
        self.panel = _market_watch(root)
        info = pl.read_parquet(root / "silver" / "stock_info_history" / "stock_info_history.parquet")
        latest = info.sort("trade_date").group_by("isin").last()
        self.tickers = {r["isin"]: str(r["reuters"] or r["isin"]).replace(".CA", "") for r in latest.iter_rows(named=True)}
        self.sectors = {r["isin"]: str(r["sector"]) for r in latest.iter_rows(named=True) if r["sector"]}
        self.shares: dict[str, dict[date, float]] = {}
        for r in info.filter(pl.col("listed_shares").is_not_null()).iter_rows(named=True):
            self.shares.setdefault(r["isin"], {})[r["trade_date"]] = float(r["listed_shares"])
        days, close, _ = _index_series(root)
        self.egx30 = dict(zip(days, (float(x) for x in close)))
        self.news = _disclosures(root) + self._esthmr_filings(root)
        q = root / "gold" / "corporate_action_quarantine" / "quarantine.parquet"
        self.quarantine: dict[str, set[date]] = {}
        if q.exists():
            for isin, session in pl.read_parquet(q).select(["isin", "session"]).iter_rows():
                self.quarantine.setdefault(isin, set()).add(session)
        self.actions = vendor_actions(root)
        self.market = {s.isin: s for s in load_market(root)}
        self.by_ticker = {t: i for i, t in self.tickers.items()}

    def _esthmr_filings(self, root: Path) -> list[dict[str, str]]:
        """EGX filings found through ESTHMR (``news.mcp_intel``): each keeps its EGX link and is cited as an
        EGX filing found via ESTHMR. Only a filing's date is known, so it is placed at the start of that day
        and counts as before the close: an explanation resting on it says so."""
        from news.mcp_intel import IntelStore

        by_ticker = {t: i for i, t in self.tickers.items()}
        out = []
        for e in IntelStore(root).events().values():
            if e["source"] != "EGX filing" or not e.get("url") or not e.get("published"):
                continue
            for t in e["tickers"]:
                if t in by_ticker:
                    out.append({"isin": by_ticker[t], "published": f"{str(e['published'])[:10]}T00:00:00+02:00",
                                "title": f"{e['title']} [EGX filing via ESTHMR, date only]"})
        return out

    def sessions(self) -> list[date]:
        return sorted({d for s in self.panel.values() for d in s})

    def explain(self, isin: str, day: date) -> Explanation:
        s = self.market.get(isin)
        return explain(isin, day, self.panel, tickers=self.tickers, sectors=self.sectors, market=self.egx30,
                       disclosures=self.news, quarantined=self.quarantine, listed_shares=self.shares,
                       actions=self.actions,
                       history=list(zip(s.dates, (float(x) for x in s.close))) if s else ())


def render(e: Explanation) -> list[str]:
    vol = f", volume {e.volume_ratio:.1f}x its recent median" if e.volume_ratio else ""
    out = [f"{e.ticker} {e.ret:+.2%} on {e.day}{vol}: **{e.kind}**, strongest evidence: {e.strongest}"]
    for x in e.evidence:
        when = f" [{x.when}]" if x.when else ""
        out.append(f"   {x.tier:10s} {x.text}{when} ({x.source})")
    h = e.history
    if h:
        after = (f"; 20 sessions later, median {h['after_median']:+.1%}, up {h['after_up']:.0%} of {h['after_n']}"
                 if h["after_n"] else "")
        out.append(f"   history    {h['similar']} moves this size or larger since {h['since']} "
                   f"(~{h['per_year']:.1f} a year){after}. A description of the past, not a forecast.")
    return out


def top_moves(d: Data, day: date, n: int) -> list[tuple[str, float]]:
    """The ``n`` biggest moves into ``day`` among stocks that traded at least ``MIN_VALUE``."""
    value = {i: s[day][0] * s[day][1] for i, s in d.panel.items() if day in s}
    return [(i, r) for i, r in movers(d.panel, day, n=4 * n) if value.get(i, 0) >= MIN_VALUE][:n]


def cmd_movers(d: Data, day: date | None, n: int) -> None:
    day = day or d.sessions()[-1]
    top = top_moves(d, day, n)
    print(f"Biggest moves on {day} (traded at least EGP {MIN_VALUE / 1e6:.0f}m), each explained by fixed rules:\n")
    explained = [d.explain(isin, day) for isin, _ in top]
    for phrase, tickers in themes(explained):
        print(f"THEME: \"{phrase}\" in the disclosures of {', '.join(tickers)} before they moved "
              "(a shared event across companies; evidence, not proof)\n")
    for e in explained:
        print("\n".join(render(e)) + "\n")


def cmd_explain(d: Data, ticker: str, day: date | None) -> None:
    isin = d.by_ticker.get(ticker.upper().removesuffix(".CA"))
    if isin is None:
        sys.exit(f"{ticker}: not in EGX stock-info")
    sessions = sorted(d.panel.get(isin, {}))
    print("\n".join(render(d.explain(isin, day or sessions[-1]))))


def cmd_precursors(d: Data) -> None:
    hist = [(s.isin, s.dates, [float(x) for x in s.close], [float(x) for x in s.volume])
            for s in d.market.values() if len(s.dates) > 250]
    print(f"What came before one-session moves beyond 3 standard deviations, {len(hist)} stocks with long "
          "histories. EXPLORATORY: a lift is a hypothesis for a pre-registered test, never a signal.\n")
    for p in precursors(hist):
        lift = f"{p.lift:.2f}x" if p.lift else "n/a"
        print(f"  {p.feature}: {p.with_feature} of {p.moves} large moves ({p.with_feature / max(p.moves, 1):.1%}) vs "
              f"{p.base_rate:.1%} of all sessions → lift {lift}")


def opportunities(d: Data, root: Path, n: int) -> list[dict[str, Any]]:
    from trader.forecast import forecast, load_or_freeze

    cal = load_or_freeze(root / "research" / "forecast_calibration.json",
                         [(s.dates, s.close, s.quarantined) for s in d.market.values()]).get(20)
    ann = pl.read_parquet(root / "silver" / "statement_announcements" / "statement_announcements.parquet")
    filed = filed_earnings(root)
    out = []
    for rank, r in enumerate(value_screen(root, quarantined_since=quarantine_dates(root)), 1):
        if r.flags:
            continue
        s = d.market.get(r.isin)
        f = forecast(s.dates, s.close, s.quarantined, cal) if s is not None and cal is not None else None
        last = (ann.filter((pl.col("isin") == r.isin) & pl.col("net_profit").is_not_null())
                .with_columns((pl.col("scope") == "consolidated").fill_null(False).alias("_group"))
                .sort(["period_end", "_group", "announced_at"]).tail(1))   # latest period, group figure first
        recent = [x for x in d.news if x["isin"] == r.isin and x["published"][:10] >= str(date.today() - timedelta(30))]
        ttm_pe, pe_warn = pe_check(r.market_cap, r.pe, filed.get(r.isin))
        out.append({"rank": rank, "row": r, "forecast": f, "results": last.to_dicts()[0] if last.height else None,
                    "recent": recent, "ttm_pe": ttm_pe, "pe_warn": pe_warn, "filed": filed.get(r.isin)})
        if len(out) == n:
            break
    return out


def cmd_opportunities(d: Data, n: int) -> None:
    print(f"The value screen's best unflagged stocks (ranked by earnings yield, the factor that held in Egypt "
          f"1997–2025), with what can be measured about each. Facts, not recommendations.\n")
    for o in opportunities(d, ROOT, n):
        r, f, res = o["row"], o["forecast"], o["results"]
        sector = f" vs sector median {r.sector_median_pe:.1f}" if r.sector_median_pe else ""
        print(f"{o['rank']}. {r.ticker} ({r.sector}): P/E {r.pe:.1f}{sector}, earnings yield {r.earnings_yield:.1%}, "
              f"dividend yield {r.dividend_yield or 0:.1f}%, trades ~EGP {r.median_value_traded / 1e6:,.1f}m/day")
        if o["ttm_pe"] is not None:
            print(f"   P/E on filed twelve-month earnings: {o['ttm_pe']:.1f} ({o['filed'].basis})")
        if o["pe_warn"]:
            print(f"   RISK: {o['pe_warn']}")
        if res:
            before = res["comparative_net_profit"]
            change = f", {res['net_profit'] / before - 1:+.0%} vs a year earlier" if before and before > 0 else ""
            print(f"   latest results: {res['period_start']}..{res['period_end']} net profit "
                  f"{res['net_profit']:,.0f}{change} (EGX, {str(res['announced_at'])[:10]})")
            if before and before > 0 and res["net_profit"] > 3 * before:
                print("   RISK: profit more than 3x a year earlier; a one-off gain would make the P/E misleading "
                      "(the agent checks the filing before any call)")
        if f is not None:
            print(f"   20-session 80% range {f.lower:.2f}–{f.upper:.2f} from {f.close:.2f}; chance of a 10%+ fall "
                  f"{f.fall_probability:.0%} (base {f.fall_base:.0%}); invalidated below {f.lower:.2f}")
        else:
            print("   no long price history: no range or downside estimate")
        for x in o["recent"][:3]:
            print(f"   disclosure {x['published'][:10]}: {x['title'][:110]}")
    print("\nThesis, catalysts and invalidation are the agent's to write from these facts; every buy or avoid is "
          "recorded in the journal first (tools/omie_advise.py call).")


def cmd_eval(d: Data) -> None:
    """Correctness on labelled corporate actions; evidence coverage and latency on every session's movers."""
    from warehouse.layout import Warehouse

    w = Warehouse(root=ROOT)
    found: dict[str, list[int]] = {}
    timing: list[float] = []
    rows = list(csv.DictReader((ROOT / "reference" / "documented_corporate_actions.csv").open(encoding="utf-8")))
    for row in rows:
        path = w.bronze_egx_prices(row["isin"])
        if not path.exists():
            continue
        b = pl.read_parquet(path).sort("trade_date")
        raw = {r["trade_date"]: (float(r["close"]), float(r["volume"] or 0)) for r in b.iter_rows(named=True)}
        ex = date.fromisoformat(row["ex_date"])
        day = min((x for x in raw if x >= ex), default=None)
        if day is None:
            continue
        independent = explain(row["isin"], day, {row["isin"]: raw}, tickers=d.tickers, sectors={}, market=d.egx30,
                              actions=d.actions)
        with_quarantine = explain(row["isin"], day, {row["isin"]: raw}, tickers=d.tickers, sectors={},
                                  market=d.egx30, actions=d.actions, quarantined=d.quarantine)
        tally = found.setdefault(row["kind"], [0, 0, 0])
        tally[0] += 1
        tally[1] += independent.kind == "mechanical"
        tally[2] += with_quarantine.kind == "mechanical"
    print("1. Corporate actions documented from EGX filings (the answer key), on EGX's raw prices — "
          "called mechanical:")
    for kind, (n, ind, q) in sorted(found.items()):
        print(f"   {kind}: {ind} of {n} from independent rules (vendor split tables, EGX's 20% daily limit); "
              f"{q} of {n} adding OMIE's quarantine (partly built from the same filings, so not independent)")
    print("   Caveat: few cases, all large; a small bonus issue (under ~20%) is caught only by the vendor tables "
          "or a listed-shares change.\n")
    tiers: dict[str, int] = {}
    kinds: dict[str, int] = {}
    news_from = min((x["published"][:10] for x in d.news), default="-")
    explained = 0
    for day in d.sessions()[1:]:
        value = {i: s[day][0] * s[day][1] for i, s in d.panel.items() if day in s}
        for isin, _ in [(i, r) for i, r in movers(d.panel, day, n=40) if value.get(i, 0) >= MIN_VALUE][:10]:
            start = time.perf_counter()
            e = d.explain(isin, day)
            timing.append(time.perf_counter() - start)
            explained += 1
            if str(day) >= news_from:
                tiers[e.strongest] = tiers.get(e.strongest, 0) + 1
            kinds[e.kind] = kinds.get(e.kind, 0) + 1
    n_news = sum(tiers.values())
    print(f"2. The 10 biggest liquid moves of each of {len(d.sessions()) - 1} sessions ({explained} moves):")
    print("   kind: " + ", ".join(f"{k} {v} ({v / explained:.0%})" for k, v in sorted(kinds.items(), key=lambda x: -x[1])))
    print(f"   strongest evidence, sessions since disclosures were first captured ({news_from}), {n_news} moves: "
          + ", ".join(f"{k} {v} ({v / n_news:.0%})" for k, v in sorted(tiers.items(), key=lambda x: -x[1])))
    print(f"3. Latency: median {sorted(timing)[len(timing) // 2] * 1000:.1f} ms per explanation, deterministic; "
          "no model call, no cost.")


def main() -> None:
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="cmd", required=True)
    m = sub.add_parser("movers")
    m.add_argument("--day", type=date.fromisoformat)
    m.add_argument("--n", type=int, default=10)
    e = sub.add_parser("explain")
    e.add_argument("ticker")
    e.add_argument("--day", type=date.fromisoformat)
    sub.add_parser("precursors")
    o = sub.add_parser("opportunities")
    o.add_argument("--n", type=int, default=10)
    sub.add_parser("eval")
    args = parser.parse_args()
    d = Data()
    if args.cmd == "movers":
        cmd_movers(d, args.day, args.n)
    elif args.cmd == "explain":
        cmd_explain(d, args.ticker, args.day)
    elif args.cmd == "precursors":
        cmd_precursors(d)
    elif args.cmd == "opportunities":
        cmd_opportunities(d, args.n)
    else:
        cmd_eval(d)


if __name__ == "__main__":
    main()
