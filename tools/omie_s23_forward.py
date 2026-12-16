"""S23 forward journal: the registered watch-only flags, recorded before their outcomes.

    .venv/bin/python tools/omie_s23_forward.py            # record new quarter-ends and due outcomes
    .venv/bin/python tools/omie_s23_forward.py --dry-run  # compute, write nothing
    .venv/bin/python tools/omie_s23_forward.py --today    # today's flags beside the fundamental rank

Flags (``trader.gaps.S23_FLAGS`` plus the top-5% gainers and "became expensive"), fixed on
2026-12-07 in ``docs/research/atlas/s23_followups_results_2026-12-07.md``. At each complete quarter-end
from 2026-12-31 the members of every flag and the whole universe are appended to
``egx_data/journal/s23_forward.jsonl`` (hash-chained, ``trader.card_journal.CardJournal``); 63 sessions
after the next session, each flag's outcome (excess over the equal-weighted market, and over the
average stock in the universe) is appended once. Never edited, never a trade. No network request.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from datetime import date
from pathlib import Path
from typing import Any

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import omie_gaps as g  # noqa: E402

from trader.card_journal import CardJournal  # noqa: E402
from trader.gaps import BECAME_EXPENSIVE, S23_FLAGS, TOP_GAINERS, s23_flags, window_return  # noqa: E402

JOURNAL = g.ROOT / "egx_data" / "journal" / "s23_forward.jsonl"
FORWARD_START = date(2026, 12, 31)
RULES = {"flags": {k: [list(x) for x in v] for k, v in S23_FLAGS.items()}, "top_gainers": TOP_GAINERS,
         "became_expensive": BECAME_EXPENSIVE, "horizon_sessions": g.H, "entry": "close of the session after",
         "benchmark": "equal-weighted market (omie_gaps.load().ew); also the universe's average stock",
         "also_reported": "excess vs EGX30 TR, EGX70 EWI, EGX100 EWI (price indices); stock drawdown; "
                          "by sector and liquidity third at formation; value third of flagged stocks",
         "cost_round_trip": g.COST,
         "verdict": "none before 4 quarters of outcomes; then the S23 avoid rule (mean and 90% interval "
                    "below the average stock) judged on forward quarters only",
         "doc": "docs/research/atlas/s23_followups_results_2026-12-07.md"}
RULES_SHA256 = hashlib.sha256(json.dumps(RULES, sort_keys=True).encode()).hexdigest()


def complete_quarter_ends(mk: g.Market) -> list[int]:
    """Grid sessions that end a quarter, once a session of the next quarter is held."""
    return [j for j in range(len(mk.grid) - 1)
            if (mk.grid[j].year, (mk.grid[j].month - 1) // 3) != (mk.grid[j + 1].year, (mk.grid[j + 1].month - 1) // 3)]


def formation(mk: g.Market, j: int, j_year_ago: int | None) -> dict[str, Any]:
    feats = g.features(mk, j)
    cuts = {f: g.terciles({i: x[f] for i, x in feats.items()}) for f in g.FEATURES}
    rs3 = {i: window_return(mk.tr[mk.isins.index(i)], j - 63, j, mk.traded[mk.isins.index(i)]) for i in feats}
    m = window_return(mk.ew, j - 63, j)
    rs3 = {i: None if v is None or m is None else v - m for i, v in rs3.items()}
    before = g._pcts({i: x["value"] for i, x in g.features(mk, j_year_ago).items()}) if j_year_ago is not None else {}
    flags = s23_flags(cuts, rs3, g._pcts({i: x["value"] for i, x in feats.items()}), before)
    flagged = {i for v in flags.values() for i in v}
    liquidity = g.terciles({i: float(np.median(mk.value[mk.isins.index(i), max(0, j - 59): j + 1])) for i in feats})
    # value third of each flagged stock: lets the record test, forward, the cheap-vs-rest split seen on 2026-12-07
    return {"event": "formation", "session": mk.grid[j].isoformat(), "rules_sha256": RULES_SHA256,
            "universe": sorted(feats), "flags": flags,
            "value_third": {i: cuts["value"][i] for i in sorted(flagged) if i in cuts["value"]},
            "liquidity_third": {i: liquidity[i] for i in sorted(feats) if i in liquidity},
            "sector": {i: mk.sectors.get(i, "") for i in sorted(feats)}, "data": mk.note}


def today_page() -> Path:
    """Today's flags beside the fundamental rank: research view, two separate facts, no combined score."""
    import glob

    import polars as pl

    mk = g.load()
    ends = complete_quarter_ends(mk)
    j = len(mk.grid) - 1
    f = formation(mk, j, ends[-4] if len(ends) >= 4 else None)
    rank_file = sorted(glob.glob(str(g.ROOT / "egx_data" / "research" / "fundamentals" / "ranking_*.parquet")))[-1]
    rk = {r["isin"]: r for r in pl.read_parquet(rank_file).iter_rows(named=True)}
    rows = sorted({i for v in f["flags"].values() for i in v},
                  key=lambda i: (rk.get(i, {}).get("rank") or 999, mk.tickers.get(i) or ""))
    third = ("dearest", "middle", "cheapest")
    out = [f"# S23 watch-only flags on {mk.grid[j]} beside the fundamental rank ({Path(rank_file).stem})", "",
           "Two separate facts per stock: the engine's rank (a research view) and the historical flags it matches.",
           "Neither is a buy or sell reason (ADR 0054); the flags are scored forward in the S23 journal.",
           "Exploratory note, 2026-12-07: in 2019-2026 the two 'quality high' flags lost only among stocks that were not",
           "in the cheapest third; the cheapest third of them did about as well as the average stock. Seen after the",
           "data, so it is recorded forward (value third below), not trusted.", "",
           "| stock | fundamental rank | value third | flags |", "|---|---|---|---|"]
    for i in rows:
        r = rk.get(i, {})
        rank = f"{r['rank']} of {sum(1 for x in rk.values() if x['status'] == 'ranked')}" if r.get("rank") else (
            "excluded" if r else "not scored")
        vt = f["value_third"].get(i)
        names = [k for k, v in f["flags"].items() if i in v]
        out.append(f"| {mk.tickers.get(i) or i} | {rank} | {third[vt] if vt is not None else 'n/a'} | {'; '.join(names)} |")
    path = g.ROOT / "egx_data" / "research" / "s23" / f"flags_today_{mk.grid[j]}.md"
    path.write_text("\n".join(out) + "\n", encoding="utf-8")
    return path


