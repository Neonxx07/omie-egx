"""Regenerate docs/relationship-map/06_EVIDENCE_MATRIX.md from relationships.json.

The matrix is never edited by hand: edit the registry, then run

    python3 tools/render_evidence_matrix.py
"""

from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1] / "docs" / "relationship-map"
ORDER = {"verified_in_omie": 0, "refuted_in_omie": 1, "literature": 2, "unverified": 3}
CLASSES = {"M": "mechanical", "E": "economic", "S": "statistical",
           "C": "causal (identified)", "H": "hypothesis"}


def _cell(value: object) -> str:
    return str(value).replace("|", "/").replace("\n", " ")


def render(registry: dict) -> str:
    label = {n["id"]: n["label"] for n in registry["nodes"]}
    held = {n["id"]: n.get("held") for n in registry["nodes"]}
    lines = [
        "# 06 — Evidence matrix",
        "",
        f"**Generated from [`relationships.json`](relationships.json) (as of "
        f"{registry['as_of']}) by `tools/render_evidence_matrix.py`. Do not edit by hand.**",
        "",
        "Each relationship's rationale, expected direction, horizon, confounders, evidence "
        "class and validation status. `data` says whether its nodes are held today: "
        "**yes** all, **part** some, **no** none.",
        "",
        "| id | relationship | class | sign | horizon | mechanism | confounders | status | evidence / test | data |",
        "|---|---|---|---|---|---|---|---|---|---|",
    ]
    for e in sorted(registry["edges"], key=lambda e: (ORDER[e["status"]], e["id"])):
        ends = [e["from"], e["to"]] + ([e["via"]] if "via" in e else [])
        flags = [held.get(x) for x in ends]
        data = ("yes" if all(f is True for f in flags)
                else "no" if all(f in (False, None) for f in flags) else "part")
        rel = f"{label[e['from']]} → {label[e['to']]}"
        if "via" in e:
            rel += f" (via {label[e['via']]})"
        evidence = e.get("evidence") or e.get("test") or e.get("identification") or ""
        if e.get("data_gap"):
            evidence = (evidence + "; " if evidence else "") + "gap: " + e["data_gap"]
        lines.append(
            f"| {e['id']} | {_cell(rel)} | {e['class']} {CLASSES[e['class']]} | "
            f"{_cell(e.get('sign', ''))} | {_cell(e.get('horizon', ''))} | {_cell(e['mechanism'])} | "
            f"{_cell(', '.join(e.get('confounders', [])))} | **{e['status']}** | {_cell(evidence)} | {data} |"
        )
    counts: dict[str, int] = {}
    for e in registry["edges"]:
        counts[e["status"]] = counts.get(e["status"], 0) + 1
    summary = ", ".join(f"**{v}** {k}" for k, v in sorted(counts.items(), key=lambda kv: ORDER[kv[0]]))
    lines += ["", "## Summary", "", f"{len(registry['edges'])} relationships: {summary}.", "",
              "Verification order is set by `09_ROADMAP.md`, not by which arrows look most interesting."]
    return "\n".join(lines) + "\n"


def main() -> None:
    registry = json.loads((ROOT / "relationships.json").read_text(encoding="utf-8"))
    ids = {n["id"] for n in registry["nodes"]}
    dangling = [(e["id"], e[k]) for e in registry["edges"] for k in ("from", "to", "via")
                if k in e and e[k] not in ids]
    if dangling:
        raise SystemExit(f"registry has edges pointing at unknown nodes: {dangling}")
    (ROOT / "06_EVIDENCE_MATRIX.md").write_text(render(registry), encoding="utf-8")
    print(f"06_EVIDENCE_MATRIX.md: {len(registry['edges'])} relationships")


if __name__ == "__main__":
    main()
