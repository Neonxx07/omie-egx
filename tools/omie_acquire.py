"""OMIE's ESTHMR acquisition (``news.mcp_intel``): what to ask today, record the answers, report.

    .venv/bin/python tools/omie_acquire.py plan                       # today's calls, most valuable first (JSON)
    .venv/bin/python tools/omie_acquire.py record TOOL 'ARGS' FILE     # log one call; keep its new events
    .venv/bin/python tools/omie_acquire.py report [--days 3]          # the most relevant events, and yields
    .venv/bin/python tools/omie_acquire.py annotate ID "text" [--evidence-supported]
    .venv/bin/python tools/omie_acquire.py claims                     # ESTHMR's crash model against the EGX 30, live

The MCP calls themselves are made by the agent (``/omie-acquire``): ESTHMR's
server is reached through Claude's connection, and its credentials are never
read by OMIE's code. ``record`` reads the response the agent saved, keeps
only events and a hash, and the agent deletes the file. No EGX request.
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from news.mcp_intel import USEFUL, IntelStore, PlannedCall, annotate, plan, rescore  # noqa: E402

ROOT = Path("egx_data")


def _focus_and_movers() -> tuple[list[str], list[str], set[str], set[str]]:
    """(focus tickers, unexplained movers, every known ticker, today's mover tickers) from OMIE's own data."""
    import omie_intel as oi

    from trader.holdings import HOLDINGS_FILE
    from trader.intel import movers
    from trader.paper import LEDGER_FILE, PaperLedger
    from trader.value import value_screen

    d = oi.Data(ROOT)
    focus: list[str] = []
    if (ROOT / HOLDINGS_FILE).exists():
        focus += [p["ticker"] for p in json.loads((ROOT / HOLDINGS_FILE).read_text())["positions"]
                  if p["kind"] == "stock"]
    forms = [e for e in PaperLedger(ROOT / LEDGER_FILE).lines() if e["event"] == "formation"]
    if forms:
        focus += [x["ticker"] for x in forms[-1]["selected"]]
    focus += [r.ticker for r in value_screen(ROOT)[:10]]
    day = d.sessions()[-1]
    value = {i: s[day][0] * s[day][1] for i, s in d.panel.items() if day in s}
    top = [i for i, _ in movers(d.panel, day, n=40) if value.get(i, 0) >= oi.MIN_VALUE][:10]
    explained = [d.explain(i, day) for i in top]
    unexplained = [e.ticker for e in explained if e.strongest == "none"]
    return (list(dict.fromkeys(focus)), unexplained, set(d.tickers.values()), {e.ticker for e in explained})


def main() -> None:
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("plan")
    p.add_argument("--max", type=int, default=None)
    r = sub.add_parser("record")
    r.add_argument("tool")
    r.add_argument("args")
    r.add_argument("file", type=Path)
    r.add_argument("--company", default=None)
    r.add_argument("--latency-ms", type=float, default=None)
    rep = sub.add_parser("report")
    rep.add_argument("--days", type=int, default=3)
    sub.add_parser("claims")
    a = sub.add_parser("annotate")
    a.add_argument("id")
    a.add_argument("text")
    a.add_argument("--evidence-supported", action="store_true")
    args = parser.parse_args()
    store = IntelStore(ROOT)

    if args.cmd == "plan":
        focus, unexplained, _, _ = _focus_and_movers()
        calls = plan(store, day=date.today(), focus=focus, unexplained=unexplained, max_calls=args.max)
        print(json.dumps([{"tool": c.tool, "args": c.args, "why": c.reason, "key": c.key, "company": c.company}
                          for c in calls], ensure_ascii=False, indent=1))
    elif args.cmd == "record":
        focus, _, known, movers = _focus_and_movers()
        response = json.loads(args.file.read_text(encoding="utf-8"))
        tool_args = json.loads(args.args)
        key = f"{args.tool}:{args.company}" if args.company else args.tool
        line = store.record(PlannedCall(args.tool, tool_args, "", 0, key, company=args.company), response,
                            known=known, focus=set(focus), movers=movers, latency_ms=args.latency_ms)
        print(json.dumps(line, ensure_ascii=False))
    elif args.cmd == "claims":
        from datetime import date as _d

        from trader.claims import score_crash_claims
        from trader.eye import _index_series

        readings = [(_d.fromisoformat(e["published"]), float(e["evidence"]["score"]), bool(e["evidence"]["warning"]))
                    for e in store.events().values() if e["kind"] == "model_reading"]
        days, close, _ = _index_series(ROOT)
        from trader.claims import base_rate

        since = next(k for k, d in enumerate(days) if d.year >= 2008)        # the research's own window
        s = score_crash_claims(readings, days, [float(x) for x in close],
                               base=base_rate([float(x) for x in close], since=since))
        print(f"ESTHMR crash-warning model, scored live by OMIE on EGX's own closes ({len(readings)} daily readings "
              f"held, latest {s.latest}):")
        print(f"  warning episodes scored: {s.episodes}, followed by an 18% fall within 60 sessions: {s.hits}"
              + (f" (precision {s.precision:.0%})" if s.precision is not None else "") + f"; still open: {s.open_episodes}")
        print(f"  quiet sessions scored: {s.quiet_sessions}, followed by a crash anyway (missed): {s.quiet_crashes}")
        print(f"  the bar: a crash follows {s.base:.1%} of all sessions since 2008 on OMIE's series; random alarms with "
              "the model's occupancy early-warn ~22% of crashes (docs/research/esthmr_audit_2026-11.md)")
        print("  In-sample claims (ESTHMR): 15 of 17 crashes warned, precision 52.9%. Its live record starts 2026-09-10; "
              "the first scorable readings fall due in December 2026.")
    elif args.cmd == "annotate":
        annotate(store, args.id, args.text,
                 confidence="evidence-supported" if args.evidence_supported else "hypothesis")
        print("annotated (interpretation, labelled; the evidence is unchanged)")
    else:
        rescore(store, focus=set(_focus_and_movers()[0]))
        events = sorted(store.events().values(), key=lambda e: -e["relevance"])
        cutoff = str(date.today().toordinal() - args.days)
        recent = [e for e in events if date.fromisoformat(e["retrieved"][:10]).toordinal() >= int(cutoff)]
        useful = [e for e in recent if e["relevance"] >= USEFUL]
        print(f"ESTHMR intelligence, retrieved in the last {args.days} days: {len(recent)} events, "
              f"{len(useful)} research-useful (relevance ≥ {USEFUL:g}). Relevance is how useful an event is for "
              "research, never a chance of a price move.\n")
        for e in useful[:40]:
            when = (e["published"] or "")[:10]
            link = f" {e['url']}" if e["url"] else ""
            print(f"[{e['relevance']:4.1f}] {when} {e['kind']:12s} {','.join(e['tickers']) or '-':10s} "
                  f"{e['title'][:110]} ({e['source']}){link}")
            for i in e.get("interpretation", []):
                print(f"        {i['confidence'].upper()}: {i['text']}")
        print("\nYield by query (useful events per call is the number to maximise):")
        for k, y in sorted(store.yields().items(), key=lambda kv: -kv[1]["useful_per_call"]):
            print(f"  {k:18s} {y['calls']:3.0f} calls, {y['new']:4.0f} new, {y['useful']:4.0f} useful, "
                  f"{y['anomaly_linked']:3.0f} tied to movers → {y['useful_per_call']:.1f} useful/call")
        n, companies = store.today(date.today())
        print(f"\nToday: {n} of OMIE's {int(150)} requests, {len(companies)} of its 20 companies "
              "(half of ESTHMR's daily allowance; the rest is the owner's).")


if __name__ == "__main__":
    main()