def outcome(mk: g.Market, f: dict[str, Any]) -> dict[str, Any] | None:
    j = mk.grid.index(date.fromisoformat(f["session"]))
    e0, e1 = j + 1, j + 1 + g.H
    if e1 >= len(mk.grid):
        return None
    bench = {"market": mk.ew, "egx30_tr": mk.egx30_tr, **mk.egx_ewi}
    b_ret = {k: window_return(v, e0, e1) for k, v in bench.items()}
    stock: dict[str, dict[str, float | None]] = {}
    for i in f["universe"]:
        if i not in mk.isins or b_ret["market"] is None:
            continue
        k = mk.isins.index(i)
        s = window_return(mk.tr[k], e0, e1, mk.traded[k])
        if s is None:
            continue
        path = mk.tr[k, e0: e1 + 1]
        stock[i] = {"return": s, **{f"vs_{b}": (s - r if r is not None else None) for b, r in b_ret.items()},
                    "drawdown": float((path / np.fmax.accumulate(path) - 1).min())}
    base = float(np.mean([x["vs_market"] for x in stock.values()])) if stock else None

    def summary(members: list[str]) -> dict[str, Any]:
        v = [stock[i] for i in members if i in stock]
        ex = np.array([x["vs_market"] for x in v], dtype=float)
        if not len(ex):
            return {"n": 0, "of": len(members)}
        vs_avg = float(ex.mean()) - base if base is not None else None
        out: dict[str, Any] = {"n": len(ex), "of": len(members), "mean_excess": float(ex.mean()),
                               "median_excess": float(np.median(ex)), "share_below_market": float((ex < 0).mean()),
                               "mean_vs_average_stock": vs_avg,
                               "switch_gain_after_cost": None if vs_avg is None else -vs_avg - g.COST,
                               "median_drawdown": float(np.median([x["drawdown"] for x in v]))}
        for b in bench:
            if b != "market":
                vals = [x[f"vs_{b}"] for x in v if x.get(f"vs_{b}") is not None]
                out[f"mean_vs_{b}"] = float(np.mean(vals)) if vals else None   # type: ignore[arg-type]
        return out

    per_flag = {}
    for name, members in f["flags"].items():
        row = summary(members)
        row["by_liquidity_third"] = {str(t): summary([i for i in members if f.get("liquidity_third", {}).get(i) == t])
                                     for t in range(3)}
        sectors = sorted({f.get("sector", {}).get(i, "") for i in members})
        row["by_sector"] = {sec: summary([i for i in members if f.get("sector", {}).get(i, "") == sec]) for sec in sectors}
        if name.startswith("quality high"):
            vt = f.get("value_third", {})
            row["cheapest_third"] = summary([i for i in members if vt.get(i) == 2])
            row["not_cheapest"] = summary([i for i in members if vt.get(i) in (0, 1)])
        per_flag[name] = row
    return {"event": "outcome", "formation": f["session"], "entry": mk.grid[e0].isoformat(),
            "exit": mk.grid[e1].isoformat(), "universe_scored": len(stock), "average_stock_excess": base,
            "benchmarks": b_ret, "flags": per_flag, "per_stock": stock}


