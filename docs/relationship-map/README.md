# OMIE relationship map

How global markets, Egyptian macro conditions and EGX companies connect —
with every connection carrying data, a mechanism, a test and an uncertainty.
Started 2026-10-09.

| # | document | deliverable |
|---|---|---|
| 00 | [Research plan](00_RESEARCH_PLAN.md) | method, evidence classes, rules |
| 01 | [Current-state audit](01_CURRENT_STATE_AUDIT.md) | what exists, both databases, 7 defects |
| 02 | [Data source catalogue](02_DATA_SOURCE_CATALOGUE.md) | free sources, verified live |
| 03 | [Open-source evaluation](03_OPEN_SOURCE_EVALUATION.md) | adopt / borrow / reference / reject |
| 04–05 | [Taxonomy and blueprint](04_TAXONOMY_AND_BLUEPRINT.md) | node kinds, DuckDB graph schema, diagram, company exposure model |
| — | [`relationships.json`](relationships.json) | **the registry — source of truth** |
| 06 | [Evidence matrix](06_EVIDENCE_MATRIX.md) | generated from the registry |
| 07 | [Data gaps](07_DATA_GAPS.md) | what is missing per relationship |
| 08 | [Architecture](08_ARCHITECTURE.md) | how it fits OMIE without new systems |
| 09 | [Roadmap](09_ROADMAP.md) | phases A–H |
| 10 | [Proof of concept](10_PROOF_OF_CONCEPT.md) | devaluations → EGX30; found an FX dating defect |

Regenerate the matrix after editing the registry:

```bash
python3 tools/render_evidence_matrix.py
```

Reproduce the proof of concept:

```bash
.venv/bin/python tools/relationship_poc.py
```
