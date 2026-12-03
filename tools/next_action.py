"""Ask the router what to research next.

    uv run python tools/next_action.py [--store omie_egx.duckdb] [--json]

Reads the declared lanes in ``research.lanes``, assesses each against the
store, and prints the recommendation with the reasoning that produced it.
Every routing decision is appended to the experiment log — see ADR 0037 for
why that matters — so ``--dry-run`` exists for looking without recording.
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import date

from core.research import Unavailable
from core.store import BitemporalStore
from core.trials import TrialLedger
from research.lanes import ALL_LANES
from research.router import GateStatus, Recommendation, route

RULE = "─" * 78


def _print_lane(assessment: object, index: int) -> None:
    from research.router import LaneAssessment

    assert isinstance(assessment, LaneAssessment)
    state = "READY" if assessment.ready else "blocked"
    print(f"\n{index}. {assessment.lane.lane_id}  [{state}]")
    print(f"   {assessment.lane.question}")
    for gate in assessment.gate_results:
        mark = {"pass": "✓", "fail": "✗", "unknown": "?"}[gate.status.value]
        print(f"   {mark} {gate.gate:<28} {gate.detail}")
        print(f"     {'':<30}└ {gate.evidence}")
    blocker = assessment.next_blocker
    if blocker is not None:
        cost = f" (${blocker.cost_usd:,.0f})" if blocker.cost_usd else ""
        print(f"   → next blocker [{blocker.kind.label}{cost}]: {blocker.action}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--store", default="omie_egx.duckdb")
    parser.add_argument("--json", action="store_true", help="machine-readable output")
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="do not append this routing decision to the experiment log",
    )
    args = parser.parse_args(argv)

    store = BitemporalStore(args.store)
    outcome = route(store, ALL_LANES, asof=date.today(), log=not args.dry_run)

    if isinstance(outcome, Unavailable):
        if args.json:
            print(json.dumps({"declined": True, "reason": outcome.reason.value,
                              "explanation": outcome.explanation,
                              "blocked_by": outcome.blocked_by}, indent=2))
            return 2
        print(RULE)
        print("NO ADMISSIBLE RESEARCH LANE")
        print(RULE)
        print(outcome.explanation)
        if outcome.blocked_by:
            print(f"\nFailing gates: {outcome.blocked_by}")
        return 2

    if args.json:
        print(json.dumps(outcome.summary(), indent=2))
        return 0

    print(RULE)
    print(f"NEXT RESEARCH ACTION          as of {outcome.asof:%d %b %Y}")
    print(RULE)
    print(f"\n  {outcome.action}\n")
    print(f"Lane:      {outcome.chosen.lane.lane_id}")
    print(f"Why:       {outcome.rationale}")

    # The count a reader needs to discount anything found this way (ADR 0028).
    count = TrialLedger(store).count("research.router")
    print(
        f"\nSelection: chose between {outcome.selection_burden} admissible lane(s). "
        f"Routing decisions on record: {count.trials_for_model} "
        f"(of {count.research_trials_total} research trials in the log)."
    )
    if outcome.tied_with:
        print(f"           Tied with: {', '.join(outcome.tied_with)} — a person should choose.")

    print(f"\n{RULE}\nADMISSIBLE LANES, RANKED\n{RULE}")
    for i, assessment in enumerate(outcome.ranked, start=1):
        _print_lane(assessment, i)

    if outcome.inadmissible:
        print(f"\n{RULE}\nINADMISSIBLE — not ranked, and cannot be compensated for\n{RULE}")
        for assessment in outcome.inadmissible:
            failed = ", ".join(
                f"{g.gate}({g.status.value})" for g in assessment.failing_gates
            )
            print(f"\n  {assessment.lane.lane_id}")
            print(f"    fails: {failed}")
            for gate in assessment.failing_gates:
                if gate.status is GateStatus.UNKNOWN:
                    print(f"    note:  {gate.gate} has never been checked — that counts as a failure")
    print()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
