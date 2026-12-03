"""C5 validation: replay the forward journal day by day over past sessions.

    .venv/bin/python tools/omie_cards_forward_replay.py [--from 2026-09-15]

Writes a SEPARATE journal under ``egx_data/research/forward_replay/`` (labelled replay; it is
never the forward journal and never evaluated). Each night is run with every input cut at
that session, as the live job would have seen it. Then it checks:

1. look-ahead: the signals recorded night by night are exactly those a single run on all
   the data finds; and every mark, recomputed with all the data, has the same values;
2. timing: every mark was written only when the session after its horizon was held, every
   entry is the session after its signal;
3. idempotence: running the last night again writes nothing.
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from datetime import date, datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from omie_cards_forward import ROOT, annotate_marks, load_inputs, run  # noqa: E402
from trader.card_journal import CardJournal, marks  # noqa: E402


#: One night in a fresh process, like the live job; a night that takes longer is stopped.
NIGHT_LIMIT_SECONDS = 180


def one_night(journal_path: str, start: str, night: str) -> int:
    run(CardJournal(Path(journal_path)), load_inputs(), start=date.fromisoformat(start),
        until=date.fromisoformat(night))
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Replay the forward journal over past sessions.")
    parser.add_argument("--from", dest="start", default="2026-09-15")
    parser.add_argument("--night", help=argparse.SUPPRESS)
    parser.add_argument("--journal", help=argparse.SUPPRESS)
    args = parser.parse_args(argv)
    if args.night:
        return one_night(args.journal, args.start, args.night)
    try:
        os.nice(10)
    except OSError:
        pass
    start = date.fromisoformat(args.start)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S")
    folder = ROOT / "research" / "forward_replay"
    folder.mkdir(parents=True, exist_ok=True)
    journal = CardJournal(folder / f"REPLAY_{stamp}.jsonl")
    inputs = load_inputs()

    full = run(CardJournal(folder / f"REPLAY_{stamp}_fullcheck.jsonl"), inputs, start=start, dry_run=True)
    sessions = [d for d in full["market_days"] if d >= start]
    written_on: dict[int, date] = {}
    problems: list[str] = []
    for night in sessions:
        before = len(journal.lines())
        try:
            done = subprocess.run(
                [sys.executable, __file__, "--from", args.start, "--night", night.isoformat(),
                 "--journal", str(journal.path)],
                capture_output=True, text=True, timeout=NIGHT_LIMIT_SECONDS)
        except subprocess.TimeoutExpired:
            problems.append(f"night {night} took more than {NIGHT_LIMIT_SECONDS} s: stopped")
            break
        if done.returncode != 0:
            problems.append(f"night {night} failed: {done.stderr.strip().splitlines()[-1:]}")
            break
        for line in journal.lines()[before:]:
            written_on[int(line["seq"])] = night  # type: ignore[call-overload]
    lines = journal.lines()

    replay_signals = {(x["type"], x["isin"], x["session"]) for x in lines if x["event"] == "signal"}
    full_signals = {(x["type"], x["isin"], x["session"].isoformat()) for x in full["found"]}
    if replay_signals != full_signals:
        problems.append(f"signals differ: replay-only {sorted(replay_signals - full_signals)[:3]}, "
                        f"full-only {sorted(full_signals - replay_signals)[:3]}")
    late = [x for x in lines if x["event"] == "signal" and not x["on_time"]]
    if late:
        problems.append(f"{len(late)} signals written late in a night-by-night replay")

    market = full["market_days"]
    position = {d: i for i, d in enumerate(market)}
    by_seq = {int(x["seq"]): x for x in lines}  # type: ignore[call-overload]
    for x in lines:
        seq = int(x["seq"])  # type: ignore[call-overload]
        if x["event"] == "entry":
            signal = by_seq[int(x["signal_seq"])]  # type: ignore[call-overload]
            if position[date.fromisoformat(str(x["session"]))] != position[date.fromisoformat(str(signal["session"]))] + 1:
                problems.append(f"entry {seq} is not the session after its signal")
        if x["event"] == "mark":
            horizon_day = date.fromisoformat(str(x["session"]))
            if position[written_on[seq]] < position[horizon_day] + 1:
                problems.append(f"mark {seq} written before the session after its horizon was held")

    entries_now = [{**e, "session": date.fromisoformat(str(e["session"])), "marked": [],
                    "signal_session": date.fromisoformat(str(e["signal_session"]))}
                   for e in journal.open_entries()]
    entries_done = [{**x, "entry_seq": int(x["seq"]), "session": date.fromisoformat(str(x["session"])),  # type: ignore[call-overload]
                     "marked": [], "signal_session": date.fromisoformat(str(by_seq[int(x["signal_seq"])]["session"]))}  # type: ignore[call-overload]
                    for x in lines if x["event"] == "entry"]
    seen = {e["entry_seq"] for e in entries_now}
    again = marks(entries_now + [e for e in entries_done if e["entry_seq"] not in seen],
                  full["prices"], market, full["pool_at"], inputs["tbill"], full["index_series"],  # type: ignore[arg-type]
                  known_prints=inputs.get("known_prints", {}))  # type: ignore[arg-type]
    annotate_marks(again, entries_now + entries_done, inputs)
    recomputed = {(m["entry_seq"], m["horizon"]): m for m in again}
    checked = 0
    for x in lines:
        if x["event"] != "mark":
            continue
        other = recomputed.get((x["entry_seq"], x["horizon"]))
        if other is None:
            problems.append(f"mark {x['seq']} could not be recomputed with all the data")
            continue
        for name in ("close", "gross", "net", "rise_hit", "fall_hit", "pool_ew", "usual_rise", "tbill", "egx30",
                     "egx30_tr", "net_egp"):
            a, b = x.get(name), other.get(name)
            differs = (a is None) != (b is None) or (not isinstance(a, float) and a != b)
            if isinstance(a, float) and isinstance(b, (int, float)):
                differs = differs or abs(a - float(b)) > 1e-12
            if differs:
                problems.append(f"mark {x['seq']} {name}: night value {a} vs all-data value {b}")
                break
        checked += 1

    before = len(journal.lines())
    subprocess.run([sys.executable, __file__, "--from", args.start, "--night", sessions[-1].isoformat(),
                    "--journal", str(journal.path)], capture_output=True, timeout=NIGHT_LIMIT_SECONDS)
    if len(journal.lines()) != before:
        problems.append("running the last night again wrote events")

    counts = {e: sum(1 for x in lines if x["event"] == e) for e in ("signal", "entry", "mark")}
    print(f"replay {sessions[0]} to {sessions[-1]}: {len(sessions)} nights; {counts}; "
          f"marks re-checked with all data: {checked}; chain problems: {journal.verify() or 'none'}")
    for e in ("signal", "entry", "mark"):
        sample = next((x for x in lines if x["event"] == e), None)
        if sample:
            print(f"sample {e}: " + json.dumps(sample, sort_keys=True)[:600])
    print("RESULT: " + ("PASS" if not problems else "FAIL"))
    for p in problems[:20]:
        print("  - " + p)
    print(f"replay journal (not the forward journal): {journal.path}")
    return 0 if not problems else 1


if __name__ == "__main__":
    sys.exit(main())