def run(journal: CardJournal, mk: g.Market, *, start: date = FORWARD_START) -> list[dict[str, Any]]:
    lines = journal.lines()
    done = {str(x["session"]) for x in lines if x.get("event") == "formation"}
    scored = {str(x["formation"]) for x in lines if x.get("event") == "outcome"}
    events: list[dict[str, Any]] = []
    if not lines:
        events.append({"event": "rules", "rules": RULES, "rules_sha256": RULES_SHA256})
    ends = complete_quarter_ends(mk)
    for n, j in enumerate(ends):
        if mk.grid[j] >= start and mk.grid[j].isoformat() not in done:
            events.append(formation(mk, j, ends[n - 4] if n >= 4 else None))
    for f in [x for x in lines + events if x.get("event") == "formation"]:
        if str(f["session"]) not in scored and (o := outcome(mk, f)) is not None:
            events.append(o)
    return events


def due(lines: list[dict[str, Any]], today: date) -> bool:
    """Cheap check before loading prices: a quarter-end since the last formation, or an outcome
    whose 64 sessions (about 95 calendar days) may have passed."""
    formed = sorted(str(x["session"]) for x in lines if x.get("event") == "formation")
    scored = {str(x["formation"]) for x in lines if x.get("event") == "outcome"}
    if formed:                                  # the calendar end of the quarter after the last formation
        last = date.fromisoformat(formed[-1])
        q = (last.month - 1) // 3 + 1           # next quarter, 0-based: 1..4
        y, q = (last.year + 1, 0) if q == 4 else (last.year, q)
        next_end = date(y, 3 * q + 3, 31 if q in (0, 3) else 30)
    else:
        next_end = FORWARD_START
    return today > next_end or any(f not in scored and (today - date.fromisoformat(f)).days >= 95 for f in formed)


def update(*, dry_run: bool = False, today: date | None = None) -> list[str]:
    """Nightly: returns brief lines; writes only when there is something new."""
    if not due(CardJournal(JOURNAL).lines(), today or date.today()):
        return []
    events = run(CardJournal(JOURNAL), g.load())
    if not dry_run and events:
        JOURNAL.parent.mkdir(parents=True, exist_ok=True)
        CardJournal(JOURNAL).append(events)
    out = []
    for e in events:
        if e["event"] == "formation":
            out.append(f"  S23 flags recorded for {e['session']}: "
                       + ", ".join(f"{k} {len(v)}" for k, v in e["flags"].items()))
        elif e["event"] == "outcome":
            out.append(f"  S23 flag outcomes for {e['formation']} written (watch-only, no verdict before 4 quarters)")
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--today", action="store_true", help="write today's flags beside the fundamental rank")
    a = ap.parse_args(argv)
    if a.today:
        print(today_page())
        return 0
    lines = update(dry_run=a.dry_run)
    print("\n".join(lines) or f"nothing new (first formation {FORWARD_START}); journal {JOURNAL}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
